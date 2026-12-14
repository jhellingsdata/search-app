"""The collect run: snapshot the homepage, record any arrivals, and poll the news sources."""

from dataclasses import dataclass
from datetime import datetime

from newsdesk.arrivals import Arrival, detect_arrivals
from newsdesk.homepage import SITE, Snapshot, parse_homepage
from newsdesk.http import TIMEOUT
from newsdesk.news import SourcePoll, poll_news
from newsdesk.status import History, Status, homepage_status
from newsdesk.store import Store
from newsdesk.workdays import current_bank_holidays
from newsdesk.wordpress import current_articles, fetch_chart_published


@dataclass(frozen=True)
class CollectResult:
    snapshot_id: int
    snapshot: Snapshot
    flags: list[str]  # empty for a good snapshot
    arrivals: list[Arrival]
    status: Status | None  # None until there's a good snapshot
    news: list[SourcePoll]  # one per news source
    empty_news_sources: list[str]  # slugs of news sources that have given nothing for 24 hours


def fetch_homepage(session) -> str:
    response = session.get(SITE, timeout=TIMEOUT)
    response.raise_for_status()
    return response.text


def collect(store: Store, session, archive, now: datetime) -> CollectResult:
    html = fetch_homepage(session)
    raw_key = archive.save_homepage(html, now)
    snapshot = parse_homepage(html, taken_at=now)

    articles = current_articles(store, session, [card.url for card in snapshot.articles], now)
    flags = [*snapshot.flags]
    flags += [f"card {c.number} links to {c.url}, which isn't an ECO article" for c in snapshot.articles if c.url not in articles]

    # Arrivals come only from comparing two good snapshots: a flagged one may be misread.
    previous = store.latest_good_snapshot()
    arrivals = detect_arrivals(previous, snapshot, articles) if previous and not flags else []
    post_ids = {card.number: articles[card.url].post_id for card in snapshot.cards if card.url in articles}
    snapshot_id = store.record_snapshot(snapshot, flags, raw_key, post_ids, arrivals)

    chart = snapshot.chart
    if not flags and chart.chart_id not in store.chart_published():
        store.add_chart(chart.chart_id, fetch_chart_published(session, chart.chart_id))

    status = None
    if good := store.good_snapshots():
        history = History(good, store.arrivals(), articles, store.chart_published())
        status = homepage_status(history, now, current_bank_holidays(store, session, now))
    news = poll_news(store, session, archive, now)
    return CollectResult(snapshot_id, snapshot, flags, arrivals, status, news, store.empty_news_sources(now))
