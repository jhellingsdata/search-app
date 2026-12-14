"""The Lambda function's entry point. EventBridge Scheduler invokes it with {"run": "collect"} or
{"run": "digest"}: a collect snapshots the homepage; a digest run collects, then sends the digest.

Only this function writes the database in S3 (ADR 0001), and reserved concurrency keeps it to one
run at a time.
"""

import json
import logging
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import boto3

from newsdesk.collect import CollectResult, collect
from newsdesk.digest import build_digest, is_digest_day
from newsdesk.http import browser_session
from newsdesk.mail import MailConfig, send_digest
from newsdesk.storage import S3Archive, s3_store
from newsdesk.workdays import current_bank_holidays

METRICS_NAMESPACE = "Newsdesk"

log = logging.getLogger("newsdesk")
log.setLevel(logging.INFO)


@dataclass(frozen=True)
class Config:
    bucket: str
    mail: MailConfig
    database_path: Path = Path("/tmp/newsdesk.db")

    @classmethod
    def from_environment(cls) -> "Config":
        return cls(
            bucket=os.environ["NEWSDESK_BUCKET"],
            mail=MailConfig(
                sender=os.environ["NEWSDESK_SENDER"],
                recipients_parameter=os.environ["NEWSDESK_RECIPIENTS_PARAMETER"],
                reply_to_parameter=os.environ["NEWSDESK_REPLY_TO_PARAMETER"],
            ),
        )


def metrics_line(result: CollectResult, now: datetime) -> str:
    """CloudWatch metrics in embedded metric format: Lambda's logs turn this line into metrics.
    The alarms watch for collects stopping, flagged snapshots and empty news sources."""
    return json.dumps({
        "_aws": {
            "Timestamp": int(now.timestamp() * 1000),
            "CloudWatchMetrics": [{
                "Namespace": METRICS_NAMESPACE,
                "Dimensions": [[]],
                "Metrics": [
                    {"Name": "CollectSucceeded", "Unit": "Count"},
                    {"Name": "FlaggedSnapshots", "Unit": "Count"},
                    {"Name": "EmptyNewsSources", "Unit": "Count"},
                ],
            }],
        },
        "CollectSucceeded": 1,
        "FlaggedSnapshots": 1 if result.flags else 0,
        "EmptyNewsSources": len(result.empty_news_sources),
    })


def run(kind: str, s3, ses, ssm, session, now: datetime, config: Config) -> dict:
    if kind not in ("collect", "digest"):
        raise ValueError(f"Unknown run {kind!r}: expected 'collect' or 'digest'")
    sent = None
    with s3_store(s3, config.bucket, config.database_path) as store:
        result = collect(store, session, S3Archive(s3, config.bucket), now)
        if kind == "digest":
            bank_holidays = current_bank_holidays(store, session, now)
            if is_digest_day(now, bank_holidays):
                digest = build_digest(store, now, bank_holidays)
                send_digest(ses, ssm, config.mail, digest)
                store.record_digest(now, digest.subject)
                sent = digest.subject
            else:
                log.info("Not a working day: no digest")
    # Only once the database is safely back in S3 does the collect count as a success.
    print(metrics_line(result, now))
    summary = {
        "run": kind,
        "snapshot": result.snapshot_id,
        "flags": result.flags,
        "arrivals": [{"post_id": a.post_id, "kind": a.kind, "position": a.position} for a in result.arrivals],
        "digest": sent,
        "news": {
            "new_items": sum(poll.new_items for poll in result.news),
            "failed": {poll.source: poll.outcome for poll in result.news if poll.outcome.startswith("failed")},
        },
    }
    log.info(json.dumps(summary))
    return summary


def handler(event, context):
    return run(
        event.get("run", ""),
        s3=boto3.client("s3"),
        ses=boto3.client("sesv2"),
        ssm=boto3.client("ssm"),
        session=browser_session(),
        now=datetime.now(UTC),
        config=Config.from_environment(),
    )
