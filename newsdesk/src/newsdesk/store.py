"""All Newsdesk state, in one SQLite file (see ADR 0001). Times are stored as ISO 8601 in UTC."""

import json
import sqlite3
from datetime import date, datetime
from pathlib import Path

from newsdesk.arrivals import Arrival
from newsdesk.homepage import Card, Snapshot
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
