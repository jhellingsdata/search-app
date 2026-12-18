"""All Newsdesk state, in one SQLite file (see ADR 0001). Times are stored as ISO 8601 in UTC."""

import json
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

from newsdesk.arrivals import Arrival
from newsdesk.homepage import Card, Snapshot
from newsdesk.news import NewsItem, RecordedNewsItem
from newsdesk.ons import DataRelease
from newsdesk.stories import ShownRelease, StoriesRun, Story
from newsdesk.wordpress import Article

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
-- The WordPress `question` index: every published ECO article.
CREATE TABLE IF NOT EXISTS articles (
    post_id INTEGER PRIMARY KEY,
    url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    published TEXT NOT NULL,
    modified TEXT NOT NULL
);
-- Bank holidays in England and Wales, from GOV.UK.
CREATE TABLE IF NOT EXISTS bank_holidays (
    day TEXT PRIMARY KEY
);
-- Homepage snapshots. A snapshot with no flags is a good one.
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY,
    taken_at TEXT NOT NULL,
    raw_key TEXT,  -- where the homepage HTML is archived
    flags TEXT NOT NULL  -- JSON list of reasons the snapshot looks wrong
);
CREATE TABLE IF NOT EXISTS cards (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots (id),
    number INTEGER NOT NULL,
    kind TEXT NOT NULL,
    url TEXT,
    title TEXT,
    position INTEGER,
    chart_id INTEGER,
    post_id INTEGER,  -- the ECO article the card links to, if it links to one
    PRIMARY KEY (snapshot_id, number)
);
CREATE TABLE IF NOT EXISTS arrivals (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots (id),
    post_id INTEGER NOT NULL,
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    position INTEGER NOT NULL,
    card INTEGER NOT NULL,
    published TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('new', 'repost')),
    arrived_at TEXT NOT NULL,
    PRIMARY KEY (snapshot_id, post_id)
);
-- Each homepage chart's `user-charts` publish date, for estimating chart staleness.
CREATE TABLE IF NOT EXISTS charts (
    chart_id INTEGER PRIMARY KEY,
    published TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS digests (
    id INTEGER PRIMARY KEY,
    sent_at TEXT NOT NULL,
    subject TEXT NOT NULL
);
-- News items: headline and standfirst only. The headline and standfirst hold the latest wording seen.
CREATE TABLE IF NOT EXISTS news_items (
    link TEXT PRIMARY KEY,  -- canonical: https, no query or fragment
    headline TEXT NOT NULL,
    standfirst TEXT NOT NULL,
    published TEXT NOT NULL,
    first_seen TEXT NOT NULL
);
-- Which news sources have carried each news item.
CREATE TABLE IF NOT EXISTS news_item_sources (
    link TEXT NOT NULL REFERENCES news_items (link),
    source TEXT NOT NULL,
    PRIMARY KEY (link, source)
);
-- One row per news source per poll, for the health line and the source-empty alarm.
CREATE TABLE IF NOT EXISTS news_polls (
    source TEXT NOT NULL,
    polled_at TEXT NOT NULL,
    outcome TEXT NOT NULL,  -- "ok", "not modified" or "failed: <reason>"
    items INTEGER NOT NULL,  -- items in the feed from the last 7 days
    new_items INTEGER NOT NULL,
    raw_key TEXT,  -- where the feed is archived
    PRIMARY KEY (source, polled_at)
);
-- Each feed's HTTP validators, so the next poll can ask only for changes.
CREATE TABLE IF NOT EXISTS news_feeds (
    source TEXT PRIMARY KEY,
    etag TEXT,
    last_modified TEXT
);
-- Each run of the stories step: the news items sent to Claude, and what it cost.
CREATE TABLE IF NOT EXISTS story_runs (
    id INTEGER PRIMARY KEY,
    made_at TEXT NOT NULL,
    since TEXT NOT NULL,  -- news items first seen after this were sent
    items_sent INTEGER NOT NULL,
    model TEXT NOT NULL,
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    cost_usd REAL NOT NULL  -- an estimate, from Bedrock's price per token
);
CREATE TABLE IF NOT EXISTS stories (
    run_id INTEGER NOT NULL REFERENCES story_runs (id),
    rank INTEGER NOT NULL,  -- 1 is the most important
    headline TEXT NOT NULL,
    gist TEXT NOT NULL,  -- the story in one line
    summary TEXT NOT NULL,
    economic_angle INTEGER NOT NULL,
    opinion INTEGER NOT NULL,  -- drawn only from opinion pieces
    priority_topic TEXT,
    PRIMARY KEY (run_id, rank)
);
-- The news items each story draws on.
CREATE TABLE IF NOT EXISTS story_news_items (
    run_id INTEGER NOT NULL,
    rank INTEGER NOT NULL,
    position INTEGER NOT NULL,
    link TEXT NOT NULL REFERENCES news_items (link),
    PRIMARY KEY (run_id, rank, position),
    FOREIGN KEY (run_id, rank) REFERENCES stories (run_id, rank)
);
-- ONS data releases sent to Claude (P2 step 12).
CREATE TABLE IF NOT EXISTS data_releases (
    uri TEXT PRIMARY KEY,  -- its calendar page, e.g. /releases/consumerpriceinflationuknovember2026
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    published TEXT NOT NULL,
    headline TEXT,  -- the headline release's series, if it is one
    link TEXT NOT NULL,  -- its bulletin, or its calendar page
    main_points TEXT NOT NULL  -- a JSON list
);
-- The data releases each story draws on.
CREATE TABLE IF NOT EXISTS story_data_releases (
    run_id INTEGER NOT NULL,
    rank INTEGER NOT NULL,
    position INTEGER NOT NULL,
    uri TEXT NOT NULL REFERENCES data_releases (uri),
    PRIMARY KEY (run_id, rank, position),
    FOREIGN KEY (run_id, rank) REFERENCES stories (run_id, rank)
);
-- The data releases each run shows: every headline release, then the notable ones.
CREATE TABLE IF NOT EXISTS story_run_data_releases (
    run_id INTEGER NOT NULL REFERENCES story_runs (id),
    position INTEGER NOT NULL,
    uri TEXT NOT NULL REFERENCES data_releases (uri),
    notable INTEGER NOT NULL,
    line TEXT,  -- a headline release's figures, or why a notable release matters
    PRIMARY KEY (run_id, position)
);
"""


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value)


class Store:
    def __init__(self, path: str | Path = ":memory:"):
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    def _get_meta(self, key: str) -> str | None:
        row = self.db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None

    def _set_meta(self, key: str, value: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, value))

    # Articles

    def articles(self) -> list[Article]:
        rows = self.db.execute("SELECT post_id, url, title, published, modified FROM articles")
        return [Article(post_id, url, title, _time(pub), _time(mod)) for post_id, url, title, pub, mod in rows]

    def articles_refreshed_at(self) -> datetime | None:
        value = self._get_meta("articles_refreshed_at")
        return _time(value) if value else None

    def replace_articles(self, articles: list[Article], refreshed_at: datetime) -> None:
        with self.db:
            self.db.execute("DELETE FROM articles")
            self.db.executemany(
                "INSERT INTO articles (post_id, url, title, published, modified) VALUES (?, ?, ?, ?, ?)",
                [(a.post_id, a.url, a.title, a.published.isoformat(), a.modified.isoformat()) for a in articles],
            )
            self._set_meta("articles_refreshed_at", refreshed_at.isoformat())

    # Bank holidays

    def bank_holidays(self) -> set[date]:
        return {date.fromisoformat(day) for (day,) in self.db.execute("SELECT day FROM bank_holidays")}

    def bank_holidays_refreshed_at(self) -> datetime | None:
        value = self._get_meta("bank_holidays_refreshed_at")
        return _time(value) if value else None

    def replace_bank_holidays(self, holidays: set[date], refreshed_at: datetime) -> None:
        with self.db:
            self.db.execute("DELETE FROM bank_holidays")
            self.db.executemany("INSERT INTO bank_holidays (day) VALUES (?)", [(d.isoformat(),) for d in holidays])
            self._set_meta("bank_holidays_refreshed_at", refreshed_at.isoformat())

    # Snapshots and arrivals

    def record_snapshot(
        self,
        snapshot: Snapshot,
        flags: list[str],
        raw_key: str | None,
        post_ids: dict[int, int],
        arrivals: list[Arrival],
    ) -> int:
        """Save a snapshot, its cards and the arrivals it showed, together. `post_ids` maps card
        numbers to the ECO articles they link to. Returns the snapshot's ID."""
        with self.db:
            snapshot_id = self.db.execute(
                "INSERT INTO snapshots (taken_at, raw_key, flags) VALUES (?, ?, ?)",
                (snapshot.taken_at.isoformat(), raw_key, json.dumps(flags)),
            ).lastrowid
            self.db.executemany(
                "INSERT INTO cards (snapshot_id, number, kind, url, title, position, chart_id, post_id)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (snapshot_id, c.number, c.kind, c.url, c.title, c.position, c.chart_id, post_ids.get(c.number))
                    for c in snapshot.cards
                ],
            )
            self.db.executemany(
                "INSERT INTO arrivals (snapshot_id, post_id, url, title, position, card, published, kind, arrived_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (snapshot_id, a.post_id, a.url, a.title, a.position, a.card, a.published.isoformat(), a.kind,
                     a.arrived_at.isoformat())
                    for a in arrivals
                ],
            )
        return snapshot_id

    def snapshot_count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]

    def good_snapshots(self) -> list[Snapshot]:
        """Every snapshot without flags, oldest first."""
        cards: dict[int, list[Card]] = {}
        rows = self.db.execute(
            "SELECT c.snapshot_id, c.number, c.kind, c.url, c.title, c.position, c.chart_id FROM cards c"
            " JOIN snapshots s ON s.id = c.snapshot_id WHERE s.flags = '[]' ORDER BY c.snapshot_id, c.number"
        )
        for snapshot_id, *card in rows:
            cards.setdefault(snapshot_id, []).append(Card(*card))
        snapshots = self.db.execute("SELECT id, taken_at FROM snapshots WHERE flags = '[]' ORDER BY taken_at, id")
        return [Snapshot(tuple(cards.get(i, [])), _time(taken_at)) for i, taken_at in snapshots]

    def latest_good_snapshot(self) -> Snapshot | None:
        snapshots = self.good_snapshots()
        return snapshots[-1] if snapshots else None

    def arrivals(self) -> list[Arrival]:
        rows = self.db.execute(
            "SELECT post_id, url, title, position, card, published, kind, arrived_at FROM arrivals"
            " ORDER BY arrived_at, position"
        )
        return [
            Arrival(post_id, url, title, position, card, _time(published), kind, _time(arrived_at))
            for post_id, url, title, position, card, published, kind, arrived_at in rows
        ]

    # Homepage charts

    def chart_published(self) -> dict[int, datetime]:
        return {chart_id: _time(p) for chart_id, p in self.db.execute("SELECT chart_id, published FROM charts")}

    def add_chart(self, chart_id: int, published: datetime) -> None:
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO charts (chart_id, published) VALUES (?, ?)", (chart_id, published.isoformat())
            )

    def snapshot_counts_since(self, moment: datetime) -> tuple[int, int]:
        """How many snapshots were taken after `moment`, and how many of those were flagged."""
        total, flagged = self.db.execute(
            "SELECT COUNT(*), COALESCE(SUM(flags != '[]'), 0) FROM snapshots WHERE taken_at > ?",
            (moment.isoformat(),),
        ).fetchone()
        return total, flagged

    # Digests

    def last_digest_sent_at(self) -> datetime | None:
        row = self.db.execute("SELECT MAX(sent_at) FROM digests").fetchone()
        return _time(row[0]) if row[0] else None

    def record_digest(self, sent_at: datetime, subject: str) -> None:
        with self.db:
            self.db.execute("INSERT INTO digests (sent_at, subject) VALUES (?, ?)", (sent_at.isoformat(), subject))

    # News

    def feed_validators(self, source: str) -> tuple[str | None, str | None]:
        row = self.db.execute("SELECT etag, last_modified FROM news_feeds WHERE source = ?", (source,)).fetchone()
        return row if row else (None, None)

    def record_news_poll(
        self,
        source: str,
        polled_at: datetime,
        outcome: str,
        items: list[NewsItem],
        raw_key: str | None = None,
        etag: str | None = None,
        last_modified: str | None = None,
    ) -> int:
        """Save one poll of one news source and the news items it carried. A news item already
        seen keeps when it was first seen and takes the latest wording. Returns how many were new."""
        with self.db:
            known = {link for (link,) in self.db.execute(
                f"SELECT link FROM news_items WHERE link IN ({','.join('?' * len(items))})", [i.link for i in items]
            )} if items else set()
            self.db.executemany(
                "INSERT INTO news_items (link, headline, standfirst, published, first_seen) VALUES (?, ?, ?, ?, ?)"
                " ON CONFLICT (link) DO UPDATE SET headline = excluded.headline, standfirst = excluded.standfirst",
                [(i.link, i.headline, i.standfirst, i.published.isoformat(), polled_at.isoformat()) for i in items],
            )
            self.db.executemany(
                "INSERT OR IGNORE INTO news_item_sources (link, source) VALUES (?, ?)", [(i.link, source) for i in items]
            )
            new_items = len({i.link for i in items} - known)
            self.db.execute(
                "INSERT INTO news_polls (source, polled_at, outcome, items, new_items, raw_key) VALUES (?, ?, ?, ?, ?, ?)",
                (source, polled_at.isoformat(), outcome, len(items), new_items, raw_key),
            )
            if outcome == "ok":
                self.db.execute(
                    "INSERT OR REPLACE INTO news_feeds (source, etag, last_modified) VALUES (?, ?, ?)",
                    (source, etag, last_modified),
                )
        return new_items

    def news_items(self, first_seen_after: datetime | None = None) -> list[RecordedNewsItem]:
        """News items, oldest first seen first; optionally only those first seen after a time."""
        query = (
            "SELECT n.link, n.headline, n.standfirst, n.published, n.first_seen, GROUP_CONCAT(s.source, ' ')"
            " FROM news_items n JOIN news_item_sources s ON s.link = n.link"
        )
        args: tuple = ()
        if first_seen_after is not None:
            query += " WHERE n.first_seen > ?"
            args = (first_seen_after.isoformat(),)
        query += " GROUP BY n.link ORDER BY n.first_seen, n.published, n.link"
        return [
            RecordedNewsItem(link, headline, standfirst, _time(published), _time(first_seen), tuple(sorted(sources.split())))
            for link, headline, standfirst, published, first_seen, sources in self.db.execute(query, args)
        ]

    def empty_news_sources(self, now: datetime, hours: int = 24) -> list[str]:
        """News sources polled in the last `hours` that gave nothing in all that time: every poll
        failed or found no items from the last 7 days. "Not modified" counts as giving something."""
        rows = self.db.execute(
            "SELECT source FROM news_polls WHERE polled_at > ? GROUP BY source"
            " HAVING SUM((outcome = 'ok' AND items > 0) OR outcome = 'not modified') = 0 ORDER BY source",
            ((now - timedelta(hours=hours)).isoformat(),),
        )
        return [source for (source,) in rows]

    def news_counts_since(self, moment: datetime) -> tuple[int, int]:
        """How many news items were first seen after `moment`, and how many news sources were polled."""
        (new_items,) = self.db.execute(
            "SELECT COUNT(*) FROM news_items WHERE first_seen > ?", (moment.isoformat(),)
        ).fetchone()
        (sources,) = self.db.execute(
            "SELECT COUNT(DISTINCT source) FROM news_polls WHERE polled_at > ?", (moment.isoformat(),)
        ).fetchone()
        return new_items, sources

    def news_items_by_link(self, links) -> dict[str, RecordedNewsItem]:
        links = list(links)
        if not links:
            return {}
        rows = self.db.execute(
            "SELECT n.link, n.headline, n.standfirst, n.published, n.first_seen, GROUP_CONCAT(s.source, ' ')"
            " FROM news_items n JOIN news_item_sources s ON s.link = n.link"
            f" WHERE n.link IN ({','.join('?' * len(links))}) GROUP BY n.link",
            links,
        )
        return {
            link: RecordedNewsItem(link, headline, standfirst, _time(published), _time(first_seen), tuple(sorted(sources.split())))
            for link, headline, standfirst, published, first_seen, sources in rows
        }

    # Stories

    def record_stories(self, run: StoriesRun, releases_sent=()) -> int:
        """Store a run, with the data releases sent to Claude so its stories can cite any of them."""
        with self.db:
            run_id = self.db.execute(
                "INSERT INTO story_runs (made_at, since, items_sent, model, input_tokens, output_tokens, cost_usd)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (run.made_at.isoformat(), run.since.isoformat(), run.items_sent, run.model,
                 run.input_tokens, run.output_tokens, run.cost_usd),
            ).lastrowid
            self.db.executemany(
                "INSERT INTO stories (run_id, rank, headline, gist, summary, economic_angle, opinion, priority_topic)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [(run_id, s.rank, s.headline, s.gist, s.summary, s.economic_angle, s.opinion, s.priority_topic)
                 for s in run.stories],
            )
            self.db.executemany(
                "INSERT INTO story_news_items (run_id, rank, position, link) VALUES (?, ?, ?, ?)",
                [(run_id, s.rank, position, link) for s in run.stories for position, link in enumerate(s.links)],
            )
            self.db.executemany(
                "INSERT OR REPLACE INTO data_releases (uri, title, summary, published, headline, link, main_points)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                [(r.uri, r.title, r.summary, r.published.isoformat(), r.headline, r.link, json.dumps(list(r.main_points)))
                 for r in releases_sent],
            )
            self.db.executemany(
                "INSERT INTO story_data_releases (run_id, rank, position, uri) VALUES (?, ?, ?, ?)",
                [(run_id, s.rank, position, uri) for s in run.stories for position, uri in enumerate(s.releases)],
            )
            self.db.executemany(
                "INSERT INTO story_run_data_releases (run_id, position, uri, notable, line) VALUES (?, ?, ?, ?, ?)",
                [(run_id, position, shown.release.uri, shown.notable, shown.line)
                 for position, shown in enumerate(run.releases)],
            )
        return run_id

    def data_releases_by_uri(self, uris) -> dict[str, DataRelease]:
        uris = list(uris)
        rows = self.db.execute(
            "SELECT uri, title, summary, published, headline, link, main_points FROM data_releases"
            f" WHERE uri IN ({', '.join('?' for _ in uris)})",
            uris,
        ) if uris else []
        return {uri: DataRelease(uri, title, summary, _time(published), headline, link, tuple(json.loads(points)))
                for uri, title, summary, published, headline, link, points in rows}

    def latest_stories(self) -> StoriesRun | None:
        row = self.db.execute(
            "SELECT id, made_at, since, items_sent, model, input_tokens, output_tokens, cost_usd"
            " FROM story_runs ORDER BY made_at DESC, id DESC LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        run_id, made_at, since, items_sent, model, input_tokens, output_tokens, cost_usd = row
        links: dict[int, list[str]] = {}
        for rank, link in self.db.execute(
            "SELECT rank, link FROM story_news_items WHERE run_id = ? ORDER BY rank, position", (run_id,)
        ):
            links.setdefault(rank, []).append(link)
        cited: dict[int, list[str]] = {}
        for rank, uri in self.db.execute(
            "SELECT rank, uri FROM story_data_releases WHERE run_id = ? ORDER BY rank, position", (run_id,)
        ):
            cited.setdefault(rank, []).append(uri)
        shown_rows = self.db.execute(
            "SELECT uri, notable, line FROM story_run_data_releases WHERE run_id = ? ORDER BY position", (run_id,)
        ).fetchall()
        releases = self.data_releases_by_uri({uri for uri, _, _ in shown_rows})
        stories = tuple(
            Story(rank, headline, gist, summary, tuple(links.get(rank, ())), bool(economic_angle), bool(opinion),
                  priority_topic, tuple(cited.get(rank, ())))
            for rank, headline, gist, summary, economic_angle, opinion, priority_topic in self.db.execute(
                "SELECT rank, headline, gist, summary, economic_angle, opinion, priority_topic"
                " FROM stories WHERE run_id = ? ORDER BY rank",
                (run_id,),
            )
        )
        shown = tuple(ShownRelease(releases[uri], bool(notable), line) for uri, notable, line in shown_rows)
        return StoriesRun(_time(made_at), _time(since), items_sent, stories, model, input_tokens, output_tokens, cost_usd,
                          shown)
