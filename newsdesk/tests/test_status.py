import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from conftest import FIXTURES
from newsdesk.arrivals import Arrival, detect_arrivals
from newsdesk.homepage import parse_homepage
from newsdesk.status import History, NewArticles, Staleness, homepage_status
from newsdesk.workdays import parse_bank_holidays
from newsdesk.wordpress import Article, by_url, parse_posts

BANK_HOLIDAYS = parse_bank_holidays(json.loads((FIXTURES / "bank_holidays_2026-11-23.json").read_text()))
CAPTURED = datetime(2026, 11, 23, 16, 31, tzinfo=UTC)  # when the live homepage was captured
CHART_PUBLISHED = {35271: datetime(2026, 11, 23, 13, 12, 18, tzinfo=UTC), 35250: datetime(2026, 11, 12, 11, 58, 1, tzinfo=UTC)}


def wordpress():
    posts = []
    for name in ("question_page1_2026-11-23.json", "question_homepage_older_2026-11-23.json",
                 "question_new_article_2026-11-24.json"):
        posts += json.loads((FIXTURES / name).read_text())
    return by_url(parse_posts(posts))


def status(snapshots, now, arrivals=(), articles=None):
    history = History(
        snapshots=list(snapshots),
        arrivals=list(arrivals),
        articles=articles or wordpress(),
        chart_published=CHART_PUBLISHED,
    )
    return homepage_status(history, now=now, bank_holidays=BANK_HOLIDAYS)


def test_before_any_arrival_homepage_staleness_is_estimated_from_article_dates(homepage_html):
    homepage = status([parse_homepage(homepage_html(), taken_at=CAPTURED)], now=CAPTURED).homepage
    # The latest date among the homepage's articles: the 2020 pandemics article, modified at 14:25 on 12 Nov.
    assert homepage.since == datetime(2026, 11, 12, 14, 25, 7, tzinfo=UTC)
    assert homepage.working_days == 7
    assert homepage.light == "red"
    assert homepage.estimated


FRIDAY = datetime(2026, 11, 27, 10, 0, tzinfo=UTC)


def with_repost_arriving(homepage_html, at):
    """The live homepage, then the re-post arriving at `at`: snapshots and arrivals."""
    before = parse_homepage(homepage_html(), taken_at=CAPTURED)
    after = parse_homepage(homepage_html("_repost"), taken_at=at)
    return [before, after], detect_arrivals(before, after, wordpress())


@pytest.mark.parametrize(
    ("now", "working_days", "light"),
    [
        (FRIDAY + timedelta(hours=8), 0, "green"),  # same day
        (datetime(2026, 11, 30, 7, 30, tzinfo=UTC), 1, "amber"),  # the Monday after
        (datetime(2026, 12, 1, 7, 30, tzinfo=UTC), 2, "red"),  # the Tuesday after
    ],
)
def test_homepage_staleness_counts_working_days_since_the_last_arrival(homepage_html, now, working_days, light):
    snapshots, arrivals = with_repost_arriving(homepage_html, at=FRIDAY)
    homepage = status(snapshots, now=now, arrivals=arrivals).homepage
    assert (homepage.since, homepage.working_days, homepage.light) == (FRIDAY, working_days, light)
    assert not homepage.estimated


def test_article_edits_after_tracking_began_do_not_move_the_estimate(homepage_html):
    articles = wordpress()
    pandemics = articles["https://www.economicsobservatory.com/does-environmental-damage-increase-risk-pandemics"]
    articles[pandemics.url] = replace(pandemics, modified=datetime(2026, 11, 24, 10, 0, tzinfo=UTC))
    snapshots = [
        parse_homepage(homepage_html(), taken_at=CAPTURED),
        parse_homepage(homepage_html(), taken_at=CAPTURED + timedelta(days=1)),
    ]
    homepage = status(snapshots, now=CAPTURED + timedelta(days=1), articles=articles).homepage
    # The pandemics article's earlier modified date is overwritten, so the estimate falls back to the
    # next latest date: the lead article's publish date, 08:00 on 12 Nov.
    assert homepage.since == datetime(2026, 11, 12, 8, 0, tzinfo=UTC)
    assert homepage.estimated


def test_before_any_chart_change_chart_staleness_is_estimated_from_its_publish_date(homepage_html):
    chart = status([parse_homepage(homepage_html(), taken_at=CAPTURED)], now=CAPTURED).chart
    assert chart.since == datetime(2026, 11, 23, 13, 12, 18, tzinfo=UTC)
    assert (chart.working_days, chart.light) == (0, "green")
    assert chart.estimated


