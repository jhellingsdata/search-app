import json
from datetime import UTC, datetime, timedelta

import pytest

from conftest import FIXTURES
from newsdesk.arrivals import detect_arrivals
from newsdesk.digest import build_digest, is_digest_day, render_html, render_text, shorten
from newsdesk.homepage import parse_homepage
from newsdesk.news import NewsItem
from newsdesk.store import Store
from newsdesk.workdays import parse_bank_holidays
from newsdesk.wordpress import Article, by_url, parse_posts

ECO = "https://www.economicsobservatory.com/"
MONDAY = datetime(2026, 11, 23, 16, 31, tzinfo=UTC)  # tracking begins with the live homepage
TUESDAY_DIGEST = datetime(2026, 11, 24, 7, 30, tzinfo=UTC)
NEW_ARRIVES = datetime(2026, 11, 24, 10, 0, tzinfo=UTC)
WEDNESDAY_DIGEST = datetime(2026, 11, 25, 7, 30, tzinfo=UTC)
BANK_HOLIDAYS = parse_bank_holidays(json.loads((FIXTURES / "bank_holidays_2026-11-23.json").read_text()))
MADE_UP = Article(99999, ECO + "what-did-the-autumn-budget-mean-for-households",
                  "What did the autumn budget mean for households?",
                  published=datetime(2026, 11, 24, 7, 0, tzinfo=UTC), modified=datetime(2026, 11, 24, 7, 0, tzinfo=UTC))


@pytest.fixture
def store(homepage_html):
    """Tracking began on Monday; a digest went out on Tuesday morning; then a new article arrived."""
    posts = []
    for name in ("question_page1_2026-11-23.json", "question_homepage_older_2026-11-23.json"):
        posts += json.loads((FIXTURES / name).read_text())
    store = Store()
    store.replace_articles([*parse_posts(posts), MADE_UP], refreshed_at=NEW_ARRIVES)
    store.add_chart(35271, datetime(2026, 11, 23, 13, 12, 18, tzinfo=UTC))
    monday = parse_homepage(homepage_html(), taken_at=MONDAY)
    store.record_snapshot(monday, [], None, {}, [])
    store.record_digest(TUESDAY_DIGEST, "ECO digest Tue 24 Nov: homepage red (8 days)")
    tuesday = parse_homepage(homepage_html("_new_article"), taken_at=NEW_ARRIVES)
    articles = by_url(store.articles())
    store.record_snapshot(tuesday, [], None, {}, detect_arrivals(monday, tuesday, articles))
    return store


def digest(store):
    return build_digest(store, WEDNESDAY_DIGEST, BANK_HOLIDAYS)


def test_the_subject_gives_the_days_status(store):
    assert digest(store).subject == "ECO digest Wed 25 Nov: homepage update due (1 day)"


def test_the_digest_opens_with_the_answer(store):
    assert digest(store).headline == "The last article to arrive on the homepage came 1 working day ago, on Tue 24 Nov."


def test_the_map_marks_an_article_that_arrived_since_the_last_digest(store):
    lead = digest(store).cards[1]
    assert (lead.heading, lead.title, lead.arrival) == ("Position 1", MADE_UP.title, "new")
    assert (lead.working_days, lead.estimated, lead.background) == (1, False, "#36b7b4")


def test_the_map_greys_out_cards_that_arent_articles(store):
    cards = digest(store).cards
    assert (cards[2].heading, cards[2].background) == ("Data Hub", "#eeeef1")
    assert cards[5].note == "Changed Mon 23 Nov*. Links to the Data Hub"
    assert cards[7].heading == "Magazine"
    assert cards[7].note == "Hides position 5"


def test_new_on_eco_lists_articles_published_in_the_last_7_days_with_their_card(store):
    [item] = digest(store).new_on_eco
    assert (item.title, item.card, item.position) == (MADE_UP.title, 1, 1)


def test_the_sections_come_in_the_agreed_order(store):
    html, text = render_html(digest(store)), render_text(digest(store))
    order = ["Status", "Homepage map", "New on ECO", "Health:"]
    assert [html.index(heading) for heading in order] == sorted(html.index(heading) for heading in order)
    order = ["STATUS", "HOMEPAGE MAP", "NEW ON ECO", "Health:"]
    assert [text.index(heading) for heading in order] == sorted(text.index(heading) for heading in order)


def test_both_versions_show_the_arrival_and_the_lights(store):
    html, text = render_html(digest(store)), render_text(digest(store))
    assert ">NEW</span>" in html
    assert "Card 1: Position 1: What did the autumn budget mean for households? (1 working day) [NEW]" in text
    assert "Homepage: Update due. 1 working day since an article arrived." in text
    assert "Update due</div>" in html


def test_long_titles_are_shortened_at_a_word():
    title = "The Wealth of Nations at 250: how did Adam Smith think about the world?"
    # Cutting at "about" would make 61 characters with the ellipsis, so it cuts a word earlier.
    assert shorten(title, 60) == "The Wealth of Nations at 250: how did Adam Smith think…"
    assert shorten("Nice work", 60) == "Nice work"


def test_tile_units_agree_with_their_numbers(store):
    html = render_html(digest(store))
    assert "1 working day since an article arrived" not in html  # the number sits in its own line
    assert ">working day since an article arrived<" in html
    assert ">working day since the chart changed<" in html  # changed Monday 13:12: 1 until Wednesday 13:12


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (datetime(2026, 11, 24, 7, 30, tzinfo=UTC), True),  # a Tuesday
        (datetime(2026, 12, 28, 7, 30, tzinfo=UTC), False),  # Boxing Day's substitute day
        (datetime(2027, 3, 29, 6, 30, tzinfo=UTC), False),  # Easter Monday, 07:30 in London (BST)
    ],
)
def test_no_digest_is_sent_on_a_bank_holiday(day, expected):
    assert is_digest_day(day, BANK_HOLIDAYS) is expected


def test_an_arrival_on_the_digests_own_day_is_today(store):
    same_day = build_digest(store, datetime(2026, 11, 24, 16, 0, tzinfo=UTC), BANK_HOLIDAYS)
    assert same_day.headline == "An article arrived on the homepage today."
    text = render_text(same_day)
    assert "at position 1 since Tue 24 Nov." in text
    assert "for 0 working days" not in text


def test_the_health_line_reports_snapshots_and_news(store):
    health = digest(store).health
    assert health.startswith("Health: 1 homepage snapshot in the last 24 hours, none flagged.")
    assert "No news sources polled yet." in health


def test_the_health_line_names_an_empty_news_source(store):
    item = NewsItem("https://example.com/a", "A headline", "", WEDNESDAY_DIGEST - timedelta(hours=3))
    store.record_news_poll("bbc-economy", WEDNESDAY_DIGEST - timedelta(hours=1), "ok", [item])
    store.record_news_poll("boe-news", WEDNESDAY_DIGEST - timedelta(hours=1), "failed: HTTP 403", [])
    health = digest(store).health
    assert "2 news sources polled in the last 24 hours, giving 1 new news item." in health
    assert "Nothing from Bank of England news for 24 hours." in health
