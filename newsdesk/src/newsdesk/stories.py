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
from newsdesk.news import PUBLISHERS, SOURCE_NAMES, NewsItem
from newsdesk.ons import DataRelease, HeadlineRelease, load_headline_releases

BEDROCK_REGION = "eu-west-2"
BEDROCK_MODEL = "anthropic.claude-opus-5-5"
MODEL_NAME = "Claude Opus 5.5"
EFFORT = "high"  # grouping and ranking the news is editorial judgement
MAX_TOKENS = 32_000  # thinking counts towards this; streaming keeps a long reply clear of timeouts
CANDIDATE_STORIES = 8  # economics stories Claude may return, before the code keeps the top ones
ECONOMICS_STORIES = 5  # economics stories kept, besides those matching a priority topic
CLAUDE_TIMEOUT = 240  # seconds per attempt; the function's timeout (template.yaml) leaves room for two
NOTABLE_RELEASES = 3  # at most, besides every headline release (DECISIONS.md, 16 Dec 2026)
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
    releases: tuple[str, ...] = ()  # the data releases it draws on, by calendar uri


@dataclass(frozen=True)
class ShownRelease:
    """A data release in the Data section: every headline release, and the notable ones Claude picks."""
    release: DataRelease
    notable: bool  # False for a headline release
    line: str | None  # a headline release's figures, or why a notable release matters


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
    releases: tuple[ShownRelease, ...] = ()  # headline releases, oldest first, then notable ones


@dataclass(frozen=True)
class ShownStory:
    """A story as the stories page and the digest show it."""
    number: int  # in the order shown: the stories matching a priority topic first
    story: Story
    tag: str | None  # its priority topic's short tag
    bulletins: tuple[DataRelease, ...]  # those it draws on
    news_items: tuple[NewsItem, ...]  # those it draws on, newest first


@dataclass(frozen=True)
class ShownNews:
    """A stories run as the stories page and the digest show it."""
    run: StoriesRun
    groups: tuple[tuple[str, tuple[ShownStory, ...]], ...]  # "Priority topics", then "Economics news"; empty ones left out
    figures: tuple[tuple[str, ShownRelease], ...]  # each headline release with a line of figures, and its tag


def bedrock_client():
    """Claude on Bedrock in London, signed with the caller's AWS credentials: the function's role
    when deployed, your own when run locally."""
    from anthropic import AnthropicBedrock

    return AnthropicBedrock(aws_region=BEDROCK_REGION, timeout=CLAUDE_TIMEOUT, max_retries=1)


def load_priority_topics(text: str | None = None) -> tuple[PriorityTopic, ...]:
    """The priority topics in priority_topics.yaml, which ships inside the package."""
    text = text if text is not None else files("newsdesk").joinpath("priority_topics.yaml").read_text()
    return tuple(
        PriorityTopic(topic["name"], topic["tag"], " ".join(topic["description"].split()), tuple(topic["examples"]))
        for topic in yaml.safe_load(text)
    )


def make_stories(store, client, now: datetime, topics: tuple[PriorityTopic, ...] | None = None,
                 since: datetime | None = None, releases=None) -> StoriesRun:
    """Group the news items first seen since the last digest (or `since`) into stories, and store them.
    `releases(since, now)` gives the ONS data releases published in the same window, as
    ons.data_releases reads them. Raises StoriesFailed if Claude's reply can't be used."""
    topics = topics if topics is not None else load_priority_topics()
    since = since or store.last_digest_sent_at() or now - DEFAULT_WINDOW
    data = tuple(releases(since, now)) if releases else ()
    items = sorted(
        (item for item in store.news_items(first_seen_after=since)
         if item.first_seen <= now and item.published >= since - BACKLOG_ALLOWANCE),
        key=lambda item: (item.published, item.link),
    )
    if not items and not data:
        return StoriesRun(now, since, 0, (), BEDROCK_MODEL, 0, 0, 0.0)

    by_id = {f"n{number}": item for number, item in enumerate(items, start=1)}
    releases_by_id = {f"d{number}": release for number, release in enumerate(data, start=1)}
    with client.messages.stream(
        model=BEDROCK_MODEL,
        max_tokens=MAX_TOKENS,
        system=_templates.get_template("stories_brief.txt").render(topics=topics, candidates=CANDIDATE_STORIES),
        messages=[{"role": "user", "content": _news_message(by_id, releases_by_id, since, now)}],
        output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": _reply_schema(topics)}},
    ) as stream:
        message = stream.get_final_message()

    reply = _read_reply(message)
    stories = _select(_stories(reply, by_id, releases_by_id, {topic.name for topic in topics}))
    usage = message.usage
    run = StoriesRun(
        made_at=now, since=since, items_sent=len(items), stories=stories, model=BEDROCK_MODEL,
        input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
        cost_usd=usage.input_tokens * INPUT_PRICE + usage.output_tokens * OUTPUT_PRICE,
        releases=_shown_releases(reply, releases_by_id),
    )
    store.record_stories(run, releases_sent=data)
    return run