# Chart staleness: 0 on the working day the chart changes, then whole working days since the
# change, but at least 1. Here it changed at 10:00 on Friday 27 November.
@pytest.mark.parametrize(
    ("now", "working_days", "light"),
    [
        (datetime(2026, 11, 27, 18, 0, tzinfo=UTC), 0, "green"),  # the same day
        (datetime(2026, 11, 30, 7, 30, tzinfo=UTC), 1, "green"),  # Monday: under a day, but shown as 1
        (datetime(2026, 12, 1, 7, 30, tzinfo=UTC), 1, "green"),  # Tuesday: 1 day 21.5 hours
        (datetime(2026, 12, 2, 7, 30, tzinfo=UTC), 2, "amber"),
        (datetime(2026, 12, 3, 7, 30, tzinfo=UTC), 3, "red"),
    ],
)
def test_chart_staleness_counts_working_days_since_the_chart_changed(homepage_html, now, working_days, light):
    snapshots = [
        parse_homepage(homepage_html("_new_chart"), taken_at=CAPTURED),  # chart 35250
        parse_homepage(homepage_html(), taken_at=FRIDAY),  # chart 35271
        parse_homepage(homepage_html(), taken_at=FRIDAY + timedelta(hours=2)),
    ]
    chart = status(snapshots, now=now).chart
    assert (chart.since, chart.working_days, chart.light) == (FRIDAY, working_days, light)
    assert not chart.estimated


ADAM_SMITH_ENVIRONMENT = "https://www.economicsobservatory.com/what-would-adam-smith-think-about-todays-environmental-challenges"
NATIONAL_DEBT = "https://www.economicsobservatory.com/national-debt-and-democracy-what-has-been-the-uks-experience"


def test_before_any_lead_change_its_time_at_position_1_is_estimated_from_its_dates(homepage_html):
    lead = status([parse_homepage(homepage_html(), taken_at=CAPTURED)], now=CAPTURED).lead
    assert lead.url == ADAM_SMITH_ENVIRONMENT
    assert lead.since == datetime(2026, 11, 12, 8, 0, tzinfo=UTC)  # its publish date
    assert lead.working_days == 7
    assert lead.flagged
    assert lead.estimated


@pytest.mark.parametrize(
    ("now", "working_days", "flagged"),
    [
        (datetime(2026, 12, 1, 7, 30, tzinfo=UTC), 2, False),
        (datetime(2026, 12, 2, 7, 30, tzinfo=UTC), 3, True),
    ],
)
def test_a_new_lead_counts_from_when_it_reached_position_1(homepage_html, now, working_days, flagged):
    snapshots = [
        parse_homepage(homepage_html(), taken_at=CAPTURED),
        parse_homepage(homepage_html("_reshuffle"), taken_at=FRIDAY),  # National debt moves up to position 1
    ]
    lead = status(snapshots, now=now).lead
    assert (lead.url, lead.since, lead.working_days, lead.flagged) == (NATIONAL_DEBT, FRIDAY, working_days, flagged)
    assert not lead.estimated


def test_new_articles_already_on_the_homepage_when_tracking_began_are_estimated(homepage_html):
    made_up = Article(99999, "https://www.economicsobservatory.com/what-did-the-autumn-budget-mean-for-households",
                      "What did the autumn budget mean for households?",
                      published=datetime(2026, 11, 23, 9, 0, tzinfo=UTC), modified=datetime(2026, 11, 23, 9, 0, tzinfo=UTC))
    articles = {**wordpress(), made_up.url: made_up}
    first = parse_homepage(homepage_html("_new_article"), taken_at=CAPTURED)
    new_articles = status([first], now=CAPTURED, articles=articles).new_articles
    assert (new_articles.count, new_articles.light) == (1, "amber")
    assert new_articles.estimated


def test_with_nothing_published_in_7_days_new_articles_are_red(homepage_html):
    # The live homepage's newest article was published on 12 Nov, 11 days before.
    new_articles = status([parse_homepage(homepage_html(), taken_at=CAPTURED)], now=CAPTURED).new_articles
    assert (new_articles.count, new_articles.light) == (0, "red")


def new_arrival(post_id, arrived_at, kind="new"):
    return Arrival(post_id, f"https://www.economicsobservatory.com/post-{post_id}", "A title", 1, 1,
                   published=arrived_at - timedelta(hours=1), kind=kind, arrived_at=arrived_at)


