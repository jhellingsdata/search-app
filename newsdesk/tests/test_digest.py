import json
from html import unescape
from datetime import UTC, datetime, timedelta

import pytest

from conftest import FIXTURES
from fakes import FakeClaude, replying, story
from newsdesk.arrivals import detect_arrivals
from newsdesk.digest import build_digest, is_digest_day, render_html, render_text, shorten
from newsdesk.homepage import parse_homepage
from newsdesk.news import NewsItem
from newsdesk.ons import DataRelease
from newsdesk.store import Store
from newsdesk.stories import StoriesFailed, make_stories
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


def digest(store, stories=None):
    return build_digest(store, WEDNESDAY_DIGEST, BANK_HOLIDAYS, stories)


# The news: two news items and a data release since Tuesday's digest

BORROWING = NewsItem("https://news.example/borrowing", "UK borrowing higher than expected", "Borrowing was £17bn.",
                     datetime(2026, 11, 24, 11, 50, tzinfo=UTC))
TAKEOVER = NewsItem("https://news.example/takeover", "Football club takeover approved", "A new owner.",
                    datetime(2026, 11, 24, 13, 30, tzinfo=UTC))
FINANCES = DataRelease(
    "/releases/publicsectorfinancesukoctober2026", "Public sector finances, UK: October 2026",
    "How much the public sector borrowed and owes.", datetime(2026, 11, 24, 7, 0, tzinfo=UTC), "Public sector finances, UK",
    "https://www.ons.gov.uk/economy/governmentpublicsectorandtaxes/publicsectorfinance/bulletins/publicsectorfinances/october2026",
    ("Public sector net borrowing was £17.4 billion in October 2026.",))


def news(store, claude=None):
    """The stories a digest run makes: one matching a priority topic, citing the data release, and one not."""
    store.record_news_poll("bbc-business", datetime(2026, 11, 24, 14, 0, tzinfo=UTC), "ok", [BORROWING, TAKEOVER])
    claude = claude or FakeClaude(replying(
        story("Borrowing overshoots", BORROWING.headline, topic="Debt, interest rates and government bond markets",
              gist="Borrowing overshoots forecasts", releases=(FINANCES.title,)),
        story("Takeover approved", TAKEOVER.headline, gist="Club takeover approved"),
        figures={FINANCES.title: "Borrowing £17.4bn in October"},
    ))
    return make_stories(store, claude, WEDNESDAY_DIGEST, releases=lambda since, now: (FINANCES,))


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


def test_the_news_follows_the_homepage_map_in_the_agreed_order(store):
    run = news(store)
    html, text = render_html(digest(store, run)), render_text(digest(store, run))
    headings = ["Status", "Homepage map", "News in brief", "Priority topics", "Economics news", "Data releases", "New on ECO"]
    places = [html.index(f">{heading}</div>") for heading in headings] + [html.index("Health:")]
    assert places == sorted(places)
    places = [text.index(f"\n{heading.upper()}\n") for heading in headings] + [text.index("Health:")]
    assert places == sorted(places)


def test_without_a_stories_run_the_digest_has_no_news(store):
    html = render_html(digest(store))
    assert "News in brief" not in html and "Priority topics" not in html


def test_the_news_in_brief_groups_the_stories_and_ends_with_the_headline_figures(store):
    run = news(store)
    text = render_text(digest(store, run))
    brief = text.split("NEWS IN BRIEF")[1].split("PRIORITY TOPICS")[0]
    assert [line for line in brief.splitlines() if line] == [
        "Priority topics", "1. [Debt and rates] Borrowing overshoots forecasts",
        "Economics news", "2. Club takeover approved",
        "New data", "[Public finances] Borrowing £17.4bn in October",
    ]
    html = render_html(digest(store, run))
    assert f'<a href="{FINANCES.link}" style="color:#122b39;">Borrowing £17.4bn in October</a>' in html


