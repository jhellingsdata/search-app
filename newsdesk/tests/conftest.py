from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def homepage_html():
    """Read a saved homepage: the live capture of 23 Nov 2026, or one of its edited variants."""

    def read(variant: str = "") -> str:
        return (FIXTURES / f"homepage_2026-11-23{variant}.html").read_text()

    return read