def _story_groups(stories: tuple[Story, ...]) -> list[tuple[str, list[tuple[int, Story]]]]:
    """The stories in the groups the page and the digest show them in, those matching a priority
    topic first, each with its number in that order. A group without stories is left out."""
    priority = [story for story in stories if story.priority_topic]
    numbered = list(enumerate(priority + [story for story in stories if not story.priority_topic], start=1))
    groups = (("Priority topics", numbered[:len(priority)]), ("Economics news", numbered[len(priority):]))
    return [(name, group) for name, group in groups if group]


def publishers(item) -> str:
    """Who published a news item, once each: "FT" for an item in two FT sections."""
    return ", ".join(dict.fromkeys(PUBLISHERS.get(source, source) for source in item.sources))


def uk_day(moment: datetime) -> str:
    return moment.astimezone(UK).strftime("%-d %b")


def _uk_time(moment: datetime) -> str:
    return moment.astimezone(UK).strftime("%a %-d %b %H:%M")


def _news_message(by_id: dict, releases_by_id: dict, since: datetime, now: datetime) -> str:
    lines = [f"News items first seen between {_uk_time(since)} and {_uk_time(now)}, UK time: {len(by_id)}.", ""]
    for item_id, item in by_id.items():
        sources = ", ".join(SOURCE_NAMES.get(source, source) for source in item.sources)
        lines += [f"{item_id} · {sources} · {_uk_time(item.published)}", item.headline, item.standfirst, ""]
    lines += [f"ONS data releases published in the same window: {len(releases_by_id)}.", ""]
    for release_id, release in releases_by_id.items():
        kind = "headline release" if release.headline else "other release"
        lines += [f"{release_id} · {kind} · {_uk_time(release.published)}", release.title]
        lines += [f"- {point}" for point in release.main_points] if release.headline else [release.summary]
        lines.append("")
    return "\n".join(lines)


def _reply_schema(topics: tuple[PriorityTopic, ...]) -> dict:
    story = {
        "type": "object",
        "properties": {
            "headline": {"type": "string"},
            "gist": {"type": "string"},
            "summary": {"type": "string"},
            "news_items": {"type": "array", "items": {"type": "string"}},
            "data_releases": {"type": "array", "items": {"type": "string"}},
            "economic_angle": {"type": "boolean"},
            "opinion": {"type": "boolean"},
            "priority_topic": {"type": "string", "enum": [topic.name for topic in topics] + [NO_TOPIC]},
        },
        "required": ["headline", "gist", "summary", "news_items", "data_releases", "economic_angle", "opinion",
                     "priority_topic"],
        "additionalProperties": False,
    }

    def release_line(field: str) -> dict:
        return {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"id": {"type": "string"}, field: {"type": "string"}},
                "required": ["id", field],
                "additionalProperties": False,
            },
        }

    return {
        "type": "object",
        "properties": {
            "stories": {"type": "array", "items": story},
            "headline_releases": release_line("figures"),
            "notable_releases": release_line("why"),
        },
        "required": ["stories", "headline_releases", "notable_releases"],
        "additionalProperties": False,
    }


class _ReplyStory(BaseModel):
    headline: str
    gist: str
    summary: str
    news_items: list[str]
    data_releases: list[str] = []
    economic_angle: bool
    opinion: bool
    priority_topic: str


class _Figures(BaseModel):
    id: str
    figures: str


class _Notable(BaseModel):
    id: str
    why: str


class _Reply(BaseModel):
    stories: list[_ReplyStory]
    headline_releases: list[_Figures] = []
    notable_releases: list[_Notable] = []


