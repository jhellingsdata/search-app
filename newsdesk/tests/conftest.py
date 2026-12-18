import json
from pathlib import Path

import pytest

from fakes import FakeResponse, FakeWeb
from newsdesk.news import NEWS_SOURCES
from newsdesk.ons import CALENDAR_API

FIXTURES = Path(__file__).parent / "fixtures"
ECO = "https://www.economicsobservatory.com"


def feed_xml(slug: str) -> bytes:
    """A news source's feed as captured on 14 Dec 2026, trimmed to a few items."""
    return (FIXTURES / f"feed_{slug}_2026-12-14.xml").read_bytes()


def news_routes() -> dict:
    return {source.feed: FakeResponse(feed_xml(source.slug)) for source in NEWS_SOURCES}


def eco_web(homepage: str) -> FakeWeb:
    """The outside world as a collect run sees it, with the given homepage HTML."""
    question_index = []
    for name in ("question_page1_2026-11-23.json", "question_homepage_older_2026-11-23.json",
                 "question_new_article_2026-11-24.json"):
        question_index += json.loads((FIXTURES / name).read_text())
    return FakeWeb({
        f"{ECO}/": FakeResponse(homepage),
        f"{ECO}/wp-json/wp/v2/question": FakeResponse(question_index, headers={"X-WP-TotalPages": "1"}),
        f"{ECO}/wp-json/wp/v2/user-charts/35271": FakeResponse((FIXTURES / "user_chart_35271.json").read_text()),
        f"{ECO}/wp-json/wp/v2/user-charts/35250": FakeResponse({"date_gmt": "2026-11-12T11:58:01"}),
        "https://www.gov.uk/bank-holidays.json": FakeResponse((FIXTURES / "bank_holidays_2026-11-23.json").read_text()),
        CALENDAR_API: FakeResponse({"releases": []}),  # the ONS release calendar, for the digest's data releases
        **news_routes(),
    })


@pytest.fixture(autouse=True)
def no_waiting_between_requests(monkeypatch):
    """Polls space out requests to the same site; tests needn't wait."""
    monkeypatch.setattr("newsdesk.news.sleep", lambda seconds: None)
    monkeypatch.setattr("newsdesk.ons.sleep", lambda seconds: None)


@pytest.fixture
def homepage_html():
    """Read a saved homepage: the live capture of 23 Nov 2026, or one of its edited variants."""

    def read(variant: str = "") -> str:
        return (FIXTURES / f"homepage_2026-11-23{variant}.html").read_text()

    return read
