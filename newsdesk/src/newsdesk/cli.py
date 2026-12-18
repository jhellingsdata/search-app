"""Command-line entry point: `uv run newsdesk <command>`."""

import argparse
import logging
import os
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from newsdesk.clock import UK
from newsdesk.collect import CollectResult, collect
from newsdesk.digest import build_digest, is_digest_day, plural, render_html, render_text
from newsdesk.handler import news_stories
from newsdesk.http import browser_session
from newsdesk.ons import data_releases
from newsdesk.stories import BEDROCK_REGION, StoriesFailed, StoriesRun, bedrock_client, make_stories, render_stories
from newsdesk.storage import LocalArchive, deployed_copy, local_store
from newsdesk.workdays import current_bank_holidays

# newsdesk/local/ (gitignored): the local database and raw archive.
LOCAL_DIR = Path(__file__).resolve().parents[2] / "local"
STACK = "newsdesk"  # the CloudFormation stack, in BEDROCK_REGION; its StateBucketName output names the bucket


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="newsdesk",
        description="Track the ECO homepage and send the daily digest.",
    )
    commands = parser.add_subparsers(dest="command", metavar="command")
    collect_parser = commands.add_parser("collect", help="snapshot the homepage and record any arrivals")
    collect_parser.add_argument(
        "--local",
        action="store_true",
        help=f"keep the database and raw pages in {LOCAL_DIR} instead of S3",
    )
    digest_parser = commands.add_parser("digest", help="build the digest, with the news from Claude")
    digest_database = digest_parser.add_mutually_exclusive_group(required=True)
    digest_database.add_argument("--local", action="store_true", help=f"run a collect on the database in {LOCAL_DIR} first")
    digest_database.add_argument(
        "--deployed",
        action="store_true",
        help="use a copy of the deployed database, downloaded from S3 and never written back",
    )
    digest_parser.add_argument(
        "--dry-run",
        action="store_true",
        help=f"write the email to {LOCAL_DIR}/digest-<date>.html (and .txt) instead of sending it",
    )
    digest_parser.add_argument(
        "--since",
        metavar="YYYY-MM-DDTHH:MM",
        type=_uk_datetime,
        help="the news to summarise: first seen after this UK time (default: since the last digest)",
    )
    stories_parser = commands.add_parser(
        "stories",
        help=f"group the news into stories with Claude, and write them to {LOCAL_DIR}/stories-<date>-<time>.html",
    )
    database = stories_parser.add_mutually_exclusive_group(required=True)
    database.add_argument("--local", action="store_true", help=f"use the database in {LOCAL_DIR}")
    database.add_argument(
        "--deployed",
        action="store_true",
        help="use a copy of the deployed database, downloaded from S3 and never written back",
    )
    stories_parser.add_argument(
        "--since",
        metavar="YYYY-MM-DDTHH:MM",
        type=_uk_datetime,
        help="send the news items first seen after this UK time (default: since the last digest, or the last 24 hours)",
    )
    return parser


def _uk_datetime(value: str) -> datetime:
    moment = datetime.fromisoformat(value)
    return moment if moment.tzinfo else moment.replace(tzinfo=UK)


def claude_client():
    """Claude on Bedrock in London, signed with your own AWS credentials."""
    return bedrock_client()


def ons_session():
    """Requests to the ONS: its release calendar, release pages and bulletins."""
    return browser_session()


def _deployed_bucket() -> str:
    if bucket := os.environ.get("NEWSDESK_BUCKET"):
        return bucket
    import boto3

    stack = boto3.client("cloudformation", region_name=BEDROCK_REGION).describe_stacks(StackName=STACK)["Stacks"][0]
    return next(output["OutputValue"] for output in stack["Outputs"] if output["OutputKey"] == "StateBucketName")


def _describe_stories(run: StoriesRun, releases_sent: int | None = None) -> str:
    lines = [f"{story.rank}. {story.headline}" + (f" [{story.priority_topic}]" if story.priority_topic else "")
             for story in run.stories] or ["No stories."]
    if run.releases:
        lines.append("\nData releases:")
        lines += [f"- {'[notable] ' if shown.notable else ''}{shown.release.title}" + (f": {shown.line}" if shown.line else "")
                  for shown in run.releases]
    lines.append(
        f"\n{plural(run.items_sent, 'news item')}"
        + (f" and {plural(releases_sent, 'data release')}" if releases_sent is not None else "") + " sent; "
        f"{run.input_tokens:,} input and {run.output_tokens:,} output tokens, about ${run.cost_usd:.2f}"
    )
    return "\n".join(lines)


