import json
from datetime import UTC, datetime, timedelta

import pytest

from conftest import eco_web
from fakes import FakeS3, FakeSES, FakeSSM
from newsdesk.handler import Config, run
from newsdesk.mail import MailConfig

BUCKET = "newsdesk-test"
TUESDAY = datetime(2026, 11, 24, 7, 30, tzinfo=UTC)
PARAMETERS = {"/newsdesk/digest-recipients": "editor@example.com, deputy@example.com",
              "/newsdesk/reply-to": "owner@example.com"}


@pytest.fixture
def aws(tmp_path):
    s3, ses, ssm = FakeS3(), FakeSES(), FakeSSM(PARAMETERS)
    config = Config(BUCKET, MailConfig("ECO Newsdesk <digest@newsdesk.example.com>", *PARAMETERS), tmp_path / "newsdesk.db")

    def invoke(kind, html, now=TUESDAY):
        return run(kind, s3, ses, ssm, eco_web(html), now, config)

    invoke.s3, invoke.ses = s3, ses
    return invoke


def metrics(capsys):
    return [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith('{"_aws"')]


def test_a_collect_run_saves_the_database_and_raw_page_to_s3(aws, homepage_html, capsys):
    summary = aws("collect", homepage_html())
    assert (BUCKET, "newsdesk.db") in aws.s3.objects
    assert (BUCKET, "raw/homepage/2026/11/24/0730.html.gz") in aws.s3.objects
    assert summary["flags"] == [] and summary["digest"] is None
    [line] = metrics(capsys)
    assert (line["CollectSucceeded"], line["FlaggedSnapshots"], line["EmptyNewsSources"]) == (1, 0, 0)
    assert line["_aws"]["CloudWatchMetrics"][0]["Namespace"] == "Newsdesk"


def test_each_run_builds_on_the_database_in_s3(aws, homepage_html):
    aws("collect", homepage_html())
    summary = aws("collect", homepage_html("_repost"), now=TUESDAY + timedelta(hours=2))
    assert summary["arrivals"] == [{"post_id": 34921, "kind": "repost", "position": 4}]


def test_a_digest_run_sends_the_digest_to_the_recipients_in_ssm(aws, homepage_html):
    summary = aws("digest", homepage_html())
    [email] = aws.ses.sent
    assert email["Destination"] == {"ToAddresses": ["editor@example.com", "deputy@example.com"]}
    assert email["ReplyToAddresses"] == ["owner@example.com"]
    assert email["Content"]["Simple"]["Subject"]["Data"] == summary["digest"]
    assert summary["digest"].startswith("ECO digest Tue 24 Nov: homepage")
    body = email["Content"]["Simple"]["Body"]
    assert "Homepage map" in body["Html"]["Data"] and "HOMEPAGE MAP" in body["Text"]["Data"]


def test_no_digest_is_sent_on_a_bank_holiday(aws, homepage_html, capsys):
    summary = aws("digest", homepage_html(), now=datetime(2026, 12, 28, 7, 30, tzinfo=UTC))
    assert aws.ses.sent == [] and summary["digest"] is None
    assert metrics(capsys)[0]["CollectSucceeded"] == 1  # the collect still ran


def test_a_flagged_snapshot_is_counted_in_the_metrics(aws, homepage_html, capsys):
    aws("collect", homepage_html("_broken"))
    assert metrics(capsys)[0]["FlaggedSnapshots"] == 1


def test_an_unknown_run_is_an_error(aws, homepage_html):
    with pytest.raises(ValueError, match="Unknown run"):
        aws("cleanup", homepage_html())


def test_an_empty_news_source_is_counted_in_the_metrics(aws, homepage_html, capsys, monkeypatch):
    import conftest
    real = conftest.eco_web

    def web_with_a_dead_feed(html):
        web = real(html)
        web.routes["https://www.bankofengland.co.uk/rss/news"] = ConnectionError("refused")
        return web

    monkeypatch.setattr("test_handler.eco_web", web_with_a_dead_feed)
    aws("collect", homepage_html())
    assert metrics(capsys)[0]["EmptyNewsSources"] == 1
