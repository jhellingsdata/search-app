import json
from pathlib import Path

import pytest

from fakes import FakeResponse, FakeWeb

FIXTURES = Path(__file__).parent / "fixtures"
ECO = "https://www.economicsobservatory.com"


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
    })


@pytest.fixture
def homepage_html():
    """Read a saved homepage: the live capture of 23 Nov 2026, or one of its edited variants."""

    def read(variant: str = "") -> str:
        return (FIXTURES / f"homepage_2026-11-23{variant}.html").read_text()

    return read
