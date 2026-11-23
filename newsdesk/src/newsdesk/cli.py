"""Command-line entry point: `uv run newsdesk <command>`."""

import argparse
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path

from newsdesk.collect import CollectResult, collect
from newsdesk.http import browser_session
from newsdesk.storage import LocalArchive, local_store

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
    if status := result.status:
        def estimate(flag: bool) -> str:
            return ", estimated" if flag else ""

        lines += [
            f"  homepage {status.homepage.light}: {status.homepage.working_days} working days since the last "
            f"arrival ({status.homepage.since:%d %b %H:%M}{estimate(status.homepage.estimated)})",
            f"  chart {status.chart.light}: {status.chart.working_days} working days since it changed "
            f"({status.chart.since:%d %b %H:%M}{estimate(status.chart.estimated)})",
            f"  new articles {status.new_articles.light}: {status.new_articles.count} in 7 days"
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
    if args.command == "collect":
        if not args.local:
            # ADR 0001: only the Lambda function writes the database in S3.
            print("Only the deployed function writes to S3. Use --local to run locally.", file=sys.stderr)
            return 2
        with local_store(LOCAL_DIR / "newsdesk.db") as store:
            result = collect(store, browser_session(), LocalArchive(LOCAL_DIR), datetime.now(UTC))
        print(_describe(result))
        return 0
    return 0