def _read_reply(message) -> _Reply:
    """Claude's reply, checked against the schema."""
    if message.stop_reason == "refusal":
        category = message.stop_details.category if message.stop_details else None
        raise StoriesFailed(f"Claude declined to group the news (category: {category or 'none given'})")
    if message.stop_reason == "max_tokens":
        raise StoriesFailed(f"Claude's reply was cut off at the token limit ({MAX_TOKENS:,})")
    text = next((block.text for block in message.content if block.type == "text"), None)
    try:
        return _Reply.model_validate_json(text or "")
    except ValidationError as error:
        raise StoriesFailed(f"Claude's reply didn't match the schema: {error.error_count()} errors") from error


def _stories(reply: _Reply, by_id: dict, releases_by_id: dict, topic_names: set[str]) -> list[Story]:
    """Claude's stories in its order, with news item ids turned into links and data release ids
    into calendar uris. Ids that weren't sent are dropped, and so is a story left with no news item."""
    stories = []
    for candidate in reply.stories:
        links = tuple(dict.fromkeys(by_id[i].link for i in candidate.news_items if i in by_id))
        if not links:
            continue
        releases = tuple(dict.fromkeys(releases_by_id[i].uri for i in candidate.data_releases if i in releases_by_id))
        topic = candidate.priority_topic if candidate.priority_topic in topic_names else None
        stories.append(Story(0, candidate.headline.strip(), candidate.gist.strip(), candidate.summary.strip(), links,
                             candidate.economic_angle, candidate.opinion, topic, releases))
    return stories


def _shown_releases(reply: _Reply, releases_by_id: dict) -> tuple[ShownRelease, ...]:
    """Every headline release, with Claude's line of figures if it gave one, then the first
    notable releases Claude picked. Ids that weren't sent are dropped."""
    figures = {entry.id: entry.figures.strip() for entry in reply.headline_releases}
    shown = [ShownRelease(release, False, figures.get(release_id))
             for release_id, release in releases_by_id.items() if release.headline]
    picked: dict[str, str] = {}
    for entry in reply.notable_releases:
        release = releases_by_id.get(entry.id)
        if release and not release.headline and entry.id not in picked and len(picked) < NOTABLE_RELEASES:
            picked[entry.id] = entry.why.strip()
    return tuple(shown + [ShownRelease(releases_by_id[i], True, why) for i, why in picked.items()])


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


def shown_news(run: StoriesRun, store, topics: tuple[PriorityTopic, ...] | None = None,
               headlines: tuple[HeadlineRelease, ...] | None = None) -> ShownNews:
    """A run's stories and headline figures as the stories page and the digest show them: the
    stories in their groups, each with its tag, bulletins and news items (newest first)."""
    topics = topics if topics is not None else load_priority_topics()
    headlines = headlines if headlines is not None else load_headline_releases()
    tags = {topic.name: topic.tag for topic in topics}
    items = store.news_items_by_link({link for story in run.stories for link in story.links})
    cited = store.data_releases_by_uri({uri for story in run.stories for uri in story.releases})

    def shown(number: int, story: Story) -> ShownStory:
        return ShownStory(
            number, story, tags.get(story.priority_topic, story.priority_topic) if story.priority_topic else None,
            tuple(cited[uri] for uri in story.releases if uri in cited),
            tuple(sorted((items[link] for link in story.links), key=lambda item: item.published, reverse=True)),
        )

    data_tags = {headline.series: headline.tag for headline in headlines}
    return ShownNews(
        run,
        tuple((name, tuple(shown(number, story) for number, story in group)) for name, group in _story_groups(run.stories)),
        tuple((data_tags.get(release.release.headline, release.release.headline), release)
              for release in run.releases if not release.notable and release.line),
    )


def render_stories(run: StoriesRun, store, topics: tuple[PriorityTopic, ...] | None = None,
                   headlines: tuple[HeadlineRelease, ...] | None = None) -> str:
    """A page for reviewing a run's stories: each in one line, then in detail with the bulletins and
    news items it draws on (news items newest first), then the data releases, then the tokens and cost."""
    return _templates.get_template("stories.html").render(
        run=run, news=shown_news(run, store, topics, headlines),
        publishers=publishers, uk_time=_uk_time, uk_day=uk_day, model_name=MODEL_NAME,
        input_price=INPUT_PRICE * 1_000_000, output_price=OUTPUT_PRICE * 1_000_000,
    )
