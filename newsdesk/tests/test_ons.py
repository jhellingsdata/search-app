"""Reading the ONS data releases published since the last digest (P2 step 12): which releases count,
which are headline releases, which bulletin each links to, and the main points behind the figures.
ONS itself is a stand-in (fakes.FakeWeb) serving responses saved on 15 and 16 Dec 2026."""

import json
from datetime import UTC, datetime
from pathlib import Path

from fakes import FakeResponse, FakeWeb
from newsdesk.ons import CALENDAR_API, SITE, data_releases, load_headline_releases

FIXTURES = Path(__file__).parent / "fixtures"
SINCE = datetime(2026, 12, 15, 7, 30, tzinfo=UTC)  # Tuesday's digest
NOW = datetime(2026, 12, 16, 7, 30, tzinfo=UTC)  # Wednesday's


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text()


def release_page(*documents: tuple[str, str]) -> FakeResponse:
    """A release page's JSON listing its bulletins, as (uri, title) pairs."""
    return FakeResponse({"related_documents": [{"uri": uri, "title": title} for uri, title in documents]})


def bulletin(*points: str) -> FakeResponse:
    items = "".join(f"<li><p>{point}</p></li>" for point in points)
    return FakeResponse(f'<html><body><div id="main-points" class="section__content--markdown"><section>'
                        f'<header><h2>1. Main points</h2></header><ul>{items}</ul></section></div></body></html>')


CPI_BULLETIN = "/economy/inflationandpriceindices/bulletins/consumerpriceinflation/november2026"
PPI_BULLETIN = "/economy/inflationandpriceindices/bulletins/producerpriceinflation/november2026"
TRADE_ARTICLE = "/businessindustryandtrade/internationaltrade/articles/internationaltradeinuknationsregionsandcities/2024"


def ons_web(**overrides) -> FakeWeb:
    """ONS as it stood on the morning of 16 Dec: the calendar, and the pages behind the releases
    published between Tuesday's digest and Wednesday's."""
    routes = {
        CALENDAR_API: FakeResponse(fixture("ons_calendar_2026-12-16.json")),
        f"{SITE}/releases/consumerpriceinflationuknovember2026/data": FakeResponse(fixture("ons_release_cpi_2026-12-16.json")),
        f"{SITE}{CPI_BULLETIN}": FakeResponse(fixture("ons_bulletin_cpi_2026-12-16.html")),
        f"{SITE}/releases/producerpriceinflationuknovember2026/data": release_page(
            (PPI_BULLETIN, "Producer price inflation, UK: November 2026")),
        f"{SITE}{PPI_BULLETIN}": bulletin("Producer input prices fell by 0.9% in the 12 months to November 2026."),
        f"{SITE}/releases/internationaltradeinuknationsregionsandcities2024/data": release_page(
            (TRADE_ARTICLE, "International trade in UK nations, regions and cities: 2024")),
    }
    routes.update(overrides)
    return FakeWeb(routes)


def test_sends_the_releases_published_since_the_last_digest_leaving_out_time_series():
    releases = data_releases(ons_web(), SINCE, NOW)

    # The labour market releases came out at 07:00 on Tuesday, before Tuesday's digest; the
    # releases at 09:30 on Wednesday come after this one. CPI and PPI also have time series releases.
    assert [(release.title, release.published) for release in releases] == [
        ("International trade in UK nations, regions and cities: 2024", datetime(2026, 12, 15, 9, 30, tzinfo=UTC)),
        ("Consumer price inflation, UK: November 2026", datetime(2026, 12, 16, 7, 0, tzinfo=UTC)),
        ("Producer price inflation, UK: November 2026", datetime(2026, 12, 16, 7, 0, tzinfo=UTC)),
    ]


def test_leaves_out_cancelled_releases():
    calendar = json.loads(fixture("ons_calendar_2026-12-16.json"))
    for release in calendar["releases"]:
        if release["uri"] == "/releases/producerpriceinflationuknovember2026":
            release["description"]["cancelled"] = True

    releases = data_releases(ons_web(**{CALENDAR_API: FakeResponse(calendar)}), SINCE, NOW)

    assert "Producer price inflation, UK: November 2026" not in [release.title for release in releases]


def calendar_entry(slug: str, title: str, published: str = "2026-12-16T07:00:00.000Z") -> dict:
    return {"uri": f"/releases/{slug}", "description": {
        "title": title, "summary": f"About {title}.", "release_date": published, "cancelled": False, "published": True}}


