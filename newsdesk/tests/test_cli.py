import pytest

from newsdesk.cli import main


def test_help_exits_cleanly(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--help"])
    assert exit_info.value.code == 0
    assert "newsdesk" in capsys.readouterr().out


def test_stories_writes_a_review_page_from_the_local_database(tmp_path, monkeypatch, capsys):
    from datetime import UTC, datetime, timedelta

    from fakes import FakeClaude, FakeResponse, FakeWeb
    from newsdesk import cli
    from newsdesk.ons import CALENDAR_API
    from newsdesk.news import NewsItem
    from newsdesk.store import Store

    now = datetime.now(UTC)
    store = Store(tmp_path / "newsdesk.db")
    store.record_news_poll("ft-uk-economy", now - timedelta(hours=2), "ok",
                           [NewsItem("https://www.ft.com/content/abc", "Gilt yields climb", "Ten-year yields rose.", now - timedelta(hours=3))])
    store.close()

    def reply(request):
        return {"stories": [{"headline": "Gilt yields rise", "gist": "Gilt yields rise", "summary": "Ten-year yields rose.",
                             "news_items": ["n1"], "economic_angle": True, "opinion": False,
                             "priority_topic": "Debt, interest rates and government bond markets"}]}

    monkeypatch.setattr(cli, "LOCAL_DIR", tmp_path)
    monkeypatch.setattr(cli, "claude_client", lambda: FakeClaude(reply))
    monkeypatch.setattr(cli, "ons_session", lambda: FakeWeb({CALENDAR_API: FakeResponse({"releases": []})}))
    assert main(["stories", "--local"]) == 0
    out = capsys.readouterr().out
    assert "1. Gilt yields rise [Debt, interest rates and government bond markets]" in out
    assert "1 news item and 0 data releases sent" in out
    (page,) = tmp_path.glob("stories-*.html")
    assert "Gilt yields rise" in page.read_text()


def test_stories_needs_a_database_to_read(capsys):
    with pytest.raises(SystemExit):
        main(["stories"])


def test_a_dry_run_digest_carries_the_news(tmp_path, monkeypatch, capsys, homepage_html):
    from conftest import eco_web
    from fakes import FakeClaude
    from newsdesk import cli

    monkeypatch.setattr(cli, "LOCAL_DIR", tmp_path)
    monkeypatch.setattr(cli, "browser_session", lambda: eco_web(homepage_html()))
    monkeypatch.setattr(cli, "claude_client", lambda: FakeClaude())
    assert main(["digest", "--local", "--dry-run"]) == 0
    (page,) = tmp_path.glob("digest-*.html")
    assert "News in brief" in page.read_text()
    assert "News:" in capsys.readouterr().out


def test_a_digest_is_only_sent_by_the_deployed_function(capsys):
    assert main(["digest", "--deployed"]) == 2
    assert "--dry-run" in capsys.readouterr().err
