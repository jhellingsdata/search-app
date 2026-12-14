"""News sources: poll each feed, keep each news item's headline and standfirst, nothing more.

How each source is fetched, its quirks, and how to avoid being blocked: newsdesk/NEWS_SOURCES.md.
Different sites are fetched in parallel; feeds on the same site one at a time, a second apart.
A source that fails is recorded and skipped; it never fails the run (the source-empty alarm
watches for that).
"""


import xml.etree.ElementTree as ET
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from html import unescape
from time import sleep
from urllib.parse import urlsplit, urlunsplit

from bs4 import BeautifulSoup

FEED_TIMEOUT = 15  # seconds per request
SAME_SITE_SPACING = 1.0  # seconds between requests to one site: the FT's robots.txt asks for this
FEED_ACCEPT = "application/rss+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5"
NEWS_WINDOW = timedelta(days=7)  # older items aren't news; The Economist's feed goes back months


@dataclass(frozen=True)
class NewsSource:
    slug: str  # names the source in the database and the raw archive
    name: str
    publisher: str  # what the digest calls it: several news sources can share one publisher
    feed: str


# The Guardian is dropped: its feeds have refused the Newsdesk's requests (HTTP 403) since 14 Dec,
# and its API's terms require deleting content within 24 hours. See NEWS_SOURCES.md.
NEWS_SOURCES = (
    NewsSource("bbc-business", "BBC Business", "BBC", "https://feeds.bbci.co.uk/news/business/rss.xml"),
    NewsSource("bbc-economy", "BBC Economy", "BBC", "https://feeds.bbci.co.uk/news/business/economy/rss.xml"),
    NewsSource("bbc-politics", "BBC Politics", "BBC", "https://feeds.bbci.co.uk/news/politics/rss.xml"),
    NewsSource("ft-uk-economy", "FT UK economy", "FT", "https://www.ft.com/uk-economy?format=rss"),
    NewsSource("ft-uk-politics", "FT UK politics", "FT", "https://www.ft.com/uk-politics?format=rss"),
    NewsSource("ft-global-economy", "FT global economy", "FT", "https://www.ft.com/global-economy?format=rss"),
    NewsSource("economist-britain", "The Economist, Britain", "The Economist", "https://www.economist.com/britain/rss.xml"),
    NewsSource("boe-news", "Bank of England news", "BoE", "https://www.bankofengland.co.uk/rss/news"),
)
SOURCE_NAMES = {source.slug: source.name for source in NEWS_SOURCES}
PUBLISHERS = {source.slug: source.publisher for source in NEWS_SOURCES}


@dataclass(frozen=True)
class NewsItem:
    link: str  # canonical: https, no query or fragment
    headline: str
    standfirst: str
    published: datetime | None  # None when the feed gives no usable date


@dataclass(frozen=True)
class RecordedNewsItem:
    link: str
    headline: str  # the latest wording seen
    standfirst: str
    published: datetime
    first_seen: datetime
    sources: tuple[str, ...]  # slugs of every news source that has carried it, sorted


@dataclass(frozen=True)
class SourcePoll:
    source: str  # slug
    outcome: str  # "ok", "not modified", or "failed: <reason>"
    items: int  # items in the feed from the last 7 days
    new_items: int  # of those, items the Newsdesk hadn't seen before


def canonical_link(url: str) -> str:
    """The link without tracking parameters or fragment, so the same item matches across feeds."""
    parts = urlsplit(url.strip())
    return urlunsplit(("https", parts.netloc.lower(), parts.path, "", ""))


def _plain(text: str | None) -> str:
    text = (text or "").strip()
    if "<" in text:
        text = BeautifulSoup(text, "html.parser").get_text(" ", strip=True)
    return " ".join(unescape(text).split())


def _published(value: str | None) -> datetime | None:
    try:
        moment = parsedate_to_datetime(value) if value else None
    except (TypeError, ValueError):
        return None
    return moment if moment and moment.tzinfo else None


def parse_feed(xml: bytes) -> list[NewsItem]:
    """An RSS 2.0 feed's items. Parse the raw bytes: the feed's own encoding declaration is more
    reliable than the HTTP header (The Economist sends none). Raises ET.ParseError if it isn't XML."""
    items = []
    for element in ET.fromstring(xml).iter("item"):
        headline, link = _plain(element.findtext("title")), (element.findtext("link") or "").strip()
        if not headline or not link:
            continue
        items.append(NewsItem(
            link=canonical_link(link),
            headline=headline,
            standfirst=_plain(element.findtext("description")),
            published=_published(element.findtext("pubDate")),
        ))
    return items


def _fetch(session, source: NewsSource, validators: tuple[str | None, str | None]):
    etag, last_modified = validators
    headers = {"Accept": FEED_ACCEPT}
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified
    try:
        return session.get(source.feed, headers=headers, timeout=FEED_TIMEOUT), None
    except Exception as error:  # any failure to fetch is recorded, never raised
        return None, f"{type(error).__name__}: {error}"[:200]


def _fetch_site(session, sources: list[NewsSource], validators, pause) -> dict:
    """Fetch one site's feeds one at a time, spaced out."""
    fetched = {}
    for i, source in enumerate(sources):
        if i:
            pause(SAME_SITE_SPACING)
        fetched[source.slug] = _fetch(session, source, validators[source.slug])
    return fetched


def poll_news(store, session, archive, now: datetime, sources=NEWS_SOURCES, pause=None) -> list[SourcePoll]:
    pause = pause or sleep
    # The database is read and written only on this thread; the threads only fetch.
    validators = {source.slug: store.feed_validators(source.slug) for source in sources}
    by_site = defaultdict(list)
    for source in sources:
        by_site[urlsplit(source.feed).netloc].append(source)
    with ThreadPoolExecutor(max_workers=len(by_site)) as pool:
        fetched = {}
        for site_fetched in pool.map(lambda site: _fetch_site(session, site, validators, pause), by_site.values()):
            fetched.update(site_fetched)

    results = []
    for source in sources:
        response, error = fetched[source.slug]
        if response is not None and response.status_code == 304:
            store.record_news_poll(source.slug, now, "not modified", [])
            results.append(SourcePoll(source.slug, "not modified", 0, 0))
            continue
        if response is not None and response.status_code >= 400:
            error = f"HTTP {response.status_code}"
        if error is None:
            try:
                items = parse_feed(response.content)
            except ET.ParseError as parse_error:
                error = f"not a feed ({parse_error})"
        if error is not None:
            store.record_news_poll(source.slug, now, f"failed: {error}", [])
            results.append(SourcePoll(source.slug, f"failed: {error}", 0, 0))
            continue

        dated = [item if item.published else NewsItem(item.link, item.headline, item.standfirst, now) for item in items]
        recent = [item for item in dated if item.published >= now - NEWS_WINDOW]
        raw_key = archive.save_feed(source.slug, response.content, now)
        new_items = store.record_news_poll(
            source.slug, now, "ok", recent, raw_key,
            etag=response.headers.get("ETag"), last_modified=response.headers.get("Last-Modified"),
        )
        results.append(SourcePoll(source.slug, "ok", len(recent), new_items))
    return results
