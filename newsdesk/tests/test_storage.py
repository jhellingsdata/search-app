import gzip
from datetime import UTC, datetime

import pytest

from fakes import FakeS3
from newsdesk.storage import DatabaseConflict, LocalArchive, S3Archive, deployed_copy, s3_store

BUCKET = "newsdesk-test"
NOW = datetime(2026, 11, 23, 16, 31, tzinfo=UTC)


def add_chart(s3, path, chart_id):
    with s3_store(s3, BUCKET, path) as store:
        store.add_chart(chart_id, NOW)


def charts_in_s3(s3, tmp_path):
    with s3_store(s3, BUCKET, tmp_path / "check.db") as store:
        return set(store.chart_published())


def test_each_run_builds_on_the_database_the_last_run_saved(tmp_path):
    s3 = FakeS3()
    add_chart(s3, tmp_path / "run1.db", 1)
    add_chart(s3, tmp_path / "run2.db", 2)
    assert charts_in_s3(s3, tmp_path) == {1, 2}


def test_a_run_that_fails_saves_nothing(tmp_path):
    s3 = FakeS3()
    add_chart(s3, tmp_path / "run1.db", 1)
    with pytest.raises(RuntimeError, match="collect failed"):
        with s3_store(s3, BUCKET, tmp_path / "run2.db") as store:
            store.add_chart(2, NOW)
            raise RuntimeError("collect failed")
    assert charts_in_s3(s3, tmp_path) == {1}


def test_a_rejected_conditional_write_raises(tmp_path):
    s3 = FakeS3()
    add_chart(s3, tmp_path / "run1.db", 1)
    # Two runs download the same copy. The first to finish saves; the second is rejected.
    with pytest.raises(DatabaseConflict):
        with s3_store(s3, BUCKET, tmp_path / "slow.db") as slow:
            add_chart(s3, tmp_path / "fast.db", 2)
            slow.add_chart(3, NOW)
    assert charts_in_s3(s3, tmp_path) == {1, 2}


def test_the_first_write_is_rejected_if_another_run_created_the_database_first(tmp_path):
    s3 = FakeS3()
    with pytest.raises(DatabaseConflict):
        with s3_store(s3, BUCKET, tmp_path / "slow.db") as slow:
            add_chart(s3, tmp_path / "fast.db", 2)
            slow.add_chart(3, NOW)
    assert charts_in_s3(s3, tmp_path) == {2}


def test_homepages_are_archived_gzipped_by_utc_time(tmp_path):
    s3 = FakeS3()
    key = S3Archive(s3, BUCKET).save_homepage("<html>£</html>", NOW)
    assert key == "raw/homepage/2026/11/23/1631.html.gz"
    body, _, extra = s3.objects[BUCKET, key]
    assert gzip.decompress(body).decode() == "<html>£</html>"
    assert extra["ContentEncoding"] == "gzip"


def test_local_archive_uses_the_same_layout(tmp_path):
    key = LocalArchive(tmp_path).save_homepage("<html></html>", NOW)
    assert gzip.decompress((tmp_path / key).read_bytes()) == b"<html></html>"


def test_a_copy_of_the_deployed_database_is_never_written_back(tmp_path):
    # Dry runs read the deployed database; only the Lambda function writes it (ADR 0001).
    s3 = FakeS3()
    add_chart(s3, tmp_path / "lambda.db", 1)
    before = dict(s3.objects)
    with deployed_copy(s3, BUCKET, tmp_path / "copy.db") as store:
        assert set(store.chart_published()) == {1}
        store.add_chart(2, NOW)
    assert s3.objects == before
    assert charts_in_s3(s3, tmp_path) == {1}