def test_new_articles_counts_each_new_article_arriving_in_the_last_7_days_once(homepage_html):
    now = datetime(2026, 12, 7, 7, 30, tzinfo=UTC)
    arrivals = [
        new_arrival(1, datetime(2026, 11, 30, 7, 0, tzinfo=UTC)),  # just over 7 days before: not counted
        new_arrival(2, datetime(2026, 12, 1, 9, 0, tzinfo=UTC)),
        new_arrival(3, datetime(2026, 12, 2, 9, 0, tzinfo=UTC)),
        new_arrival(3, datetime(2026, 12, 3, 9, 0, tzinfo=UTC)),  # the same article arriving again
        new_arrival(4, datetime(2026, 12, 4, 9, 0, tzinfo=UTC), kind="repost"),  # re-posts don't count
        new_arrival(5, datetime(2026, 12, 4, 11, 0, tzinfo=UTC)),
    ]
    snapshots = [parse_homepage(homepage_html(), taken_at=CAPTURED), parse_homepage(homepage_html(), taken_at=now)]
    new_articles = status(snapshots, now=now, arrivals=arrivals).new_articles
    assert (new_articles.count, new_articles.light) == (3, "green")
    assert not new_articles.estimated


def test_each_articles_time_on_the_homepage_is_estimated_before_it_has_arrived(homepage_html):
    on_homepage = status([parse_homepage(homepage_html(), taken_at=CAPTURED)], now=CAPTURED).on_homepage
    sick = on_homepage["https://www.economicsobservatory.com/is-our-economy-making-us-sick-and-what-can-we-do-about-it"]
    assert sick.since == datetime(2026, 10, 15, 7, 50, tzinfo=UTC)  # its publish date
    assert (sick.working_days, sick.estimated) == (27, True)
    assert len(on_homepage) == 13


def test_an_article_that_arrived_counts_its_time_on_the_homepage_from_its_arrival(homepage_html):
    snapshots, arrivals = with_repost_arriving(homepage_html, at=FRIDAY)
    now = datetime(2026, 11, 30, 7, 30, tzinfo=UTC)
    repost = status(snapshots, now=now, arrivals=arrivals).on_homepage[
        "https://www.economicsobservatory.com/why-is-health-related-economic-inactivity-on-the-rise"
    ]
    assert (repost.since, repost.working_days, repost.estimated) == (FRIDAY, 1, False)


@pytest.mark.parametrize(
    ("now", "working_days"),
    [
        (datetime(2026, 11, 24, 11, 23, tzinfo=UTC), 1),  # Tuesday
        (datetime(2026, 11, 25, 7, 30, tzinfo=UTC), 1),  # Wednesday's digest: not yet 2 whole days
        (datetime(2026, 11, 25, 13, 30, tzinfo=UTC), 2),  # Wednesday afternoon
    ],
)
def test_a_chart_changed_at_1pm_on_monday_reads_1_day_until_wednesday_afternoon(homepage_html, now, working_days):
    chart = status([parse_homepage(homepage_html(), taken_at=CAPTURED)], now=now).chart
    assert chart.working_days == working_days



def test_an_article_out_from_behind_the_magazine_card_keeps_an_estimated_time_on_the_homepage(homepage_html):
    # On 24 Nov post 35122 came out from behind the Magazine card. Nobody moved it, so its time on the
    # homepage is estimated from its WordPress dates (published 30 Oct), not restarted.
    monday = parse_homepage(homepage_html(), taken_at=CAPTURED)
    tuesday = parse_homepage((FIXTURES / "homepage_2026-11-24.html").read_text(),
                             taken_at=datetime(2026, 11, 24, 10, 58, tzinfo=UTC))
    arrivals = detect_arrivals(monday, tuesday, wordpress())
    now = datetime(2026, 11, 24, 11, 30, tzinfo=UTC)
    productivity = status([monday, tuesday], now=now, arrivals=arrivals).on_homepage[
        "https://www.economicsobservatory.com/have-better-data-solved-the-uks-productivity-puzzle"
    ]
    assert (productivity.since, productivity.working_days, productivity.estimated) == (
        datetime(2026, 10, 30, 9, 30, tzinfo=UTC), 17, True)


def test_each_light_has_a_plain_label():
    since = datetime(2026, 11, 23, 9, 0, tzinfo=UTC)
    assert [Staleness(since, 0, light, False).label for light in ("green", "amber", "red")] == ["Fresh", "Update due", "Stale"]
    assert [NewArticles(0, light, False).label for light in ("green", "amber", "red")] == ["On track", "Low", "None"]
