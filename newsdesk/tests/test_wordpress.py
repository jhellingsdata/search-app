import json
from datetime import UTC, datetime

from conftest import FIXTURES
from fakes import FakeResponse, FakeSession
from newsdesk.homepage import parse_homepage
from newsdesk.store import Store
from newsdesk.wordpress import (
    by_url,
    current_articles,
    fetch_articles,
    fetch_chart_published,
    parse_posts,
    unknown_urls,
)

PAGE_1 = json.loads((FIXTURES / "question_page1_2026-11-23.json").read_text())
OLDER = json.loads((FIXTURES / "question_homepage_older_2026-11-23.json").read_text())


def test_posts_carry_post_id_publish_date_and_plain_title():
    articles = {a.post_id: a for a in parse_posts(PAGE_1)}
    lead = articles[35179]
    assert lead.url == "https://www.economicsobservatory.com/what-would-adam-smith-think-about-todays-environmental-challenges"
    assert lead.published == datetime(2026, 11, 12, 8, 0, tzinfo=UTC)
    assert lead.modified == datetime(2026, 11, 11, 9, 12, 14, tzinfo=UTC)
    assert articles[34067].title == "Does India’s dependency on US dollars make the economy vulnerable?"


def test_fetch_reads_every_page():
    session = FakeSession(
        FakeResponse(PAGE_1, headers={"X-WP-TotalPages": "2"}),
        FakeResponse(OLDER, headers={"X-WP-TotalPages": "2"}),
    )
    articles = fetch_articles(session)
    assert len(articles) == 102
    assert [params["page"] for _, params in session.requests] == [1, 2]


def test_every_article_on_the_live_homepage_resolves(homepage_html):
    index = by_url(parse_posts(PAGE_1 + OLDER))
    articles = parse_homepage(homepage_html()).articles
    assert unknown_urls([card.url for card in articles], index) == []
    assert index[articles[2].url].post_id == 8192
    assert index[articles[2].url].published == datetime(2020, 6, 29, 22, 1, tzinfo=UTC)


def test_an_article_missing_from_the_index_is_reported_as_unknown(homepage_html):
    index = by_url(parse_posts(PAGE_1))  # page 1 stops at March 2026, so the 2020 and 2021 articles are missing
    urls = [card.url for card in parse_homepage(homepage_html()).articles]
    assert unknown_urls(urls, index) == [
        "https://www.economicsobservatory.com/does-environmental-damage-increase-risk-pandemics",
        "https://www.economicsobservatory.com/how-have-economists-thought-about-climate-change",
    ]


def test_links_match_whatever_their_trailing_slash_or_host_case():
    index = by_url(parse_posts(PAGE_1))
    assert unknown_urls(["https://WWW.economicsobservatory.com/nice-work/"], index) == []


# Refreshing the cached index

NICE_WORK = "https://www.economicsobservatory.com/nice-work"
NOT_IN_PAGE_1 = "https://www.economicsobservatory.com/does-environmental-damage-increase-risk-pandemics"


def one_page_session():
    return FakeSession(FakeResponse(PAGE_1 + OLDER, headers={"X-WP-TotalPages": "1"}))


def store_refreshed_at(moment):
    store = Store()
    store.replace_articles(parse_posts(PAGE_1), refreshed_at=moment)
    return store


def test_an_empty_cache_is_filled_from_wordpress():
    store, session = Store(), one_page_session()
    index = current_articles(store, session, [NICE_WORK], now=datetime(2026, 11, 23, 8, 0, tzinfo=UTC))
    assert NICE_WORK in index
    assert len(store.articles()) == 102


def test_a_cache_already_refreshed_today_is_used_as_it_is():
    store, session = store_refreshed_at(datetime(2026, 11, 23, 6, 0, tzinfo=UTC)), one_page_session()
    current_articles(store, session, [NICE_WORK], now=datetime(2026, 11, 23, 8, 0, tzinfo=UTC))
    assert session.requests == []


def test_the_first_look_of_a_new_day_refreshes_the_cache():
    store, session = store_refreshed_at(datetime(2026, 11, 22, 20, 0, tzinfo=UTC)), one_page_session()
    current_articles(store, session, [NICE_WORK], now=datetime(2026, 11, 23, 6, 0, tzinfo=UTC))
    assert len(session.requests) == 1


def test_days_are_counted_in_uk_time():
    # 23:30 UTC on 1 July is 00:30 on 2 July in London, so 06:00 on 2 July is the same UK day.
    store, session = store_refreshed_at(datetime(2026, 7, 1, 23, 30, tzinfo=UTC)), one_page_session()
    current_articles(store, session, [NICE_WORK], now=datetime(2026, 7, 2, 5, 0, tzinfo=UTC))
    assert session.requests == []


def test_an_unknown_article_url_refreshes_the_cache():
    store, session = store_refreshed_at(datetime(2026, 11, 23, 6, 0, tzinfo=UTC)), one_page_session()
    index = current_articles(store, session, [NOT_IN_PAGE_1], now=datetime(2026, 11, 23, 8, 0, tzinfo=UTC))
    assert index[NOT_IN_PAGE_1].post_id == 8192


def test_a_charts_publish_date_comes_from_its_user_charts_post():
    session = FakeSession(FakeResponse((FIXTURES / "user_chart_35271.json").read_text()))
    assert fetch_chart_published(session, 35271) == datetime(2026, 11, 23, 13, 12, 18, tzinfo=UTC)
    assert session.requests[0][0].endswith("/wp-json/wp/v2/user-charts/35271")
