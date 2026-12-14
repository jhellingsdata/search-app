"""Arrivals: ECO articles appearing in an article card that weren't on the homepage before."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from newsdesk.homepage import MAGAZINE_HIDES_A_POSITION, Card, Snapshot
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


def _beside_magazine(snapshot: Snapshot) -> tuple[Card | None, Card | None]:
    """The article cards just before and just after the Magazine card."""
    magazine = next((card for card in snapshot.cards if card.kind == "magazine"), None)
    if magazine is None:
        return None, None
    before = [card for card in snapshot.articles if card.number < magazine.number]
    after = [card for card in snapshot.articles if card.number > magazine.number]
    return (before[-1] if before else None), (after[0] if after else None)


def came_out_of_hiding(previous: Snapshot, current: Snapshot, url: str) -> bool:
    """Whether an article that wasn't visible before has come out from behind the Magazine card.

    While the Magazine card hides a position (a site bug), publishing or promoting an article
    above it pushes the article before the Magazine card into hiding and brings the hidden one
    out after it. Removing one pulls everything up the other way. Neither is an editor's choice.
    """
    if not MAGAZINE_HIDES_A_POSITION:
        return False
    was_before, was_after = _beside_magazine(previous)
    now_before, now_after = _beside_magazine(current)
    visible = {card.url for card in current.articles}
    pushed_down = now_after and now_after.url == url and was_before and was_before.url not in visible
    pulled_up = now_before and now_before.url == url and was_after and was_after.url not in visible
    return bool(pushed_down or pulled_up)


def detect_arrivals(previous: Snapshot, current: Snapshot, articles: dict[str, Article]) -> list[Arrival]:
    before = {card.url for card in previous.articles}
    arrived = []
    for card in current.articles:
        if card.url in before or came_out_of_hiding(previous, current, card.url):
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