def test_marks_the_headline_releases():
    releases = data_releases(ons_web(), SINCE, NOW)

    assert {release.title: release.headline for release in releases} == {
        "International trade in UK nations, regions and cities: 2024": None,
        "Consumer price inflation, UK: November 2026": "Consumer price inflation, UK",
        "Producer price inflation, UK: November 2026": "Producer price inflation, UK",
    }


def test_matches_headline_releases_whatever_their_case_and_punctuation():
    # Titles the ONS has used in the last few months, beside the usual "UK Labour Market" and
    # "Retail sales, Great Britain".
    calendar = {"releases": [
        calendar_entry("uklabourmarketdecember2026", "UK Labour market: December 2026"),
        calendar_entry("retailsalesgreatbritainnovember2026", "Retail Sales; Great Britain: November 2026"),
        calendar_entry("labourmarketintheregionsoftheukdecember2026", "Labour market in the regions of the UK: December 2026"),
    ]}
    web = ons_web(**{
        CALENDAR_API: FakeResponse(calendar),
        f"{SITE}/releases/uklabourmarketdecember2026/data": release_page(),
        f"{SITE}/releases/retailsalesgreatbritainnovember2026/data": release_page(),
        f"{SITE}/releases/labourmarketintheregionsoftheukdecember2026/data": release_page(),
    })

    releases = data_releases(web, SINCE, NOW)

    assert {release.title: release.headline for release in releases} == {
        "UK Labour market: December 2026": "UK Labour Market",
        "Retail Sales; Great Britain: November 2026": "Retail sales, Great Britain",
        "Labour market in the regions of the UK: December 2026": None,
    }


def by_title(releases) -> dict:
    return {release.title: release for release in releases}


def test_a_headline_release_links_to_its_bulletin_and_brings_its_main_points():
    cpi = by_title(data_releases(ons_web(), SINCE, NOW))["Consumer price inflation, UK: November 2026"]

    assert cpi.link == f"{SITE}{CPI_BULLETIN}"
    assert cpi.main_points[2] == ("The Consumer Prices Index (CPI) rose by 3.6% in the 12 months to November 2026, "
                                  "unchanged from the previous month.")
    assert len(cpi.main_points) == 7


LABOUR_MARKET = "/employmentandlabourmarket/peopleinwork/employmentandemployeetypes/bulletins"


def labour_market_web(**overrides) -> FakeWeb:
    """ONS on the morning of 15 Dec, when the labour market release came out with four bulletins."""
    return ons_web(**{
        CALENDAR_API: FakeResponse({"releases": [calendar_entry("uklabourmarketdecember2026", "UK Labour Market: December 2026",
                                                                "2026-12-15T07:00:00.000Z")]}),
        f"{SITE}/releases/uklabourmarketdecember2026/data": FakeResponse(fixture("ons_release_labour_market_2026-12-15.json")),
        f"{SITE}{LABOUR_MARKET}/uklabourmarket/december2026": FakeResponse(fixture("ons_bulletin_labour_market_overview_2026-12-15.html")),
        f"{SITE}{LABOUR_MARKET}/employmentintheuk/december2026": FakeResponse(fixture("ons_bulletin_employment_2026-12-15.html")),
        f"{SITE}{LABOUR_MARKET}/averageweeklyearningsingreatbritain/december2026": FakeResponse(fixture("ons_bulletin_earnings_2026-12-15.html")),
        f"{SITE}{LABOUR_MARKET}/jobsandvacanciesintheuk/december2026": FakeResponse(fixture("ons_bulletin_vacancies_2026-12-15.html")),
        **overrides,
    })


def test_a_headline_release_with_several_bulletins_links_to_the_one_named_and_reads_them_all():
    (labour_market,) = data_releases(labour_market_web(), datetime(2026, 12, 14, 11, 48, tzinfo=UTC),
                                     datetime(2026, 12, 15, 7, 30, tzinfo=UTC))

    assert labour_market.link == f"{SITE}{LABOUR_MARKET}/uklabourmarket/december2026"
    points = "\n".join(labour_market.main_points)
    # The overview has no main points, only an overview; the figures are in the other three bulletins.
    assert labour_market.main_points[0].startswith("The latest figures continue to show a mixed picture.")
    assert "The estimated UK unemployment rate decreased by 0.4 percentage points on the year and 0.3 on the quarter, to 4.7%." in points
    assert "Annual growth in employees' average earnings was 3.4% for regular earnings" in points
    assert "Early estimates suggest there were 704,000 vacancies in September to November 2026" in points