def test_each_story_gives_its_summary_then_its_bulletins_and_news_items(store):
    run = news(store)
    text = render_text(digest(store, run))
    section = text.split("\nPRIORITY TOPICS\n")[1].split("\nECONOMICS NEWS\n")[0]
    assert "1. Borrowing overshoots [Debt and rates]\nWhat happened, and why it matters." in section
    bulletin = f"ONS, 24 Nov: {FINANCES.title}\n    {FINANCES.link}"
    item = f"BBC, 24 Nov: {BORROWING.headline}\n    {BORROWING.link}"
    assert bulletin in section and item in section and section.index(bulletin) < section.index(item)
    html = render_html(digest(store, run))
    assert f'BBC, 24 Nov: <a href="{BORROWING.link}"' in html
    assert ">Debt and rates</span>" in html


def test_the_data_releases_give_each_release_with_its_time_and_line(store):
    text = render_text(digest(store, news(store)))
    data = text.split("\nDATA RELEASES\n")[1].split("\nNEW ON ECO\n")[0]
    assert f"{FINANCES.title}, Tue 24 Nov 07:00\nBorrowing £17.4bn in October\n  {FINANCES.link}" in data


def test_when_the_news_fails_the_digest_still_goes_out_and_says_so(store):
    failed = digest(store, StoriesFailed("Claude's reply was cut off"))
    for version in (render_html(failed), render_text(failed)):
        assert "The news couldn't be summarised today" in version
        assert "Priority topics" not in version and "PRIORITY TOPICS" not in version
        assert "Homepage map" in version or "HOMEPAGE MAP" in version


def test_a_day_without_news_says_so(store):
    quiet = make_stories(store, FakeClaude(), WEDNESDAY_DIGEST, releases=lambda since, now: ())
    text = render_text(digest(store, quiet))
    assert "No news stories since the last digest." in text
    assert "No ONS data releases since the last digest." in text


def test_the_email_uses_eco_fonts_without_loading_circular_std(store):
    # DECISIONS.md, 14 Dec: Circular Std where it's installed, then Roboto from Google Fonts.
    # Circular Std is licensed, so it isn't loaded from the web.
    html = unescape(render_html(digest(store)))
    assert "'Circular Std',Roboto,sans-serif" in html and "family=Roboto" in html
    assert "Helvetica" not in html and "Arial" not in html
    assert "CircularStd-" not in html


def test_a_story_lists_its_5_newest_news_items_then_says_how_many_more(store):
    items = [NewsItem(f"https://news.example/plan-{n}", f"Plan report {n}", "", datetime(2026, 11, 24, 8 + n, 0, tzinfo=UTC))
             for n in range(7)]
    store.record_news_poll("bbc-politics", datetime(2026, 11, 24, 16, 0, tzinfo=UTC), "ok", items)
    run = make_stories(store, FakeClaude(replying(story("The plan", *(item.headline for item in items)))), WEDNESDAY_DIGEST)
    text, html = render_text(digest(store, run)), render_html(digest(store, run))
    shown = [f"Plan report {n}" for n in (6, 5, 4, 3, 2)]
    for version in (text, html):
        assert all(headline in version for headline in shown)
        assert "Plan report 1" not in version and "Plan report 0" not in version
        assert "and 2 more news items" in version


def test_the_digest_opens_with_its_sections_and_what_each_holds(store):
    with_news = digest(store, news(store))
    assert with_news.contents == [
        ("Status", None), ("Homepage map", None), ("News in brief", None),
        ("Priority topics", 1), ("Economics news", 1), ("Data releases", 1), ("New on ECO", 1),
    ]
    text = render_text(with_news)
    assert ("In this digest: Status, Homepage map, News in brief, Priority topics (1), Economics news (1), "
            "Data releases (1), New on ECO (1).") in text
    assert text.index("In this digest") < text.index("\nSTATUS\n")
    html = render_html(with_news)
    assert html.index("In this digest") < html.index(">Status</div>")
    assert '<a href="#priority-topics"' in html and 'id="priority-topics"' in html  # each name links to its section


def test_without_the_news_the_contents_list_the_homepage_sections(store):
    assert digest(store).contents == [("Status", None), ("Homepage map", None), ("New on ECO", 1)]
