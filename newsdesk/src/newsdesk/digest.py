"""The daily digest: how fresh the homepage is, a map of its cards, the news and data releases
since the last digest, and what's new on ECO.

The news sections (DECISIONS.md, 18 Dec 2026) come from the stories step: the news in brief,
then the stories matching a priority topic, the economics news and the data releases. If that
step fails, the digest still goes out and says so.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from jinja2 import Environment, PackageLoader, select_autoescape

from newsdesk.arrivals import NEW_ARTICLE_WINDOW
from newsdesk.clock import UK, uk_date
from newsdesk.news import SOURCE_NAMES
from newsdesk.status import History, Status, homepage_status
from newsdesk.store import Store
from newsdesk.stories import ShownNews, StoriesRun, publishers, shown_news, uk_day
from newsdesk.workdays import is_working_day
from newsdesk.wordpress import by_url

# Shades for working days on the homepage: ECO turquoise (#36b7b4) darkening in even OKLCH steps,
# with the text colour each needs. Validated with the dataviz skill's ordinal check on white.
SHADES = [
    (0, "0–4", "#36b7b4", "#122b39"),
    (5, "5–9", "#068987", "#ffffff"),
    (10, "10–19", "#026261", "#ffffff"),
    (20, "20+", "#043e3d", "#ffffff"),
]
GREY_CARD = ("#eeeef1", "#676a86")  # cards that aren't articles: background, text (ECO gray)
FIXED_CARD_NAMES = {"data_hub": "Data Hub", "chart": "Homepage chart", "magazine": "Magazine", "promo": "Promo card"}
TITLE_LENGTH = 70  # characters, for titles on the homepage map
NEWS_ITEMS_PER_STORY = 5  # the newest; a big story can draw on 20 or more (the stories page lists them all)


@dataclass(frozen=True)
class MapCard:
    number: int
    kind: str
    heading: str  # "Position 1", or the kind of card for the others
    title: str
    url: str | None
    working_days: int | None  # on the homepage, for article cards
    estimated: bool
    background: str
    ink: str
    arrival: str | None  # "new" or "repost" if it arrived since the last digest
    note: str | None  # extra detail, such as where the homepage chart links to


@dataclass(frozen=True)
class NewOnEco:
    title: str
    url: str
    published: datetime
    card: int | None  # None if it isn't on the homepage
    position: int | None


@dataclass(frozen=True)
class Digest:
    day: date
    status: Status
    cards: dict[int, MapCard]
    new_on_eco: list[NewOnEco]
    tracking_began: datetime
    last_sent: datetime | None
    health: str
    news: ShownNews | None = None  # the stories since the last digest, when the digest carries the news
    news_failed: bool = False  # the stories step failed, so today's digest has no news

    @property
    def subject(self) -> str:
        homepage = self.status.homepage
        return f"ECO digest {short_day(self.day)}: homepage {homepage.label.lower()} ({plural(homepage.working_days, 'day')})"

    @property
    def headline(self) -> str:
        """The digest's answer-first opening line."""
        homepage, lead = self.status.homepage, self.status.lead
        since = short_day(uk_date(homepage.since))
        if homepage.working_days == 0:
            when = "today" if uk_date(homepage.since) == self.day else f"on {since}"
            line = f"An article arrived on the homepage {when}."
        elif homepage.working_days == 1:
            line = f"The last article to arrive on the homepage came 1 working day ago, on {since}."
        else:
            line = f"No article has arrived on the homepage for {homepage.working_days} working days, since {since}."
        if lead.flagged:
            line += f" The lead article has been at position 1 for {plural(lead.working_days, 'working day')}."
        return line

    @property
    def contents(self) -> list[tuple[str, int | None]]:
        """The digest's sections in order, each with how many stories, data releases or articles it holds."""
        sections: list[tuple[str, int | None]] = [("Status", None), ("Homepage map", None)]
        if self.news_failed or self.news:
            sections.append(("News in brief", None))
        if self.news:
            sections += [(name, len(group)) for name, group in self.news.groups]
            sections.append(("Data releases", len(self.news.run.releases)))
        sections.append(("New on ECO", len(self.new_on_eco)))
        return sections

    @property
    def has_estimates(self) -> bool:
        status = self.status
        return any(
            [status.homepage.estimated, status.chart.estimated, status.lead.estimated, status.new_articles.estimated]
            + [card.estimated for card in self.cards.values()]
        )


def is_digest_day(now: datetime, bank_holidays: set[date]) -> bool:
    """No digest on a bank holiday (or a weekend); the next one covers the gap."""
    return is_working_day(uk_date(now), bank_holidays)


def plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def short_day(day: date | datetime) -> str:
    """'Tue 24 Nov'."""
    if isinstance(day, datetime):
        day = uk_date(day)
    return f"{day:%a} {day.day} {day:%b}"


