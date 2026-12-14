"""Group the news into stories (P2 step 5), with one call to Claude Opus 5.5 on Bedrock in London.

Claude gets the news items first seen since the last digest. It groups them into stories, ranks
them, writes a headline, a one-line gist and a short summary for each, and says whether each has
an economic angle, whether it rests only on opinion pieces, and which priority topic it matches.
The code then checks the reply, keeps the top economics stories and every story matching a
priority topic, and stores the result.

Deployed, the client is `anthropic.AnthropicBedrock(aws_region=BEDROCK_REGION)`, which signs
requests with the function's own AWS credentials (DECISIONS.md, 14 Dec 2026: Claude in London).
"""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from importlib.resources import files

import yaml
from jinja2 import Environment, PackageLoader, select_autoescape
from pydantic import BaseModel, ValidationError

from newsdesk.clock import UK
from newsdesk.news import PUBLISHERS, SOURCE_NAMES

BEDROCK_REGION = "eu-west-2"
BEDROCK_MODEL = "anthropic.claude-opus-5-5"
MODEL_NAME = "Claude Opus 5.5"
EFFORT = "high"  # grouping and ranking the news is editorial judgement
MAX_TOKENS = 32_000  # thinking counts towards this; streaming keeps a long reply clear of timeouts
CANDIDATE_STORIES = 8  # economics stories Claude may return, before the code keeps the top ones
ECONOMICS_STORIES = 5  # economics stories kept, besides those matching a priority topic
DEFAULT_WINDOW = timedelta(hours=24)  # when there's no previous digest
BACKLOG_ALLOWANCE = timedelta(days=1)  # items published longer before the window opened are old news
NO_TOPIC = "none"
# Bedrock's in-region price for Opus 5.5 in London, in US dollars per token. An estimate, from a
# third party's list of Bedrock rates on 14 Dec 2026: 10% above Anthropic's own price, as Bedrock
# charges for in-region use. Check it against the AWS bill.
INPUT_PRICE = 4.40 / 1_000_000
OUTPUT_PRICE = 22.00 / 1_000_000

_templates = Environment(loader=PackageLoader("newsdesk"), autoescape=select_autoescape(), trim_blocks=True)


class StoriesFailed(RuntimeError):
    """Claude's reply couldn't be used. Nothing is stored."""


@dataclass(frozen=True)
class PriorityTopic:
    name: str
    tag: str  # a word or two, for the page and the digest
    description: str
    examples: tuple[str, ...]


@dataclass(frozen=True)
class Story:
    rank: int  # 1 is the most important
    headline: str
    gist: str  # the story and why it matters, in one line
    summary: str
    links: tuple[str, ...]  # the news items it draws on
    economic_angle: bool
    opinion: bool  # drawn only from opinion pieces, not from reporting
    priority_topic: str | None


@dataclass(frozen=True)
class StoriesRun:
    made_at: datetime
    since: datetime  # news items first seen after this were sent
    items_sent: int
    stories: tuple[Story, ...]
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float  # an estimate: see INPUT_PRICE


def load_priority_topics(text: str | None = None) -> tuple[PriorityTopic, ...]:
    """The priority topics in priority_topics.yaml, which ships inside the package."""
    text = text if text is not None else files("newsdesk").joinpath("priority_topics.yaml").read_text()
    return tuple(
        PriorityTopic(topic["name"], topic["tag"], " ".join(topic["description"].split()), tuple(topic["examples"]))
        for topic in yaml.safe_load(text)
    )


def make_stories(store, client, now: datetime, topics: tuple[PriorityTopic, ...] | None = None,
                 since: datetime | None = None) -> StoriesRun:
    """Group the news items first seen since the last digest (or `since`) into stories, and store them.
    Raises StoriesFailed if Claude's reply can't be used."""
    topics = topics if topics is not None else load_priority_topics()
    since = since or store.last_digest_sent_at() or now - DEFAULT_WINDOW
    items = sorted(
        (item for item in store.news_items(first_seen_after=since)
         if item.first_seen <= now and item.published >= since - BACKLOG_ALLOWANCE),
        key=lambda item: (item.published, item.link),
    )
    if not items:
        return StoriesRun(now, since, 0, (), BEDROCK_MODEL, 0, 0, 0.0)

    by_id = {f"n{number}": item for number, item in enumerate(items, start=1)}
    with client.messages.stream(
        model=BEDROCK_MODEL,
        max_tokens=MAX_TOKENS,
        system=_templates.get_template("stories_brief.txt").render(topics=topics, candidates=CANDIDATE_STORIES),
        messages=[{"role": "user", "content": _news_message(by_id, since, now)}],
        output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": _reply_schema(topics)}},
    ) as stream:
        message = stream.get_final_message()

    stories = _select(_read_reply(message, by_id, {topic.name for topic in topics}))
    usage = message.usage
    run = StoriesRun(
        made_at=now, since=since, items_sent=len(items), stories=stories, model=BEDROCK_MODEL,
        input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
        cost_usd=usage.input_tokens * INPUT_PRICE + usage.output_tokens * OUTPUT_PRICE,
    )
    store.record_stories(run)
    return run


