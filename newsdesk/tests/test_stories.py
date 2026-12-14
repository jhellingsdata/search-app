"""Grouping the news into stories (P2 step 5): which news items go to Claude, what's asked, and
how the reply is checked, selected and stored. Claude itself is a stand-in (fakes.FakeClaude)."""

import re
from datetime import UTC, datetime, timedelta

import pytest

from fakes import FakeClaude
from newsdesk.news import NewsItem
from newsdesk.stories import (
    BEDROCK_MODEL,
    ECONOMICS_STORIES,
    PriorityTopic,
    StoriesFailed,
    load_priority_topics,
    make_stories,
    render_stories,
)
from newsdesk.store import Store

NOW = datetime(2026, 12, 15, 7, 30, tzinfo=UTC)  # Tuesday's digest
LAST_DIGEST = datetime(2026, 12, 14, 7, 30, tzinfo=UTC)
TOPICS = (
    PriorityTopic("Debt and government bond markets", "Debt", "Borrowing, gilts and the fiscal rules.",
                  ("Gilt yields climb to their highest level since 1998",)),
    PriorityTopic("English devolution", "Devolution", "Powers and money for England's regions.",
                  ("Metro mayors given single funding pots",)),
)


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=UTC)


def item(headline: str, published: datetime, standfirst: str = "") -> NewsItem:
    slug = re.sub(r"\W+", "-", headline.lower()).strip("-")
    return NewsItem(f"https://news.example/{slug}", headline, standfirst or f"More on {headline.lower()}.", published)


GILTS = item("Gilt yields climb as borrowing disappoints", at(14, 9, 40), "Ten-year yields rose to 4.9%.")
BORROWING = item("UK borrowing higher than expected", at(14, 11, 50), "Borrowing was £17bn in November.")
FOOTBALL = item("Football club takeover approved", at(14, 13, 30))
MAYORS = item("Mayors get new powers over transport", at(14, 17, 0))
OLD = item("Retail sales fell in October", at(13, 9, 0))
BACKLOG = item("A long read from last week", at(10, 12, 0))


@pytest.fixture
def store():
    store = Store()
    store.record_digest(LAST_DIGEST, "ECO digest Mon 14 Dec")
    store.record_news_poll("bbc-business", at(13, 10), "ok", [OLD])
    store.record_news_poll("ft-uk-economy", at(14, 10), "ok", [GILTS])
    store.record_news_poll("bbc-business", at(14, 12), "ok", [BORROWING])
    store.record_news_poll("bbc-economy", at(14, 12), "ok", [BORROWING])
    store.record_news_poll("bbc-politics", at(14, 14), "ok", [FOOTBALL])
    store.record_news_poll("economist-britain", at(14, 16), "ok", [BACKLOG])
    store.record_news_poll("bbc-politics", at(14, 18), "ok", [MAYORS])
    yield store
    store.close()


def news_text(request) -> str:
    return request["messages"][0]["content"]


def sent(request) -> dict[str, str]:
    """The news items in a request to Claude: headline -> the id Claude refers to it by."""
    return {m["headline"]: m["id"] for m in re.finditer(r"^(?P<id>n\d+) · .*\n(?P<headline>.+)$", news_text(request), re.M)}


def story(headline, *items, economic=True, topic="none", opinion=False, summary="What happened, and why it matters.",
          gist="The point, in one line."):
    return {"headline": headline, "gist": gist, "summary": summary, "news_items": list(items),
            "economic_angle": economic, "opinion": opinion, "priority_topic": topic}


def replying(*stories):
    """A reply naming news items by headline; the stand-in swaps in the ids the request used."""
    def reply(request):
        ids = sent(request)
        return {"stories": [{**s, "news_items": [ids.get(h, h) for h in s["news_items"]]} for s in stories]}
    return reply


# Which news items are sent


def test_sends_the_news_items_first_seen_since_the_last_digest(store):
    claude = FakeClaude()
    make_stories(store, claude, NOW, TOPICS)
    assert set(sent(claude.requests[0])) == {GILTS.headline, BORROWING.headline, FOOTBALL.headline, MAYORS.headline}


def test_leaves_out_items_published_well_before_the_window(store):
    # The Economist's backlog was first seen yesterday but published days earlier: old news.
    claude = FakeClaude()
    make_stories(store, claude, NOW, TOPICS)
    assert BACKLOG.headline not in news_text(claude.requests[0])


def test_each_item_carries_its_sources_time_and_standfirst_but_no_link(store):
    claude = FakeClaude()
    make_stories(store, claude, NOW, TOPICS)
    text = news_text(claude.requests[0])
    block = re.search(rf"^n\d+ · (.*)\n{re.escape(BORROWING.headline)}\n(.*)$", text, re.M)
    assert block.group(1) == "BBC Business, BBC Economy · Mon 14 Dec 11:50"
    assert block.group(2) == BORROWING.standfirst
    assert "https://" not in text


