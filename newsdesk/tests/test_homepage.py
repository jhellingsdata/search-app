import pytest

from newsdesk.homepage import parse_homepage


def test_live_homepage_has_16_cards_numbered_1_to_16(homepage_html):
    snapshot = parse_homepage(homepage_html())
    assert [card.number for card in snapshot.cards] == list(range(1, 17))


def test_live_homepage_card_kinds(homepage_html):
    snapshot = parse_homepage(homepage_html())
    kinds = {card.number: card.kind for card in snapshot.cards}
    assert kinds.pop(2) == "data_hub"
    assert kinds.pop(5) == "chart"
    assert kinds.pop(7) == "magazine"
    assert set(kinds.values()) == {"article"}


ECO = "https://www.economicsobservatory.com/"

# The live homepage's article cards on 23 Nov 2026: (card number, URL), in position order.
LIVE_ARTICLES = [
    (1, ECO + "what-would-adam-smith-think-about-todays-environmental-challenges"),
    (3, ECO + "national-debt-and-democracy-what-has-been-the-uks-experience"),
    (4, ECO + "does-environmental-damage-increase-risk-pandemics"),
    (6, ECO + "what-was-the-economic-significance-of-the-1956-suez-crisis"),
    (8, ECO + "how-have-economists-thought-about-climate-change"),
    (9, ECO + "is-the-eurozone-heading-towards-a-new-sovereign-debt-crisis"),
    (10, ECO + "where-is-uk-public-debt-ahead-of-the-autumn-2026-budget"),
    (11, ECO + "scottish-fiscal-devolution"),
    (12, ECO + "the-wealth-of-nations-at-250-how-did-adam-smith-think-about-the-world"),
    (13, ECO + "should-the-uk-government-allow-more-north-sea-drilling-for-oil-and-gas"),
    (14, ECO + "can-higher-inflation-expectations-ever-stimulate-the-economy"),
    (15, ECO + "nice-work"),
    (16, ECO + "is-our-economy-making-us-sick-and-what-can-we-do-about-it"),
]


def test_live_homepage_articles_in_position_order(homepage_html):
    articles = parse_homepage(homepage_html()).articles
    assert [(a.position, a.number, a.url) for a in articles] == [
        (position, number, url) for position, (number, url) in enumerate(LIVE_ARTICLES, start=1)
    ]


def test_article_cards_record_their_titles(homepage_html):
    lead = parse_homepage(homepage_html()).articles[0]
    assert lead.title == "What would Adam Smith think about today’s environmental challenges?"


def test_chart_card_records_its_chart_and_link(homepage_html):
    chart = parse_homepage(homepage_html()).chart
    assert (chart.number, chart.chart_id) == (5, 35271)
    assert chart.title == "UK employers are hiring less often than before the pandemic"
    # On 23 Nov the chart card linked to the Data Hub, not to an ECO article.
    assert chart.url == ECO + "explore"


def test_a_different_homepage_chart_has_its_own_id(homepage_html):
    assert parse_homepage(homepage_html("_new_chart")).chart.chart_id == 35250


def test_a_homepage_missing_a_card_is_flagged(homepage_html):
    flags = parse_homepage(homepage_html("_broken")).flags
    assert "15 cards, expected 16" in flags
    assert "no Data Hub card" in flags


@pytest.mark.parametrize(
    "variant", ["", "_promo", "_new_chart", "_reshuffle", "_new_article", "_repost"]
)
def test_well_formed_homepages_are_not_flagged(homepage_html, variant):
    assert parse_homepage(homepage_html(variant)).flags == ()


def test_promo_card_is_recorded_with_its_link_and_leaves_12_articles(homepage_html):
    snapshot = parse_homepage(homepage_html("_promo"))
    promo = snapshot.cards[2]
    assert (promo.number, promo.kind) == (3, "promo")
    assert promo.url == ECO + "playfair-prize-2027"
    assert len(snapshot.articles) == 12
    assert (snapshot.articles[1].number, snapshot.articles[1].url) == (4, LIVE_ARTICLES[1][1])


def test_a_second_unrecognised_card_is_flagged(homepage_html):
    # Relabelling the Magazine card makes it unrecognised, so it reads as a second promo card.
    html = homepage_html("_promo").replace("MAGAZINE", "SOMETHING ELSE")
    flags = parse_homepage(html).flags
    assert "2 promo cards, expected at most 1" in flags
    assert "no Magazine card" in flags


@pytest.mark.parametrize(
    ("variant", "position", "url"),
    [
        ("_reshuffle", 1, ECO + "national-debt-and-democracy-what-has-been-the-uks-experience"),
        ("_reshuffle", 13, ECO + "should-the-uk-government-allow-more-north-sea-drilling-for-oil-and-gas"),
        ("_new_article", 1, ECO + "what-did-the-autumn-budget-mean-for-households"),
        ("_new_article", 13, ECO + "nice-work"),
        ("_repost", 4, ECO + "why-is-health-related-economic-inactivity-on-the-rise"),
        ("_repost", 5, ECO + "what-was-the-economic-significance-of-the-1956-suez-crisis"),
    ],
)
def test_edited_homepages_put_articles_in_their_new_positions(homepage_html, variant, position, url):
    articles = parse_homepage(homepage_html(variant)).articles
    assert len(articles) == 13
    assert articles[position - 1].url == url
