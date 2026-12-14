"""Command-line entry point: `uv run newsdesk <command>`."""

import argparse
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path

from newsdesk.collect import CollectResult, collect
from newsdesk.digest import build_digest, is_digest_day, render_html, render_text
from newsdesk.http import browser_session
from newsdesk.storage import LocalArchive, local_store
from newsdesk.workdays import current_bank_holidays

# newsdesk/local/ (gitignored): the local database and raw archive.
LOCAL_DIR = Path(__file__).resolve().parents[2] / "local"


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
    digest_parser = commands.add_parser("digest", help="run a collect, then build the digest")
    digest_parser.add_argument("--local", action="store_true", help=f"use the database in {LOCAL_DIR}")
    digest_parser.add_argument(
        "--dry-run",
        action="store_true",
        help=f"write the email to {LOCAL_DIR}/digest-<date>.html (and .txt) instead of sending it",
    )
    return parser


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
    if not args.local:
        # ADR 0001: only the Lambda function writes the database in S3.
        print("Only the deployed function writes to S3. Use --local to run locally.", file=sys.stderr)
        return 2
    if args.command == "collect":
        with local_store(LOCAL_DIR / "newsdesk.db") as store:
            result = collect(store, browser_session(), LocalArchive(LOCAL_DIR), datetime.now(UTC))
        print(_describe(result))
        return 0
    if args.command == "digest":
        if not args.dry_run:
            print("Sending isn't built yet: it comes with the SES setup. Use --dry-run.", file=sys.stderr)
            return 2
        session, now = browser_session(), datetime.now(UTC)
        with local_store(LOCAL_DIR / "newsdesk.db") as store:
            print(_describe(collect(store, session, LocalArchive(LOCAL_DIR), now)))
            bank_holidays = current_bank_holidays(store, session, now)
            digest = build_digest(store, now, bank_holidays)
        if not is_digest_day(now, bank_holidays):
            print("\nToday isn't a working day, so a real digest run would send nothing.")
        html_path, text_path = LOCAL_DIR / f"digest-{digest.day}.html", LOCAL_DIR / f"digest-{digest.day}.txt"
        html_path.write_text(render_html(digest))
        text_path.write_text(render_text(digest))
        print(f"\nSubject: {digest.subject}\nWrote {html_path}\nand {text_path}")
        return 0
    return 0
