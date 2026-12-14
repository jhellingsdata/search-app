"""Read the ECO homepage's layout from its rendered HTML."""

import re
from dataclasses import dataclass, replace
from datetime import datetime
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from newsdesk.wordpress import normalise_url

SITE = "https://www.economicsobservatory.com/"

# A site bug (reported 24 Nov 2026) makes the Magazine card hide the article at the next position,
# instead of pushing it down as the other non-article cards do. Positions are numbered as editors
# set them in WordPress, so the Magazine card takes the hidden one. Set to False once it's fixed.
MAGAZINE_HIDES_A_POSITION = True
_SITE_HOSTS = {"www.economicsobservatory.com", "economicsobservatory.com"}

_FIXED_CARDS = {"data_hub": "Data Hub", "chart": "homepage chart", "magazine": "Magazine"}

# The Data Hub card carries custom-count-N in place of home__blocks-item-N.
_CARD_NUMBER = re.compile(r"^(?:home__blocks-item|custom-count)-(\d+)$")


@dataclass(frozen=True)
class Card:
    number: int
    kind: str  # "article", "data_hub", "chart", "magazine" or "promo"
    url: str | None
    title: str | None
    position: int | None = None  # article cards, from 1 (the lead); the Magazine card's is the one it hides
    chart_id: int | None = None  # the homepage chart card only


@dataclass(frozen=True)
class Snapshot:
    cards: tuple[Card, ...]
    taken_at: datetime | None = None

    @property
    def articles(self) -> list[Card]:
        """The article cards, in position order."""
        return [card for card in self.cards if card.kind == "article"]

    @property
    def chart(self) -> Card | None:
        return next((card for card in self.cards if card.kind == "chart"), None)

    @property
    def flags(self) -> tuple[str, ...]:
        """Why this snapshot looks wrong, if it does: possible markup drift. Empty if it looks right."""
        kinds = [card.kind for card in self.cards]
        flags = []
        if len(kinds) != 16:
            flags.append(f"{len(kinds)} cards, expected 16")
        for kind, name in _FIXED_CARDS.items():
            if kinds.count(kind) == 0:
                flags.append(f"no {name} card")
            elif kinds.count(kind) > 1:
                flags.append(f"{kinds.count(kind)} {name} cards, expected 1")
        if kinds.count("article") not in (12, 13):
            flags.append(f"{kinds.count('article')} article cards, expected 12 or 13")
        if kinds.count("promo") > 1:
            flags.append(f"{kinds.count('promo')} promo cards, expected at most 1")
        return tuple(flags)


def _card_number(element) -> int | None:
    for css_class in element.get("class", []):
        if match := _CARD_NUMBER.match(css_class):
            return int(match.group(1))
    return None


def _card_kind(element) -> str:
    classes = element.get("class", [])
    if "home__events" in classes:
        return "data_hub"
    if element.select_one("[data-chart-id]"):
        return "chart"
    label = element.select_one(".home__blocks-item-cat")
    if label and label.get_text(strip=True).upper() == "MAGAZINE":
        return "magazine"
    # ECO articles are on the ECO site. The promo card usually links elsewhere (the Playfair Prize).
    if urlsplit(urljoin(SITE, element.get("href", ""))).netloc.lower() not in _SITE_HOSTS:
        return "promo"
    # Card 1, the lead article, is labelled "New Post" rather than with its category.
    if "home__blocks-item--style1" in classes or element.select_one(".primary-category"):
        return "article"
    return "promo"


def _read_card(number: int, element) -> Card:
    href = element.get("href")
    heading = element.select_one(".home__blocks-item-title")
    title = element.get("title") or (heading.get_text(strip=True) if heading else None)
    chart = element.select_one("[data-chart-id]")
    return Card(
        number=number,
        kind=_card_kind(element),
        url=normalise_url(urljoin(SITE, href)) if href else None,
        title=title,
        chart_id=int(chart["data-chart-id"]) if chart else None,
    )


def parse_homepage(html: str, taken_at: datetime | None = None) -> Snapshot:
    grid = BeautifulSoup(html, "html.parser").select_one(".home__blocks-grid")
    numbered = [(_card_number(el), el) for el in grid.find_all(class_=True)] if grid else []
    cards = sorted(
        (_read_card(number, el) for number, el in numbered if number is not None),
        key=lambda c: c.number,
    )
    position = 0
    for i, card in enumerate(cards):
        if card.kind == "article" or (card.kind == "magazine" and MAGAZINE_HIDES_A_POSITION):
            position += 1
            cards[i] = replace(card, position=position)
    return Snapshot(cards=tuple(cards), taken_at=taken_at)
