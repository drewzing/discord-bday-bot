import calendar
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo


def today_in(timezone: str, now: datetime | None = None) -> date:
    zone = ZoneInfo(timezone)
    return (now.astimezone(zone) if now else datetime.now(zone)).date()


def is_valid_month_day(month: int, day: int) -> bool:
    if not (1 <= month <= 12):
        return False
    if month == 2 and day == 29:
        return True
    max_day = calendar.monthrange(2027, month)[1]  # 2027: non-leap reference year
    return 1 <= day <= max_day


def effective_announcement_date(month: int, day: int, year: int) -> date:
    if month == 2 and day == 29 and not calendar.isleap(year):
        return date(year, 2, 28)
    return date(year, month, day)


def birthdays_matching_date(
    birthdays: list[tuple[int, int, int]], target: date
) -> list[tuple[int, int, int]]:
    return [
        entry
        for entry in birthdays
        if effective_announcement_date(entry[1], entry[2], target.year) == target
    ]


def missed_days(last_checked: date | None, today: date) -> list[date]:
    if last_checked is None:
        return []
    result = []
    current = last_checked + timedelta(days=1)
    while current < today:
        result.append(current)
        current += timedelta(days=1)
    return result


def next_occurrence(month: int, day: int, today: date) -> date:
    for year in (today.year, today.year + 1, today.year + 2, today.year + 3, today.year + 4, today.year + 5, today.year + 6, today.year + 7):
        if month == 2 and day == 29 and not calendar.isleap(year):
            continue
        candidate = date(year, month, day)
        if candidate >= today:
            return candidate
    raise ValueError("could not find next occurrence within lookahead window")


def sort_by_upcoming(
    birthdays: list[tuple[int, int, int]], today: date
) -> list[tuple[int, int, int]]:
    return sorted(birthdays, key=lambda entry: next_occurrence(entry[1], entry[2], today))
