"""ECO articles from the WordPress REST API, where they are the `question` post type."""

import html
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit

from newsdesk.clock import uk_date
from newsdesk.http import TIMEOUT

SITE = "https://www.economicsobservatory.com"
_FIELDS = "id,link,date_gmt,modified_gmt,title"


@dataclass(frozen=True)
class Article:
    post_id: int
    url: str
    title: str
    published: datetime  # publish date, UTC
    modified: datetime  # last modified, UTC


def normalise_url(url: str) -> str:
    """The form article links are matched in: https, lower-case host, no trailing slash."""
    parts = urlsplit(url)
    return f"https://{parts.netloc.lower()}{parts.path.rstrip('/')}"


def _gmt(value: str) -> datetime:
    return datetime.fromisoformat(value).replace(tzinfo=UTC)


def parse_posts(posts: list[dict]) -> list[Article]:
    """Read posts from a `question` API response. Use `date_gmt`: `date` is in site local time."""
    return [
        Article(
            post_id=post["id"],
            url=normalise_url(post["link"]),
            title=html.unescape(post["title"]["rendered"]).strip(),
            published=_gmt(post["date_gmt"]),
            modified=_gmt(post["modified_gmt"]),
        )
        for post in posts
    ]


def fetch_articles(session) -> list[Article]:
    """Every published ECO article, about 12 pages of 100."""
    posts, page = [], 1
    while True:
        response = session.get(
            f"{SITE}/wp-json/wp/v2/question",
            params={"per_page": 100, "page": page, "_fields": _FIELDS},
            headers={"Accept": "application/json"},
            timeout=TIMEOUT,
        )
        response.raise_for_status()
        posts.extend(response.json())
        if page >= int(response.headers.get("X-WP-TotalPages", 1)):
            return parse_posts(posts)
        page += 1


def by_url(articles: Iterable[Article]) -> dict[str, Article]:
    """Index articles by link. Match on the link, not the API's `slug`, which can differ from it."""
    return {article.url: article for article in articles}


def unknown_urls(urls: Iterable[str], index: dict[str, Article]) -> list[str]:
    return [url for url in urls if normalise_url(url) not in index]


def current_articles(store, session, urls: Iterable[str], now: datetime) -> dict[str, Article]:
    """The cached article index, refreshed first if it's the day's first look or a URL is unknown."""
    index = by_url(store.articles())
    refreshed_at = store.articles_refreshed_at()
    if refreshed_at is None or uk_date(refreshed_at) != uk_date(now) or unknown_urls(urls, index):
        articles = fetch_articles(session)
        store.replace_articles(articles, refreshed_at=now)
        index = by_url(articles)
    return index


def fetch_chart_published(session, chart_id: int) -> datetime:
    """When a homepage chart (a `user-charts` post) was published, UTC."""
    response = session.get(
        f"{SITE}/wp-json/wp/v2/user-charts/{chart_id}",
        params={"_fields": _FIELDS},
        headers={"Accept": "application/json"},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    return _gmt(response.json()["date_gmt"])
