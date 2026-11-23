from datetime import UTC, datetime, timedelta

from newsdesk.arrivals import Arrival
from newsdesk.homepage import parse_homepage
from newsdesk.store import Store

NOW = datetime(2026, 11, 23, 16, 31, tzinfo=UTC)


def test_a_good_snapshot_reads_back_as_it_was_saved(homepage_html, tmp_path):
    snapshot = parse_homepage(homepage_html(), taken_at=NOW)
    store = Store(tmp_path / "newsdesk.db")
    store.record_snapshot(snapshot, [], "raw/homepage/2026/11/23/1631.html.gz", {}, [])
    store.close()
    assert Store(tmp_path / "newsdesk.db").good_snapshots() == [snapshot]


def test_flagged_snapshots_are_kept_but_are_not_good(homepage_html):
    store = Store()
    good = parse_homepage(homepage_html(), taken_at=NOW)
    broken = parse_homepage(homepage_html("_broken"), taken_at=NOW + timedelta(hours=2))
    store.record_snapshot(good, [], None, {}, [])
    store.record_snapshot(broken, list(broken.flags), None, {}, [])
    assert store.snapshot_count() == 2
    assert store.latest_good_snapshot() == good


def test_arrivals_read_back_as_they_were_saved(homepage_html):
    store = Store()
    arrival = Arrival(34921, "https://www.economicsobservatory.com/why-is-health-related-economic-inactivity-on-the-rise",
                      "Why is health-related economic inactivity on the rise?", 4, 6,
                      datetime(2026, 10, 12, 7, 0, tzinfo=UTC), "repost", NOW)
    store.record_snapshot(parse_homepage(homepage_html("_repost"), taken_at=NOW), [], None, {}, [arrival])
    assert store.arrivals() == [arrival]
