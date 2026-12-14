from datetime import UTC, datetime, timedelta

from conftest import ECO, eco_web
from newsdesk.collect import collect
from newsdesk.storage import LocalArchive
from newsdesk.store import Store

FIRST = datetime(2026, 11, 23, 16, 31, tzinfo=UTC)


def run(store, html, at, tmp_path):
    return collect(store, eco_web(html), LocalArchive(tmp_path), now=at)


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


def test_a_collect_polls_the_news_too(homepage_html, tmp_path):
    store = Store()
    result = run(store, homepage_html(""), FIRST, tmp_path)
    assert {poll.outcome for poll in result.news} == {"ok"}
    assert len(result.news) == 8 and store.news_items()


def test_a_failing_news_source_doesnt_stop_the_homepage_snapshot(homepage_html, tmp_path):
    web = eco_web(homepage_html(""))
    web.routes["https://feeds.bbci.co.uk/news/business/rss.xml"] = ConnectionError("connection reset")
    result = collect(Store(), web, LocalArchive(tmp_path), now=FIRST)
    assert result.flags == [] and result.snapshot_id == 1
    assert [p.outcome.split(":")[0] for p in result.news].count("failed") == 1
