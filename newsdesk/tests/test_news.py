from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from conftest import feed_xml, news_routes
from fakes import FakeResponse, FakeWeb
from newsdesk.news import NEWS_SOURCES, canonical_link, parse_feed, poll_news
from newsdesk.storage import LocalArchive
from newsdesk.store import Store

# Two hours after the feeds were captured.
NOW = datetime(2026, 12, 14, 14, 0, tzinfo=UTC)
SOURCES = {source.slug: source for source in NEWS_SOURCES}
FIXTURE_ITEMS = {"bbc-business": 5, "bbc-economy": 5, "bbc-politics": 5, "ft-uk-economy": 5, "ft-uk-politics": 5,
                 "ft-global-economy": 5, "economist-britain": 6, "boe-news": 5}


@pytest.mark.parametrize("slug", FIXTURE_ITEMS)
def test_every_feed_parses_into_news_items(slug):
    items = parse_feed(feed_xml(slug))
    assert len(items) == FIXTURE_ITEMS[slug]
    for item in items:
        assert item.headline and item.headline == item.headline.strip()
        assert item.link.startswith("https://") and "?" not in item.link and "#" not in item.link
        assert item.published.tzinfo is not None


def test_a_news_item_keeps_its_headline_standfirst_link_and_publish_time():
    first = parse_feed(feed_xml("bbc-economy"))[0]
    assert first.headline == "UK economy stalls in October but overall growth robust"
    assert first.standfirst == "The economy failed to grow in October, which was weaker than analysts had expected."
    assert first.link == "https://www.bbc.co.uk/news/articles/c34gnyrvexzpo"
    assert first.published == datetime(2026, 12, 11, 10, 7, 51, tzinfo=UTC)


def test_curly_quotes_survive_a_feed_served_without_a_charset():
    # The Economist serves `text/xml` with no charset, so the feed's own encoding must win.
    headlines = [item.headline for item in parse_feed(feed_xml("economist-britain"))]
    assert "Andy Burnham’s drive to end rough sleeping is off to a bad start" in headlines


def test_standfirsts_are_plain_text():
    xml = b"""<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><item>
      <title>Rates &amp; rents</title><link>https://example.com/a</link>
      <description><![CDATA[<p>Rents rose <b>4%</b> &amp; more</p>]]></description>
      <pubDate>Mon, 14 Dec 2026 09:00:00 GMT</pubDate></item></channel></rss>"""
    item = parse_feed(xml)[0]
    assert (item.headline, item.standfirst) == ("Rates & rents", "Rents rose 4% & more")


def test_items_without_a_headline_or_link_are_skipped_and_a_missing_date_is_left_empty():
    xml = b"""<rss version="2.0"><channel>
      <item><title>No link</title></item>
      <item><link>https://example.com/no-title</link></item>
      <item><title>Undated</title><link>https://example.com/undated</link></item>
    </channel></rss>"""
    items = parse_feed(xml)
    assert [(i.headline, i.published) for i in items] == [("Undated", None)]


@pytest.mark.parametrize("url, expected", [
    ("https://www.bbc.co.uk/news/articles/c34gnyrvexzpo?at_medium=RSS&at_campaign=rss",
     "https://www.bbc.co.uk/news/articles/c34gnyrvexzpo"),
    ("https://www.bbc.co.uk/news/articles/c34gnyrvexzpo#0", "https://www.bbc.co.uk/news/articles/c34gnyrvexzpo"),
    ("https://www.ft.com/content/1129bac1-bfcb-4162-b94a-2f5c8175fda6?syn-25a6b1a6=1",
     "https://www.ft.com/content/1129bac1-bfcb-4162-b94a-2f5c8175fda6"),
    ("http://www.economist.com/britain/2026/12/12/x", "https://www.economist.com/britain/2026/12/12/x"),
])
def test_links_are_compared_without_tracking_parameters(url, expected):
    assert canonical_link(url) == expected


def poll(store, tmp_path, web=None, now=NOW):
    return poll_news(store, web or FakeWeb(news_routes()), LocalArchive(tmp_path), now)


def test_a_poll_stores_the_recent_items_from_every_news_source(tmp_path):
    store = Store()
    results = poll(store, tmp_path)
    assert {r.source: r.outcome for r in results} == {slug: "ok" for slug in SOURCES}
    links = {item.link for item in store.news_items()}
    assert "https://www.bbc.co.uk/news/articles/c34gnyrvexzpo" in links
    assert all((tmp_path / f"raw/feeds/{slug}/2026/12/14/1400.xml.gz").exists() for slug in SOURCES)


def test_a_link_in_two_news_sources_is_one_news_item_seen_in_both(tmp_path):
    store = Store()
    poll(store, tmp_path)
    shared = [item for item in store.news_items() if item.sources == ("bbc-business", "bbc-economy")]
    assert len(shared) == 1
    # FT's UK economy and UK politics sections both carry the high-street piece.
    high_street = [item for item in store.news_items() if item.headline.startswith("Labour misunderstands")]
    assert [item.sources for item in high_street] == [("ft-uk-economy", "ft-uk-politics")]


def test_items_more_than_7_days_old_are_ignored(tmp_path):
    store = Store()
    results = {r.source: r for r in poll(store, tmp_path)}
    assert all(item.published >= NOW - timedelta(days=7) for item in store.news_items())
    assert results["economist-britain"].items == 4  # its last 2 items date from April
    # 11 and 9 Dec count; 7 Dec at 08:30 is just over 7 days before NOW, and the last dates from September.
    assert results["boe-news"].items == 2


