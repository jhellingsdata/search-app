import pytest

from newsdesk.cli import main


def test_help_exits_cleanly(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--help"])
    assert exit_info.value.code == 0
    assert "newsdesk" in capsys.readouterr().out


def test_stories_writes_a_review_page_from_the_local_database(tmp_path, monkeypatch, capsys):
    from datetime import UTC, datetime, timedelta

    from fakes import FakeClaude
    from newsdesk import cli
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
                             "priority_topic": "Debt and government bond markets"}]}

    monkeypatch.setattr(cli, "LOCAL_DIR", tmp_path)
    monkeypatch.setattr(cli, "claude_client", lambda: FakeClaude(reply))
    assert main(["stories", "--local"]) == 0
    out = capsys.readouterr().out
    assert "1. Gilt yields rise [Debt and government bond markets]" in out
    (page,) = tmp_path.glob("stories-*.html")
    assert "Gilt yields rise" in page.read_text()


def test_stories_needs_a_database_to_read(capsys):
    with pytest.raises(SystemExit):
        main(["stories"])
