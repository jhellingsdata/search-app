"""Arrivals: ECO articles appearing in an article card that weren't on the homepage before."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from newsdesk.homepage import Snapshot
from newsdesk.wordpress import Article

NEW_ARTICLE_WINDOW = timedelta(days=7)


@dataclass(frozen=True)
class Arrival:
    post_id: int
    url: str
    title: str
    position: int
    card: int
    published: datetime
    kind: str  # "new" (a new article) or "repost"
    arrived_at: datetime  # when the snapshot that first showed it was taken


def detect_arrivals(previous: Snapshot, current: Snapshot, articles: dict[str, Article]) -> list[Arrival]:
    before = {card.url for card in previous.articles}
    arrived = []
    for card in current.articles:
        if card.url in before:
            continue
        article = articles[card.url]
        arrived.append(
            Arrival(
                post_id=article.post_id,
                url=card.url,
                title=article.title,
                position=card.position,
                card=card.number,
                published=article.published,
                kind="new" if current.taken_at - article.published <= NEW_ARTICLE_WINDOW else "repost",
                arrived_at=current.taken_at,
            )
        )
    return arrived