def test_an_undated_item_counts_as_published_when_first_seen(tmp_path):
    xml = b"""<rss version="2.0"><channel><item><title>Undated</title><link>https://example.com/u</link></item>
      </channel></rss>"""
    store = Store()
    poll(store, tmp_path, FakeWeb({**news_routes(), SOURCES["boe-news"].feed: FakeResponse(xml)}))
    undated = [item for item in store.news_items() if item.link == "https://example.com/u"]
    assert [item.published for item in undated] == [NOW]


def test_a_failing_source_is_recorded_and_the_others_still_stored(tmp_path):
    routes = {**news_routes(),
              SOURCES["ft-uk-economy"].feed: FakeResponse("Forbidden", status=403),
              SOURCES["bbc-politics"].feed: ConnectionError("connection refused"),
              SOURCES["boe-news"].feed: FakeResponse("<html>not a feed"),}
    store = Store()
    outcomes = {r.source: r.outcome for r in poll(store, tmp_path, FakeWeb(routes))}
    assert outcomes["ft-uk-economy"] == "failed: HTTP 403"
    assert outcomes["bbc-politics"].startswith("failed: ConnectionError")
    assert outcomes["boe-news"].startswith("failed: not a feed")
    assert outcomes["bbc-economy"] == "ok"
    assert store.news_items()


def test_a_second_poll_adds_nothing_twice_and_asks_only_for_changes(tmp_path):
    ft = SOURCES["ft-uk-economy"].feed
    first_routes = {**news_routes(), ft: FakeResponse(feed_xml("ft-uk-economy"), headers={"ETag": 'W/"2f26"'})}
    store = Store()
    first = {r.source: r for r in poll(store, tmp_path, FakeWeb(first_routes))}
    count = len(store.news_items())

    web = FakeWeb({**news_routes(), ft: FakeResponse("", status=304)})
    second = {r.source: r for r in poll(store, tmp_path, web, now=NOW + timedelta(hours=2))}
    assert web.headers_sent[ft]["If-None-Match"] == 'W/"2f26"'
    assert second["ft-uk-economy"].outcome == "not modified"
    # BBC Business is polled first, so the item the two share is new only there.
    assert (first["bbc-business"].new_items, first["bbc-economy"].new_items) == (5, 4)
    assert second["bbc-economy"].new_items == 0
    assert len(store.news_items()) == count


def test_a_reworded_headline_replaces_the_old_wording_but_keeps_when_it_was_first_seen(tmp_path):
    economy = SOURCES["bbc-economy"].feed
    store = Store()
    poll(store, tmp_path)
    reworded = feed_xml("bbc-economy").replace(b"UK economy stalls in October", b"UK economy shrinks in October")
    poll(store, tmp_path, FakeWeb({**news_routes(), economy: FakeResponse(reworded)}), now=NOW + timedelta(hours=2))
    item = next(i for i in store.news_items() if i.link == "https://www.bbc.co.uk/news/articles/c34gnyrvexzpo")
    assert item.headline.startswith("UK economy shrinks in October")
    assert item.first_seen == NOW


def test_news_items_can_be_read_back_from_a_given_time(tmp_path):
    store = Store()
    poll(store, tmp_path)
    later_link = "https://example.com/later"
    xml = f"""<rss version="2.0"><channel><item><title>Later</title><link>{later_link}</link>
      <pubDate>Mon, 14 Dec 2026 15:00:00 GMT</pubDate></item></channel></rss>""".encode()
    poll(store, tmp_path, FakeWeb({**news_routes(), SOURCES["boe-news"].feed: FakeResponse(xml)}),
         now=NOW + timedelta(hours=2))
    assert [item.link for item in store.news_items(first_seen_after=NOW)] == [later_link]


def test_a_news_source_is_empty_when_nothing_has_come_from_it_for_24_hours():
    store = Store()
    item = [parse_feed(feed_xml("bbc-economy"))[0]]
    hours_ago = lambda h: NOW - timedelta(hours=h)  # noqa: E731
    store.record_news_poll("failing", hours_ago(20), "failed: HTTP 403", [])
    store.record_news_poll("failing", hours_ago(2), "failed: HTTP 403", [])
    store.record_news_poll("broke-yesterday", hours_ago(30), "ok", item)
    store.record_news_poll("broke-yesterday", hours_ago(2), "failed: not a feed", [])
    store.record_news_poll("empty-feed", hours_ago(2), "ok", [])
    store.record_news_poll("unchanged", hours_ago(26), "ok", item)
    store.record_news_poll("unchanged", hours_ago(2), "not modified", [])
    store.record_news_poll("fine", hours_ago(2), "ok", item)
    assert store.empty_news_sources(NOW) == ["broke-yesterday", "empty-feed", "failing"]


def test_news_counts_for_the_health_line(tmp_path):
    store = Store()
    poll(store, tmp_path)
    assert store.news_counts_since(NOW - timedelta(hours=24)) == (len(store.news_items()), 8)


def test_feeds_on_the_same_site_are_fetched_one_at_a_time_a_second_apart(tmp_path):
    # The FT's robots.txt asks for a 1-second crawl delay; the Newsdesk keeps to it everywhere.
    pauses = []
    poll_news(Store(), FakeWeb(news_routes()), LocalArchive(tmp_path), NOW, pause=pauses.append)
    # 3 BBC feeds and 3 FT feeds: 2 pauses each. The Economist and the Bank of England have one feed each.
    assert pauses == [1.0] * 4


def test_every_polled_feed_is_documented_in_news_sources_md():
    doc = (Path(__file__).parents[1] / "NEWS_SOURCES.md").read_text()
    assert [s.feed for s in NEWS_SOURCES if f"`{s.feed}`" not in doc] == []
