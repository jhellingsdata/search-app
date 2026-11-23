"""Homepage status: the figures behind the digest's traffic lights."""

from dataclasses import dataclass
from datetime import date, datetime

from newsdesk.arrivals import NEW_ARTICLE_WINDOW, Arrival
from newsdesk.clock import uk_date
from newsdesk.homepage import Snapshot
from newsdesk.workdays import working_days_between
from newsdesk.wordpress import Article

LEAD_FLAG_WORKING_DAYS = 3  # flag a lead article that has stayed this many working days or more
# New articles in the last 7 days: green at this many or more, amber below it, red at none.
# A proposed default in docs/plans/newsdesk-p1.md, to be confirmed by Josh at step 8.
NEW_ARTICLES_GREEN = 3


@dataclass(frozen=True)
class History:
    snapshots: list[Snapshot]  # good snapshots only, oldest first
    arrivals: list[Arrival]  # every arrival recorded, oldest first
    articles: dict[str, Article]  # the WordPress index, by URL
    chart_published: dict[int, datetime]  # each homepage chart's `user-charts` publish date


@dataclass(frozen=True)
class Staleness:
    since: datetime  # when the last arrival happened, or the chart last changed
    working_days: int
    light: str  # "green", "amber" or "red"
    estimated: bool  # True until real history replaces the bootstrap estimate


@dataclass(frozen=True)
class Lead:
    url: str
    title: str
    since: datetime  # when it reached position 1
    working_days: int
    flagged: bool
    estimated: bool


@dataclass(frozen=True)
class NewArticles:
    count: int  # new articles that arrived in the last 7 days
    light: str
    estimated: bool  # True while tracking began less than 7 days ago


@dataclass(frozen=True)
class Status:
    homepage: Staleness
    chart: Staleness
    lead: Lead
    new_articles: NewArticles


def _homepage_light(working_days: int) -> str:
    return "green" if working_days == 0 else "amber" if working_days == 1 else "red"


def _estimate(history: History, urls: list[str]) -> datetime:
    """Bootstrap estimate of when these articles last arrived or moved: their latest publish or
    modified date (editors changing an article's homepage position bumps its modified date).

    Dates after the first snapshot are ignored: they're later edits, not arrivals or moves, which
    would have been seen.
    """
    tracking_began = history.snapshots[0].taken_at
    articles = [history.articles[url] for url in urls]
    return max(d for a in articles for d in (a.published, a.modified) if d <= tracking_began)


def _last_arrival(history: History) -> tuple[datetime, bool]:
    """When the last arrival happened, and whether that's an estimate."""
    if history.arrivals:
        return max(arrival.arrived_at for arrival in history.arrivals), False
    return _estimate(history, [card.url for card in history.snapshots[-1].articles]), True


def _chart_light(working_days: int) -> str:
    return "green" if working_days <= 1 else "amber" if working_days == 2 else "red"


def _unchanged_since(snapshots: list[Snapshot], key) -> Snapshot:
    """The earliest snapshot in the unbroken run, up to the latest, where `key(snapshot)` hasn't changed."""
    current = key(snapshots[-1])
    earliest = snapshots[-1]
    for snapshot in reversed(snapshots):
        if key(snapshot) != current:
            break
        earliest = snapshot
    return earliest


def _chart_changed(history: History) -> tuple[datetime, bool]:
    """When the homepage chart last changed, and whether that's an estimate."""
    first_shown = _unchanged_since(history.snapshots, lambda s: s.chart.chart_id)
    if first_shown is not history.snapshots[0]:
        return first_shown.taken_at, False
    # The same chart since tracking began: estimate from when it was published.
    return history.chart_published[first_shown.chart.chart_id], True


def _lead_since(history: History) -> tuple[datetime, bool]:
    """When the lead article reached position 1, and whether that's an estimate."""
    first_led = _unchanged_since(history.snapshots, lambda s: s.articles[0].url)
    if first_led is not history.snapshots[0]:
        return first_led.taken_at, False
    return _estimate(history, [first_led.articles[0].url]), True


def _new_articles(history: History, now: datetime) -> NewArticles:
    window_start = now - NEW_ARTICLE_WINDOW
    post_ids = {a.post_id for a in history.arrivals if a.kind == "new" and a.arrived_at >= window_start}
    first = history.snapshots[0]
    estimated = first.taken_at > window_start
    if estimated:
        # Tracking began inside the window: count the new articles that had already arrived by then.
        on_first = [history.articles[card.url] for card in first.articles]
        post_ids |= {a.post_id for a in on_first if a.published >= window_start}
    count = len(post_ids)
    light = "green" if count >= NEW_ARTICLES_GREEN else "amber" if count > 0 else "red"
    return NewArticles(count, light, estimated)


def homepage_status(history: History, now: datetime, bank_holidays: set[date]) -> Status:
    def days_since(moment: datetime) -> int:
        return working_days_between(uk_date(moment), uk_date(now), bank_holidays)

    arrival, arrival_estimated = _last_arrival(history)
    chart, chart_estimated = _chart_changed(history)
    lead_card = history.snapshots[-1].articles[0]
    lead, lead_estimated = _lead_since(history)
    return Status(
        homepage=Staleness(arrival, days_since(arrival), _homepage_light(days_since(arrival)), arrival_estimated),
        chart=Staleness(chart, days_since(chart), _chart_light(days_since(chart)), chart_estimated),
        lead=Lead(
            url=lead_card.url,
            title=lead_card.title,
            since=lead,
            working_days=days_since(lead),
            flagged=days_since(lead) >= LEAD_FLAG_WORKING_DAYS,
            estimated=lead_estimated,
        ),
        new_articles=_new_articles(history, now),
    )
