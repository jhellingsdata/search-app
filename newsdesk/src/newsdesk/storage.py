"""Where state and raw pages live: S3 when deployed, `newsdesk/local/` in local mode.

The SQLite file is synced with S3 as ADR 0001 describes. Each run downloads it, updates it and
writes it back only if it hasn't changed since the download, so a second writer fails loudly
rather than silently overwriting a run's work.
"""

import gzip
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from botocore.exceptions import ClientError

from newsdesk.store import Store

DATABASE_KEY = "newsdesk.db"
# S3's answers when a conditional write loses: 412 if the object changed, 409 if a write raced it.
_CONFLICT_CODES = {"PreconditionFailed", "ConditionalRequestConflict"}

log = logging.getLogger(__name__)


class DatabaseConflict(RuntimeError):
    """The database in S3 changed after this run downloaded it, so this run's changes weren't saved."""


class S3Database:
    def __init__(self, client, bucket: str, path: Path, key: str = DATABASE_KEY):
        self.client, self.bucket, self.path, self.key = client, bucket, path, key
        self.etag: str | None = None  # of the copy downloaded; None if S3 had no database yet

    def download(self) -> None:
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=self.key)
        except self.client.exceptions.NoSuchKey:
            # First run. Discard any copy a previous invocation left in this container's /tmp.
            log.warning("No database at s3://%s/%s; starting a new one", self.bucket, self.key)
            self.path.unlink(missing_ok=True)
            self.etag = None
            return
        with response["Body"] as body:
            self.path.write_bytes(body.read())
        self.etag = response["ETag"]

    def upload(self) -> None:
        condition = {"IfMatch": self.etag} if self.etag else {"IfNoneMatch": "*"}
        try:
            response = self.client.put_object(
                Bucket=self.bucket, Key=self.key, Body=self.path.read_bytes(), **condition
            )
        except ClientError as error:
            if error.response["Error"]["Code"] in _CONFLICT_CODES:
                raise DatabaseConflict(
                    f"s3://{self.bucket}/{self.key} changed after this run downloaded it "
                    f"(expected {condition}); this run's changes were not saved"
                ) from error
            raise
        self.etag = response["ETag"]


@contextmanager
def s3_store(client, bucket: str, path: Path) -> Iterator[Store]:
    """A Store backed by the database in S3. It's written back only if the run succeeds."""
    database = S3Database(client, bucket, path)
    database.download()
    store = Store(path)
    try:
        yield store
    finally:
        store.close()
    database.upload()


@contextmanager
def deployed_copy(client, bucket: str, path: Path) -> Iterator[Store]:
    """A Store on a copy of the deployed database, for dry runs. It's never written back: only the
    Lambda function writes the database in S3 (ADR 0001)."""
    S3Database(client, bucket, path).download()
    store = Store(path)
    try:
        yield store
    finally:
        store.close()


@contextmanager
def local_store(path: Path) -> Iterator[Store]:
    path.parent.mkdir(parents=True, exist_ok=True)
    store = Store(path)
    try:
        yield store
    finally:
        store.close()


def raw_homepage_key(taken_at: datetime) -> str:
    """Where a fetched homepage is archived, by its UTC time."""
    return taken_at.astimezone(UTC).strftime("raw/homepage/%Y/%m/%d/%H%M.html.gz")


def raw_feed_key(source: str, polled_at: datetime) -> str:
    """Where a fetched feed is archived, by news source and UTC time."""
    return polled_at.astimezone(UTC).strftime(f"raw/feeds/{source}/%Y/%m/%d/%H%M.xml.gz")


class S3Archive:
    def __init__(self, client, bucket: str):
        self.client, self.bucket = client, bucket

    def save_homepage(self, html: str, taken_at: datetime) -> str:
        key = raw_homepage_key(taken_at)
        self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=gzip.compress(html.encode()),
            ContentType="text/html; charset=utf-8",
            ContentEncoding="gzip",
        )
        return key

    def save_feed(self, source: str, body: bytes, polled_at: datetime) -> str:
        key = raw_feed_key(source, polled_at)
        self.client.put_object(
            Bucket=self.bucket, Key=key, Body=gzip.compress(body), ContentType="application/xml", ContentEncoding="gzip"
        )
        return key


class LocalArchive:
    def __init__(self, root: Path):
        self.root = root

    def save_homepage(self, html: str, taken_at: datetime) -> str:
        key = raw_homepage_key(taken_at)
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(gzip.compress(html.encode()))
        return key

    def save_feed(self, source: str, body: bytes, polled_at: datetime) -> str:
        key = raw_feed_key(source, polled_at)
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(gzip.compress(body))
        return key
