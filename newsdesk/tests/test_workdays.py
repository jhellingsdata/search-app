import json
from datetime import UTC, date, datetime

import pytest
import requests

from conftest import FIXTURES
from fakes import FakeResponse, FakeSession
from newsdesk.store import Store
from newsdesk.clock import UK
from newsdesk.workdays import (
    current_bank_holidays,
    parse_bank_holidays,
    whole_working_days_between,
    working_days_between,
)

GOV_UK = json.loads((FIXTURES / "bank_holidays_2026-11-23.json").read_text())
HOLIDAYS = parse_bank_holidays(GOV_UK)


def test_england_and_wales_holidays_are_read():
    assert date(2026, 12, 28) in HOLIDAYS  # Boxing Day's substitute day
    assert date(2026, 11, 30) not in HOLIDAYS  # St Andrew's Day is Scotland only


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (date(2026, 11, 16), date(2026, 11, 16), 0),  # same day
        (date(2026, 11, 16), date(2026, 11, 20), 4),  # Monday to Friday
        (date(2026, 11, 20), date(2026, 11, 23), 1),  # Friday to Monday
        (date(2026, 11, 20), date(2026, 11, 22), 0),  # Friday to Sunday
        (date(2026, 11, 13), date(2026, 11, 23), 6),  # Friday to Monday a week later
        (date(2026, 12, 24), date(2026, 12, 29), 1),  # Christmas Eve to the Tuesday after: 25th and 28th are holidays
        (date(2027, 3, 25), date(2027, 3, 30), 1),  # over the Easter weekend: Good Friday and Easter Monday
    ],
)
def test_working_days_between(start, end, expected):
    assert working_days_between(start, end, HOLIDAYS) == expected


NOW = datetime(2026, 11, 23, 8, 0, tzinfo=UTC)


class FailingSession:
    def get(self, *args, **kwargs):
        raise requests.ConnectionError("gov.uk is unreachable")


def test_bank_holidays_are_fetched_and_cached():
    store = Store()
    assert current_bank_holidays(store, FakeSession(FakeResponse(GOV_UK)), NOW) == HOLIDAYS
    assert current_bank_holidays(store, FailingSession(), NOW) == HOLIDAYS  # same day: no second fetch


def test_the_cached_copy_is_used_when_the_fetch_fails():
    store = Store()
    current_bank_holidays(store, FakeSession(FakeResponse(GOV_UK)), datetime(2026, 11, 20, 8, 0, tzinfo=UTC))
    assert current_bank_holidays(store, FailingSession(), NOW) == HOLIDAYS


def test_with_no_cached_copy_a_failed_fetch_is_an_error():
    with pytest.raises(requests.ConnectionError):
        current_bank_holidays(Store(), FailingSession(), NOW)


# Whole working days between two moments: 24-hour stretches, counting only time on working days.


def uk(day, hour, minute=0):
    return datetime(*day, hour, minute, tzinfo=UK)


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (uk((2026, 11, 23), 13, 0), uk((2026, 11, 24), 12, 59), 0),  # Monday 13:00 to just before Tuesday 13:00
        (uk((2026, 11, 23), 13, 0), uk((2026, 11, 24), 13, 0), 1),
        (uk((2026, 11, 23), 13, 0), uk((2026, 11, 25), 7, 30), 1),  # Wednesday's digest
        (uk((2026, 11, 23), 13, 0), uk((2026, 11, 25), 13, 0), 2),
        (uk((2026, 11, 27), 13, 0), uk((2026, 11, 30), 13, 0), 1),  # Friday to Monday: the weekend doesn't count
        (uk((2026, 12, 24), 9, 0), uk((2026, 12, 29), 9, 0), 1),  # over Christmas and Boxing Day
    ],
)
def test_whole_working_days_between(start, end, expected):
    assert whole_working_days_between(start, end, HOLIDAYS) == expected