def test_without_a_previous_digest_the_window_is_the_last_24_hours():
    store = Store()
    store.record_news_poll("bbc-business", at(14, 6), "ok", [OLD])  # 25.5 hours before NOW
    store.record_news_poll("ft-uk-economy", at(14, 10), "ok", [GILTS])
    claude = FakeClaude()
    run = make_stories(store, claude, NOW, TOPICS)
    assert set(sent(claude.requests[0])) == {GILTS.headline}
    assert run.since == NOW - timedelta(hours=24)


def test_a_given_start_overrides_the_window(store):
    claude = FakeClaude()
    make_stories(store, claude, NOW, TOPICS, since=at(14, 15))
    assert set(sent(claude.requests[0])) == {MAYORS.headline}


def test_no_news_means_no_call_to_claude(store):
    claude = FakeClaude()
    run = make_stories(store, claude, NOW, TOPICS, since=at(14, 19))
    assert claude.requests == []
    assert run.items_sent == 0 and run.stories == ()


# What Claude is asked


def test_asks_opus_in_london_for_a_reply_in_a_fixed_shape(store):
    claude = FakeClaude()
    make_stories(store, claude, NOW, TOPICS)
    request = claude.requests[0]
    assert request["model"] == BEDROCK_MODEL == "anthropic.claude-opus-5-5"
    assert request["output_config"]["effort"] == "high"
    schema = request["output_config"]["format"]["schema"]
    story_schema = schema["properties"]["stories"]["items"]
    assert story_schema["properties"]["priority_topic"]["enum"] == [
        "Debt and government bond markets", "English devolution", "none"]
    assert set(story_schema["required"]) == {"headline", "gist", "summary", "news_items", "economic_angle", "opinion",
                                             "priority_topic"}
    assert "temperature" not in request


def test_the_brief_describes_every_priority_topic_with_its_examples(store):
    claude = FakeClaude()
    make_stories(store, claude, NOW, TOPICS)
    system = claude.requests[0]["system"]
    for topic in TOPICS:
        assert topic.name in system and topic.description in system
        assert all(example in system for example in topic.examples)
    assert "British English" in system
    assert "BoE" in system  # widely known abbreviations keep headlines and gists short


# How the reply is checked and selected


def test_the_reply_becomes_ranked_stories_linked_to_their_news_items(store):
    claude = FakeClaude(replying(
        story("Borrowing overshoots and gilt yields rise", GILTS.headline, BORROWING.headline,
              topic="Debt and government bond markets", summary="Borrowing was £17bn in November.",
              gist="Borrowing overshoots, pushing up gilt yields"),
        story("Mayors gain transport powers", MAYORS.headline, economic=False, topic="English devolution"),
    ))
    run = make_stories(store, claude, NOW, TOPICS)
    first, second = run.stories
    assert (first.rank, first.headline, first.summary) == (1, "Borrowing overshoots and gilt yields rise",
                                                           "Borrowing was £17bn in November.")
    assert first.gist == "Borrowing overshoots, pushing up gilt yields" and not first.opinion
    assert set(first.links) == {GILTS.link, BORROWING.link}
    assert first.priority_topic == "Debt and government bond markets" and first.economic_angle
    assert (second.rank, second.links, second.priority_topic) == (2, (MAYORS.link,), "English devolution")


def test_no_priority_topic_is_recorded_as_none(store):
    claude = FakeClaude(replying(story("Borrowing overshoots", BORROWING.headline)))
    (only,) = make_stories(store, claude, NOW, TOPICS).stories
    assert only.priority_topic is None


def test_unknown_news_item_ids_are_dropped_and_so_are_stories_left_with_none(store):
    claude = FakeClaude(replying(
        story("Borrowing overshoots", BORROWING.headline, "n99"),
        story("A story about nothing we sent", "n98"),
    ))
    run = make_stories(store, claude, NOW, TOPICS)
    assert [(s.headline, s.links) for s in run.stories] == [("Borrowing overshoots", (BORROWING.link,))]


def test_stories_without_an_economic_angle_are_dropped_unless_they_match_a_priority_topic(store):
    claude = FakeClaude(replying(
        story("Football club sold", FOOTBALL.headline, economic=False),
        story("Mayors gain transport powers", MAYORS.headline, economic=False, topic="English devolution"),
        story("Borrowing overshoots", BORROWING.headline),
    ))
    run = make_stories(store, claude, NOW, TOPICS)
    assert [(s.rank, s.headline) for s in run.stories] == [(1, "Mayors gain transport powers"), (2, "Borrowing overshoots")]


def test_a_story_made_only_of_opinion_pieces_is_kept_only_if_it_matches_a_priority_topic(store):
    claude = FakeClaude(replying(
        story("Columnist says the high street needs help", FOOTBALL.headline, opinion=True),
        story("Columnist backs more powers for mayors", MAYORS.headline, opinion=True, topic="English devolution"),
        story("Borrowing overshoots", BORROWING.headline),
    ))
    run = make_stories(store, claude, NOW, TOPICS)
    assert [(s.headline, s.opinion) for s in run.stories] == [
        ("Columnist backs more powers for mayors", True), ("Borrowing overshoots", False)]


