import json
from datetime import UTC, datetime, timedelta

from conftest import FIXTURES
from newsdesk.arrivals import detect_arrivals
from newsdesk.homepage import parse_homepage
from newsdesk.wordpress import Article, by_url, parse_posts

ECO = "https://www.economicsobservatory.com/"
BEFORE = datetime(2026, 11, 23, 16, 31, tzinfo=UTC)  # when the live homepage was captured
AFTER = BEFORE + timedelta(hours=2)
MADE_UP_URL = ECO + "what-did-the-autumn-budget-mean-for-households"


def wordpress(*extra: Article) -> dict[str, Article]:
    """The articles the fixtures refer to, plus any made-up ones a test needs."""
    posts = []
    for name in ("question_page1_2026-11-23.json", "question_homepage_older_2026-11-23.json"):
        posts += json.loads((FIXTURES / name).read_text())
    return by_url([*parse_posts(posts), *extra])


def made_up_article(published: datetime) -> Article:
    return Article(99999, MADE_UP_URL, "What did the autumn budget mean for households?", published, published)


def arrivals(homepage_html, variant, articles=None, before="", after=AFTER):
    previous = parse_homepage(homepage_html(before), taken_at=BEFORE)
    current = parse_homepage(homepage_html(variant), taken_at=after)
    return detect_arrivals(previous, current, articles or wordpress())


def test_a_reshuffle_has_no_arrivals(homepage_html):
    assert arrivals(homepage_html, "_reshuffle") == []


def test_an_older_article_arriving_is_a_repost(homepage_html):
    [arrival] = arrivals(homepage_html, "_repost")
    assert arrival.post_id == 34921
    assert arrival.url == ECO + "why-is-health-related-economic-inactivity-on-the-rise"
    assert (arrival.position, arrival.card) == (4, 6)
    assert arrival.published == datetime(2026, 10, 12, 7, 0, tzinfo=UTC)
    assert arrival.kind == "repost"
    assert arrival.arrived_at == AFTER


def test_a_recently_published_article_arriving_is_a_new_article(homepage_html):
    articles = wordpress(made_up_article(published=AFTER - timedelta(hours=3)))
    [arrival] = arrivals(homepage_html, "_new_article", articles)
    assert (arrival.url, arrival.position, arrival.card) == (MADE_UP_URL, 1, 1)
    assert arrival.kind == "new"


def test_published_just_inside_7_days_is_still_new(homepage_html):
    articles = wordpress(made_up_article(published=AFTER - timedelta(days=7) + timedelta(minutes=1)))
    assert [a.kind for a in arrivals(homepage_html, "_new_article", articles)] == ["new"]


def test_published_just_over_7_days_ago_is_a_repost(homepage_html):
    articles = wordpress(made_up_article(published=AFTER - timedelta(days=7, minutes=1)))
    assert [a.kind for a in arrivals(homepage_html, "_new_article", articles)] == ["repost"]


def test_showing_the_promo_card_pushes_an_article_off_without_any_arrival(homepage_html):
    assert arrivals(homepage_html, "_promo") == []


def test_a_new_homepage_chart_is_not_an_arrival(homepage_html):
    assert arrivals(homepage_html, "_new_chart") == []


def test_an_article_that_leaves_and_comes_back_is_an_arrival(homepage_html):
    # Going back from the new-article homepage to the live one: the article that dropped off returns.
    articles = wordpress(made_up_article(published=AFTER - timedelta(hours=3)))
    [arrival] = arrivals(homepage_html, "", articles, before="_new_article")
    assert arrival.post_id == 34949
    assert (arrival.position, arrival.kind) == (13, "repost")