def _stories(args) -> int:
    now = datetime.now(UTC)
    with tempfile.TemporaryDirectory() as scratch:
        if args.deployed:
            import boto3

            database = deployed_copy(boto3.client("s3", region_name=BEDROCK_REGION), _deployed_bucket(), Path(scratch) / "newsdesk.db")
        else:
            database = local_store(LOCAL_DIR / "newsdesk.db")
        sent = []

        def releases(since, until):
            sent.extend(data_releases(ons_session(), since, until))
            return sent

        with database as store:
            try:
                run = make_stories(store, claude_client(), now, since=args.since, releases=releases)
            except StoriesFailed as error:
                print(f"No stories: {error}", file=sys.stderr)
                return 1
            page = render_stories(run, store)
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    path = LOCAL_DIR / f"stories-{now.astimezone(UK):%Y-%m-%d-%H%M}.html"
    path.write_text(page)
    print(f"{_describe_stories(run, len(sent))}\nWrote {path}")
    return 0


def _describe(result: CollectResult) -> str:
    snapshot = result.snapshot
    lines = [
        f"Snapshot {result.snapshot_id} at {snapshot.taken_at:%Y-%m-%d %H:%M} UTC: "
        f"{len(snapshot.cards)} cards, {len(snapshot.articles)} articles, chart {snapshot.chart and snapshot.chart.chart_id}"
    ]
    lines += [f"  flagged: {flag}" for flag in result.flags]
    lines += [
        f"  arrival: {a.kind} at position {a.position} (card {a.card}): {a.title}" for a in result.arrivals
    ]
    if result.news:
        new_items = sum(poll.new_items for poll in result.news)
        lines.append(f"  news: {new_items} new items from {len(result.news)} news sources")
        lines += [f"  news source {poll.source}: {poll.outcome}" for poll in result.news if poll.outcome.startswith("failed")]
    if status := result.status:
        def estimate(flag: bool) -> str:
            return ", estimated" if flag else ""

        lines += [
            f"  homepage {status.homepage.label.lower()}: {status.homepage.working_days} working days since the last "
            f"arrival ({status.homepage.since:%d %b %H:%M}{estimate(status.homepage.estimated)})",
            f"  chart {status.chart.label.lower()}: {status.chart.working_days} working days since it changed "
            f"({status.chart.since:%d %b %H:%M}{estimate(status.chart.estimated)})",
            f"  new articles {status.new_articles.label.lower()}: {status.new_articles.count} in 7 days"
            f"{estimate(status.new_articles.estimated)}",
            f"  lead: {status.lead.title}, {status.lead.working_days} working days at position 1"
            f"{' (flagged)' if status.lead.flagged else ''}{estimate(status.lead.estimated)}",
        ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0
    if args.command == "stories":
        return _stories(args)
    if args.command == "digest":
        return _digest(args)
    if not args.local:
        # ADR 0001: only the Lambda function writes the database in S3.
        print("Only the deployed function writes to S3. Use --local to run locally.", file=sys.stderr)
        return 2
    if args.command == "collect":
        with local_store(LOCAL_DIR / "newsdesk.db") as store:
            result = collect(store, browser_session(), LocalArchive(LOCAL_DIR), datetime.now(UTC))
        print(_describe(result))
        return 0
    return 0


def _digest(args) -> int:
    """A dry run of the digest, news included: the email is written to files, not sent."""
    if not args.dry_run:
        print("Only the deployed function sends the digest. Use --dry-run.", file=sys.stderr)
        return 2
    session, now = browser_session(), datetime.now(UTC)
    with tempfile.TemporaryDirectory() as scratch:
        if args.deployed:
            import boto3

            database = deployed_copy(boto3.client("s3", region_name=BEDROCK_REGION), _deployed_bucket(), Path(scratch) / "newsdesk.db")
        else:
            database = local_store(LOCAL_DIR / "newsdesk.db")
        with database as store:
            if args.local:
                print(_describe(collect(store, session, LocalArchive(LOCAL_DIR), now)))
            bank_holidays = current_bank_holidays(store, session, now)
            stories = news_stories(store, claude_client(), session, now, since=args.since)
            digest = build_digest(store, now, bank_holidays, stories)
    if not is_digest_day(now, bank_holidays):
        print("\nToday isn't a working day, so a real digest run would send nothing.")
    if isinstance(stories, Exception):
        print(f"\nNews: failed ({type(stories).__name__}: {stories}). The digest says so.")
    else:
        print(f"\nNews: {_describe_stories(stories)}")
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    html_path, text_path = LOCAL_DIR / f"digest-{digest.day}.html", LOCAL_DIR / f"digest-{digest.day}.txt"
    html_path.write_text(render_html(digest))
    text_path.write_text(render_text(digest))
    print(f"\nSubject: {digest.subject}\nWrote {html_path}\nand {text_path}")
    return 0