def _publishers(item) -> str:
    """Who published a news item, once each: "FT" for an item in two FT sections."""
    return ", ".join(dict.fromkeys(PUBLISHERS.get(source, source) for source in item.sources))


def _uk_day(moment: datetime) -> str:
    return moment.astimezone(UK).strftime("%-d %b")


def _uk_time(moment: datetime) -> str:
    return moment.astimezone(UK).strftime("%a %-d %b %H:%M")


def _news_message(by_id: dict, since: datetime, now: datetime) -> str:
    lines = [f"News items first seen between {_uk_time(since)} and {_uk_time(now)}, UK time: {len(by_id)}.", ""]
    for item_id, item in by_id.items():
        sources = ", ".join(SOURCE_NAMES.get(source, source) for source in item.sources)
        lines += [f"{item_id} · {sources} · {_uk_time(item.published)}", item.headline, item.standfirst, ""]
    return "\n".join(lines)


def _reply_schema(topics: tuple[PriorityTopic, ...]) -> dict:
    story = {
        "type": "object",
        "properties": {
            "headline": {"type": "string"},
            "gist": {"type": "string"},
            "summary": {"type": "string"},
            "news_items": {"type": "array", "items": {"type": "string"}},
            "economic_angle": {"type": "boolean"},
            "opinion": {"type": "boolean"},
            "priority_topic": {"type": "string", "enum": [topic.name for topic in topics] + [NO_TOPIC]},
        },
        "required": ["headline", "gist", "summary", "news_items", "economic_angle", "opinion", "priority_topic"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {"stories": {"type": "array", "items": story}},
        "required": ["stories"],
        "additionalProperties": False,
    }


class _ReplyStory(BaseModel):
    headline: str
    gist: str
    summary: str
    news_items: list[str]
    economic_angle: bool
    opinion: bool
    priority_topic: str


class _Reply(BaseModel):
    stories: list[_ReplyStory]


def _read_reply(message, by_id: dict, topic_names: set[str]) -> list[Story]:
    """Claude's stories in its order, with news item ids turned into links. Ids that weren't sent
    are dropped, and so is a story left with none."""
    if message.stop_reason == "refusal":
        category = message.stop_details.category if message.stop_details else None
        raise StoriesFailed(f"Claude declined to group the news (category: {category or 'none given'})")
    if message.stop_reason == "max_tokens":
        raise StoriesFailed(f"Claude's reply was cut off at the token limit ({MAX_TOKENS:,})")
    text = next((block.text for block in message.content if block.type == "text"), None)
    try:
        reply = _Reply.model_validate_json(text or "")
    except ValidationError as error:
        raise StoriesFailed(f"Claude's reply didn't match the schema: {error.error_count()} errors") from error

    stories = []
    for candidate in reply.stories:
        links = tuple(dict.fromkeys(by_id[i].link for i in candidate.news_items if i in by_id))
        if not links:
            continue
        topic = candidate.priority_topic if candidate.priority_topic in topic_names else None
        stories.append(Story(0, candidate.headline.strip(), candidate.gist.strip(), candidate.summary.strip(), links,
                             candidate.economic_angle, candidate.opinion, topic))
    return stories


def _select(candidates: list[Story]) -> tuple[Story, ...]:
    """Every story matching a priority topic, and the top economics stories, ranked in Claude's order.
    A story with neither is dropped, and so is one made only of opinion pieces unless it matches a
    priority topic (DECISIONS.md, 14 Dec 2026)."""
    kept, economics = [], 0
    for story in candidates:
        if story.priority_topic is None:
            if not story.economic_angle or story.opinion or economics == ECONOMICS_STORIES:
                continue
            economics += 1
        kept.append(story)
    return tuple(replace(story, rank=rank) for rank, story in enumerate(kept, start=1))


def render_stories(run: StoriesRun, store, topics: tuple[PriorityTopic, ...] | None = None) -> str:
    """A page for reviewing a run's stories: each in one line, then in detail with its news items
    (newest first), then the tokens and cost."""
    topics = topics if topics is not None else load_priority_topics()
    items = store.news_items_by_link({link for story in run.stories for link in story.links})
    news_items = {
        story.rank: sorted((items[link] for link in story.links), key=lambda item: item.published, reverse=True)
        for story in run.stories
    }
    return _templates.get_template("stories.html").render(
        run=run, news_items=news_items, tags={topic.name: topic.tag for topic in topics},
        publishers=_publishers, uk_time=_uk_time, uk_day=_uk_day, model_name=MODEL_NAME,
        input_price=INPUT_PRICE * 1_000_000, output_price=OUTPUT_PRICE * 1_000_000,
    )