def uk_time(moment: datetime) -> str:
    return f"{moment.astimezone(UK):%H:%M}"


def shorten(title: str, length: int = TITLE_LENGTH) -> str:
    if len(title) <= length:
        return title
    return title[: length - 1].rsplit(" ", 1)[0].rstrip(",:;–-") + "…"


def anchor(section: str) -> str:
    """A section's id, for links from the digest's contents: "priority-topics"."""
    return "-".join(section.lower().split())


def _shade(working_days: int) -> tuple[str, str]:
    background, ink = SHADES[0][2], SHADES[0][3]
    for start, _, colour, text in SHADES:
        if working_days >= start:
            background, ink = colour, text
    return background, ink


def build_digest(store: Store, now: datetime, bank_holidays: set[date],
                 stories: StoriesRun | Exception | None = None) -> Digest:
    """The digest as of `now`. `stories` is the stories step's run, or the error that stopped it;
    without it, the digest has the homepage sections only."""
    snapshots = store.good_snapshots()
    if not snapshots:
        raise RuntimeError("There's no unflagged homepage snapshot to build the digest from")
    articles = by_url(store.articles())
    arrivals = store.arrivals()
    history = History(snapshots, arrivals, articles, store.chart_published())
    status = homepage_status(history, now, bank_holidays)
    current = snapshots[-1]

    last_sent = store.last_digest_sent_at()
    arrived = {a.url: a.kind for a in arrivals if last_sent is None or a.arrived_at > last_sent}

    cards = {}
    for card in current.cards:
        if card.kind == "article":
            on_homepage = status.on_homepage[card.url]
            background, ink = _shade(on_homepage.working_days)
            cards[card.number] = MapCard(
                card.number, card.kind, f"Position {card.position}", shorten(card.title), card.url,
                on_homepage.working_days, on_homepage.estimated, background, ink, arrived.get(card.url), None,
            )
            continue
        note = None
        if card.kind == "chart":
            linked = articles.get(card.url)
            if linked:
                note = f"Links to {shorten(linked.title, 50)}"
            elif card.url and card.url.endswith("/explore"):
                note = "Links to the Data Hub"
            else:
                note = f"Links to {card.url}"
            note = f"Changed {short_day(status.chart.since)}{'*' if status.chart.estimated else ''}. {note}"
        elif card.kind == "magazine" and card.position:
            note = f"Hides position {card.position}"
        title = "" if card.kind == "data_hub" else shorten(card.title or "")
        cards[card.number] = MapCard(
            card.number, card.kind, FIXED_CARD_NAMES[card.kind], title, card.url,
            None, False, *GREY_CARD, None, note,
        )

    on_cards = {card.url: card for card in current.articles}
    new_on_eco = sorted(
        (
            NewOnEco(a.title, a.url, a.published, on_cards[a.url].number if a.url in on_cards else None,
                     on_cards[a.url].position if a.url in on_cards else None)
            for a in articles.values()
            if a.published >= now - NEW_ARTICLE_WINDOW
        ),
        key=lambda item: item.published,
        reverse=True,
    )

    day_ago = now - timedelta(hours=24)
    total, flagged = store.snapshot_counts_since(day_ago)
    health = f"Health: {plural(total, 'homepage snapshot')} in the last 24 hours, " + (
        "none flagged." if flagged == 0 else f"{flagged} flagged as a possible change to the site's markup."
    )
    new_items, sources = store.news_counts_since(day_ago)
    if sources == 0:
        health += " No news sources polled yet."
    else:
        health += f" {plural(sources, 'news source')} polled in the last 24 hours, giving {plural(new_items, 'new news item')}."
    if empty := store.empty_news_sources(now):
        names = [SOURCE_NAMES.get(slug, slug) for slug in empty]
        health += f" Nothing from {' or '.join(names)} for 24 hours."
    return Digest(
        uk_date(now), status, cards, new_on_eco, snapshots[0].taken_at, last_sent, health,
        news=shown_news(stories, store) if isinstance(stories, StoriesRun) else None,
        news_failed=isinstance(stories, Exception),
    )


_environment = Environment(
    loader=PackageLoader("newsdesk"),
    autoescape=select_autoescape(enabled_extensions=("html",), default_for_string=False),
    trim_blocks=True,
    lstrip_blocks=True,
)
_environment.filters.update(short_day=short_day, uk_time=uk_time, plural=plural, anchor=anchor)
_environment.globals.update(SHADES=SHADES, NEWS_ITEMS_PER_STORY=NEWS_ITEMS_PER_STORY, publishers=publishers, uk_day=uk_day)


def render_html(digest: Digest) -> str:
    return _environment.get_template("digest.html").render(digest=digest, status=digest.status)


def render_text(digest: Digest) -> str:
    return _environment.get_template("digest.txt").render(digest=digest, status=digest.status)
