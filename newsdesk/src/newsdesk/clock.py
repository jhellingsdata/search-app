"""UK time. The Newsdesk stores times in UTC and thinks about days in Europe/London."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

UK = ZoneInfo("Europe/London")


def uk_date(moment: datetime) -> date:
    return moment.astimezone(UK).date()