def test_another_release_links_to_its_bulletin_without_reading_it():
    web = ons_web()

    trade = by_title(data_releases(web, SINCE, NOW))["International trade in UK nations, regions and cities: 2024"]

    assert trade.link == f"{SITE}{TRADE_ARTICLE}"
    assert trade.main_points == ()
    assert f"{SITE}{TRADE_ARTICLE}" not in web.requested


def test_a_release_without_a_bulletin_links_to_its_calendar_page():
    web = ons_web(**{f"{SITE}/releases/internationaltradeinuknationsregionsandcities2024/data": release_page()})

    trade = by_title(data_releases(web, SINCE, NOW))["International trade in UK nations, regions and cities: 2024"]

    assert trade.link == f"{SITE}/releases/internationaltradeinuknationsregionsandcities2024"


def test_a_failing_calendar_gives_no_releases_and_never_fails_the_run(caplog):
    for failure in (FakeResponse("Service unavailable", status=503), ConnectionError("ONS unreachable")):
        assert data_releases(ons_web(**{CALENDAR_API: failure}), SINCE, NOW) == ()
    assert "ONS release calendar" in caplog.text


def test_a_release_whose_page_fails_links_to_its_calendar_page(caplog):
    web = ons_web(**{f"{SITE}/releases/consumerpriceinflationuknovember2026/data": FakeResponse("Bad gateway", status=502)})

    cpi = by_title(data_releases(web, SINCE, NOW))["Consumer price inflation, UK: November 2026"]

    assert cpi.link == f"{SITE}/releases/consumerpriceinflationuknovember2026"
    assert cpi.main_points == ()
    assert "/releases/consumerpriceinflationuknovember2026" in caplog.text


def test_a_bulletin_that_fails_is_skipped_and_the_others_still_read(caplog):
    web = labour_market_web(**{f"{SITE}{LABOUR_MARKET}/employmentintheuk/december2026": ConnectionError("reset")})

    (labour_market,) = data_releases(web, datetime(2026, 12, 14, 11, 48, tzinfo=UTC), datetime(2026, 12, 15, 7, 30, tzinfo=UTC))

    points = "\n".join(labour_market.main_points)
    assert "The estimated UK unemployment rate decreased by 0.4 percentage points" not in points  # Employment in the UK
    assert "704,000 vacancies" in points
    assert labour_market.link == f"{SITE}{LABOUR_MARKET}/uklabourmarket/december2026"
    assert "employmentintheuk" in caplog.text


def test_requests_to_the_ons_site_are_spaced_a_second_apart():
    pauses = []

    data_releases(ons_web(), SINCE, NOW, pause=pauses.append)

    # Three release pages and two bulletins (CPI and PPI) on www.ons.gov.uk; the calendar API is
    # on another host.
    assert pauses == [1.0] * 4


def test_a_release_links_to_its_own_bulletin_not_an_older_related_article():
    # As the private rent and house prices release did on 16 Dec 2026.
    calendar = {"releases": [calendar_entry("privaterentandhousepricesukdecember2026", "Private rent and house prices, UK: December 2026",
                                            "2026-12-16T09:30:00.000Z")]}
    web = ons_web(**{
        CALENDAR_API: FakeResponse(calendar),
        f"{SITE}/releases/privaterentandhousepricesukdecember2026/data": release_page(
            ("/economy/inflationandpriceindices/articles/housingpricesinyourarea/2024-03-20", "Housing prices in your area"),
            ("/economy/inflationandpriceindices/bulletins/privaterentandhousepricesuk/december2026",
             "Private rent and house prices, UK: December 2026"),
        ),
    })

    (rents,) = data_releases(web, SINCE, datetime(2026, 12, 16, 10, 0, tzinfo=UTC))

    assert rents.link == f"{SITE}/economy/inflationandpriceindices/bulletins/privaterentandhousepricesuk/december2026"


def test_the_headline_releases_ship_with_the_package_each_with_a_short_tag():
    headlines = load_headline_releases()
    assert len(headlines) == 8
    assert len({headline.tag for headline in headlines}) == 8
    assert all(len(headline.tag) <= 17 for headline in headlines)  # fits the In brief tag column
