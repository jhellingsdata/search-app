import json
from datetime import UTC, datetime, timedelta

from conftest import FIXTURES
from fakes import FakeResponse, FakeWeb
from newsdesk.collect import collect
from newsdesk.storage import LocalArchive
from newsdesk.store import Store

ECO = "https://www.economicsobservatory.com"
FIRST = datetime(2026, 11, 23, 16, 31, tzinfo=UTC)


def fixture(name):
    return (FIXTURES / name).read_text()


def web(homepage: str) -> FakeWeb:
    """The outside world as the collect run sees it, with the given homepage."""
    question_index = json.loads(fixture("question_page1_2026-11-23.json"))
    question_index += json.loads(fixture("question_homepage_older_2026-11-23.json"))
    return FakeWeb({
        f"{ECO}/": FakeResponse(homepage),
        f"{ECO}/wp-json/wp/v2/question": FakeResponse(question_index, headers={"X-WP-TotalPages": "1"}),
        f"{ECO}/wp-json/wp/v2/user-charts/35271": FakeResponse(fixture("user_chart_35271.json")),
        f"{ECO}/wp-json/wp/v2/user-charts/35250": FakeResponse({"date_gmt": "2026-11-12T11:58:01"}),
        "https://www.gov.uk/bank-holidays.json": FakeResponse(fixture("bank_holidays_2026-11-23.json")),
    })


def run(store, html, at, tmp_path):
    return collect(store, web(html), LocalArchive(tmp_path), now=at)


def test_the_first_collect_records_a_snapshot_and_estimates_the_status(homepage_html, tmp_path):
    result = run(Store(), homepage_html(""), FIRST, tmp_path)
    assert (result.flags, result.arrivals) == ([], [])
    assert (result.status.homepage.light, result.status.homepage.estimated) == ("red", True)
    assert (tmp_path / "raw/homepage/2026/11/23/1631.html.gz").exists()


def test_a_later_collect_records_the_arrival(homepage_html, tmp_path):
    store = Store()
    run(store, homepage_html(""), FIRST, tmp_path)
    result = run(store, homepage_html("_repost"), FIRST + timedelta(hours=2), tmp_path)
    assert [(a.post_id, a.kind, a.position) for a in result.arrivals] == [(34921, "repost", 4)]
    assert (result.status.homepage.light, result.status.homepage.estimated) == ("green", False)
    assert store.arrivals() == result.arrivals


def test_a_flagged_snapshot_is_skipped_when_looking_for_arrivals(homepage_html, tmp_path):
    store = Store()
    run(store, homepage_html(""), FIRST, tmp_path)
    broken = run(store, homepage_html("_broken"), FIRST + timedelta(hours=2), tmp_path)
    later = run(store, homepage_html("_repost"), FIRST + timedelta(hours=4), tmp_path)
    assert broken.flags and broken.arrivals == []
    assert [a.post_id for a in later.arrivals] == [34921]  # compared with the first, good snapshot
    assert store.snapshot_count() == 3


def test_an_article_card_linking_to_something_that_isnt_an_eco_article_is_flagged(homepage_html, tmp_path):
    html = homepage_html().replace(f"{ECO}/nice-work", f"{ECO}/not-a-question-post")
    result = run(Store(), html, FIRST, tmp_path)
    assert result.flags == [f"card 15 links to {ECO}/not-a-question-post, which isn't an ECO article"]
