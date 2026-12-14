"""Working days: Monday to Friday, excluding bank holidays in England and Wales."""

import logging
from datetime import date, datetime, timedelta

from newsdesk.clock import UK, uk_date
from newsdesk.http import TIMEOUT

BANK_HOLIDAYS_URL = "https://www.gov.uk/bank-holidays.json"

log = logging.getLogger(__name__)


def parse_bank_holidays(data: dict) -> set[date]:
    return {date.fromisoformat(event["date"]) for event in data["england-and-wales"]["events"]}


def is_working_day(day: date, bank_holidays: set[date]) -> bool:
    return day.weekday() < 5 and day not in bank_holidays


def working_days_between(start: date, end: date, bank_holidays: set[date]) -> int:
    """Working days after `start`, up to and including `end`. Friday to Monday is one."""
    return sum(
        is_working_day(start + timedelta(days=n), bank_holidays) for n in range(1, (end - start).days + 1)
    )


def whole_working_days_between(start: datetime, end: datetime, bank_holidays: set[date]) -> int:
    """Complete 24-hour stretches of working-day time between two moments, in UK wall-clock time.
    Monday 13:00 to Wednesday 07:30 is 1; to Wednesday 13:00 is 2."""
    start, end = start.astimezone(UK).replace(tzinfo=None), end.astimezone(UK).replace(tzinfo=None)
    working = timedelta()
    day = start.date()
    while day <= end.date():
        if is_working_day(day, bank_holidays):
            day_start = datetime.combine(day, datetime.min.time())
            overlap = min(end, day_start + timedelta(days=1)) - max(start, day_start)
            working += max(overlap, timedelta())
        day += timedelta(days=1)
    return working // timedelta(days=1)


def current_bank_holidays(store, session, now: datetime) -> set[date]:
    """The cached bank holidays, refreshed once a UK day. If the fetch fails, the last cached copy."""
    refreshed_at = store.bank_holidays_refreshed_at()
    if refreshed_at is not None and uk_date(refreshed_at) == uk_date(now):
        return store.bank_holidays()
    try:
        response = session.get(BANK_HOLIDAYS_URL, headers={"Accept": "application/json"}, timeout=TIMEOUT)
        response.raise_for_status()
        holidays = parse_bank_holidays(response.json())
    except Exception:
        if refreshed_at is None:
            raise
        log.warning("Couldn't fetch bank holidays; using the copy cached at %s", refreshed_at, exc_info=True)
        return store.bank_holidays()
    store.replace_bank_holidays(holidays, refreshed_at=now)
    return holidays
