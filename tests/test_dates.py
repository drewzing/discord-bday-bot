from datetime import date, datetime, timezone

from bot import dates


def test_is_valid_month_day_accepts_normal_date():
    assert dates.is_valid_month_day(8, 25) is True


def test_is_valid_month_day_accepts_feb29():
    assert dates.is_valid_month_day(2, 29) is True


def test_is_valid_month_day_rejects_feb30():
    assert dates.is_valid_month_day(2, 30) is False


def test_is_valid_month_day_rejects_month_13():
    assert dates.is_valid_month_day(13, 1) is False


def test_is_valid_month_day_rejects_day_zero():
    assert dates.is_valid_month_day(1, 0) is False


def test_effective_announcement_date_normal():
    assert dates.effective_announcement_date(8, 25, 2026) == date(2026, 8, 25)


def test_effective_announcement_date_feb29_in_leap_year():
    assert dates.effective_announcement_date(2, 29, 2028) == date(2028, 2, 29)


def test_effective_announcement_date_feb29_in_non_leap_year():
    assert dates.effective_announcement_date(2, 29, 2026) == date(2026, 2, 28)


def test_birthdays_matching_date_returns_matches_only():
    birthdays = [(111, 8, 25), (222, 12, 3), (333, 8, 25)]

    matches = dates.birthdays_matching_date(birthdays, date(2026, 8, 25))

    assert sorted(matches) == [(111, 8, 25), (333, 8, 25)]


def test_birthdays_matching_date_applies_feb29_rule():
    birthdays = [(111, 2, 29)]

    assert dates.birthdays_matching_date(birthdays, date(2026, 2, 28)) == [(111, 2, 29)]
    assert dates.birthdays_matching_date(birthdays, date(2028, 2, 29)) == [(111, 2, 29)]
    assert dates.birthdays_matching_date(birthdays, date(2028, 2, 28)) == []


def test_missed_days_none_when_last_checked_is_none():
    assert dates.missed_days(None, date(2026, 8, 25)) == []


def test_missed_days_none_when_last_checked_is_yesterday():
    assert dates.missed_days(date(2026, 8, 24), date(2026, 8, 25)) == []


def test_missed_days_none_when_last_checked_is_today():
    assert dates.missed_days(date(2026, 8, 25), date(2026, 8, 25)) == []


def test_missed_days_returns_gap_range():
    result = dates.missed_days(date(2026, 8, 20), date(2026, 8, 25))

    assert result == [
        date(2026, 8, 21),
        date(2026, 8, 22),
        date(2026, 8, 23),
        date(2026, 8, 24),
    ]


def test_next_occurrence_later_this_year():
    assert dates.next_occurrence(12, 3, date(2026, 8, 25)) == date(2026, 12, 3)


def test_next_occurrence_today():
    assert dates.next_occurrence(8, 25, date(2026, 8, 25)) == date(2026, 8, 25)


def test_next_occurrence_wraps_to_next_year():
    assert dates.next_occurrence(1, 15, date(2026, 8, 25)) == date(2027, 1, 15)


def test_next_occurrence_feb29_wraps_to_leap_year():
    assert dates.next_occurrence(2, 29, date(2026, 3, 1)) == date(2028, 2, 29)


def test_sort_by_upcoming_orders_by_next_occurrence():
    birthdays = [(111, 12, 3), (222, 1, 15), (333, 8, 25)]

    result = dates.sort_by_upcoming(birthdays, date(2026, 8, 25))

    assert result == [(333, 8, 25), (111, 12, 3), (222, 1, 15)]


def test_today_in_uses_the_given_timezone():
    instant = datetime(2026, 8, 26, 1, 0, tzinfo=timezone.utc)

    assert dates.today_in("UTC", instant) == date(2026, 8, 26)
    assert dates.today_in("America/New_York", instant) == date(2026, 8, 25)