def test_keeps_the_top_economics_stories_and_every_priority_topic_story(store):
    economics = [story(f"Economics story {n}", BORROWING.headline) for n in range(1, 8)]
    priority = [story(f"Priority story {n}", MAYORS.headline, economic=False, topic="English devolution") for n in (1, 2)]
    claude = FakeClaude(replying(*economics[:3], priority[0], *economics[3:], priority[1]))
    run = make_stories(store, claude, NOW, TOPICS)
    kept = [s.headline for s in run.stories]
    assert kept == ["Economics story 1", "Economics story 2", "Economics story 3", "Priority story 1",
                    "Economics story 4", "Economics story 5", "Priority story 2"]
    assert sum(s.priority_topic is None for s in run.stories) == ECONOMICS_STORIES == 5


def test_a_refusal_fails_the_run_and_stores_nothing(store):
    claude = FakeClaude(stop_reason="refusal",
                        stop_details={"type": "refusal", "category": None, "explanation": "Declined."})
    with pytest.raises(StoriesFailed, match="declined"):
        make_stories(store, claude, NOW, TOPICS)
    assert store.latest_stories() is None


def test_a_reply_cut_off_at_the_token_limit_fails_the_run(store):
    claude = FakeClaude(stop_reason="max_tokens")
    with pytest.raises(StoriesFailed, match="cut off"):
        make_stories(store, claude, NOW, TOPICS)


# What's stored


def test_the_run_is_stored_with_its_tokens_and_estimated_cost(store):
    claude = FakeClaude(replying(story("Borrowing overshoots", BORROWING.headline, GILTS.headline)),
                        input_tokens=12_000, output_tokens=3_000)
    run = make_stories(store, claude, NOW, TOPICS)
    assert (run.items_sent, run.input_tokens, run.output_tokens) == (4, 12_000, 3_000)
    assert run.cost_usd == pytest.approx(12_000 * 4.40e-6 + 3_000 * 22.00e-6)
    assert store.latest_stories() == run


# The priority topics and the dry-run page


def test_the_priority_topics_ship_with_the_package():
    topics = load_priority_topics()
    assert len(topics) == 5
    assert len({t.name for t in topics}) == len({t.tag for t in topics}) == 5
    assert all(t.description and len(t.examples) >= 3 for t in topics)
    assert all(len(t.tag) <= 16 for t in topics)
    assert "Official statistics and data quality" in {t.name for t in topics}


def test_the_dry_run_page_shows_each_story_in_brief_then_in_detail_with_tokens_and_cost(store):
    claude = FakeClaude(replying(
        story("Borrowing overshoots and gilt yields rise", GILTS.headline, BORROWING.headline,
              topic="Debt and government bond markets", gist="Borrowing overshoots, pushing up gilt yields"),
        story("Columnist backs more powers for mayors", MAYORS.headline, opinion=True, topic="English devolution"),
    ))
    run = make_stories(store, claude, NOW, TOPICS)
    page = render_stories(run, store, TOPICS)
    brief, detail = page.split("In detail")
    assert "Borrowing overshoots, pushing up gilt yields" in brief
    assert "Borrowing overshoots and gilt yields rise" in detail
    assert "Opinion" in page


def test_priority_topics_show_as_short_tags(store):
    claude = FakeClaude(replying(story("Borrowing overshoots", BORROWING.headline, topic="Debt and government bond markets")))
    page = render_stories(make_stories(store, claude, NOW, TOPICS), store, TOPICS)
    assert '<span class="tag">Debt</span>' in page
    assert "Debt and government bond markets" not in page


def test_each_news_item_shows_its_publisher_and_date_newest_first(store):
    # The date shows at a glance whether a later news item has overtaken an earlier one.
    claude = FakeClaude(replying(story("Borrowing overshoots", GILTS.headline, OLD.headline, BORROWING.headline)))
    page = render_stories(make_stories(store, claude, NOW, TOPICS, since=at(13, 9)), store, TOPICS)
    lines = [f'BBC, 14 Dec: <a href="{BORROWING.link}">{BORROWING.headline}</a>',
             f'FT, 14 Dec: <a href="{GILTS.link}">{GILTS.headline}</a>',
             f'BBC, 13 Dec: <a href="{OLD.link}">{OLD.headline}</a>']
    assert all(line in page for line in lines)
    assert page.index(lines[0]) < page.index(lines[1]) < page.index(lines[2])
    assert "FT UK economy" not in page and "BBC Economy" not in page


def test_the_page_uses_eco_fonts_loaded_from_the_web(store):
    page = render_stories(make_stories(store, FakeClaude(replying()), NOW, TOPICS), store, TOPICS)
    assert "'Circular Std', Roboto" in page and "fonts.googleapis.com" in page
    assert "Helvetica" not in page and "Arial" not in page


def test_the_page_ends_with_the_tokens_and_cost(store):
    claude = FakeClaude(replying(story("Borrowing overshoots", BORROWING.headline)))
    page = render_stories(make_stories(store, claude, NOW, TOPICS), store, TOPICS)
    assert "12,000" in page and "3,000" in page and "$0.12" in page
