"""Embeddings go through OpenRouter when its key is set, and straight to OpenAI otherwise.
Both serve the same `text-embedding-3-small`, so the Pinecone index stays valid either way."""

import pytest

from app.embedding_processor import ArticleEmbeddingProcessor


@pytest.fixture
def make(tmp_path, monkeypatch):
    for name in ("OPENROUTER_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    empty_env = tmp_path / "empty.env"
    empty_env.write_text("")

    def build(**env):
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        return ArticleEmbeddingProcessor(env_path=empty_env, tracking_file=str(tmp_path / "tracking.csv"))

    return build


def test_openrouter_is_used_when_its_key_is_set(make):
    processor = make(OPENROUTER_API_KEY="or-test", OPENAI_API_KEY="oa-test")
    assert processor.provider == "openrouter"
    assert str(processor.client.base_url).rstrip("/") == "https://openrouter.ai/api/v1"
    assert processor.request_model == "openai/text-embedding-3-small"
    # The tracking file keeps recording the model itself, whichever provider served it.
    assert processor.embedding_model == "text-embedding-3-small"


def test_openai_is_used_without_an_openrouter_key(make):
    processor = make(OPENAI_API_KEY="oa-test")
    assert processor.provider == "openai"
    assert "openai.com" in str(processor.client.base_url)
    assert processor.request_model == "text-embedding-3-small"


def test_no_key_at_all_fails_early(make):
    with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY or OPENAI_API_KEY"):
        make()


def test_starts_where_the_tracking_files_folder_is_missing(tmp_path, monkeypatch):
    # The search API's image has no data/ folder (the Dockerfile copies only app/), and the
    # API builds a processor at startup, so a missing folder must not stop it starting.
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-test")
    empty_env = tmp_path / "empty.env"
    empty_env.write_text("")
    tracking = tmp_path / "data" / "embedded_articles.csv"
    ArticleEmbeddingProcessor(env_path=empty_env, tracking_file=str(tracking))
    assert tracking.exists()
