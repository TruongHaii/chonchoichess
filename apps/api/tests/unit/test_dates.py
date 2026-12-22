"""Local days against UTC seconds that were worked out by hand."""
import calendar
from datetime import date
from zoneinfo import ZoneInfo

import pytest

from app.errors import AppError
from app.services import games, history
from app.services.history import Known, certain, interval

SAIGON, MELBOURNE, UTC = ZoneInfo("Asia/Ho_Chi_Minh"), ZoneInfo("Australia/Melbourne"), ZoneInfo("UTC")


def utc(*parts) -> int:
    return calendar.timegm((*parts, 0, 0, 0)[:6])


@pytest.mark.parametrize("first, last, place, begin, end", [
    ("2026-01-01", "2026-01-01", SAIGON, utc(2025, 12, 31, 17), utc(2026, 1, 1, 17)),        # a year begins in December
    ("2028-02-29", "2028-02-29", SAIGON, utc(2028, 2, 28, 17), utc(2028, 2, 29, 17)),        # leap day
    ("2026-04-05", "2026-04-05", MELBOURNE, utc(2026, 4, 4, 13), utc(2026, 4, 5, 14)),       # 25 hours
    ("2026-10-04", "2026-10-04", MELBOURNE, utc(2026, 10, 3, 14), utc(2026, 10, 4, 13)),     # 23 hours
    ("2026-10-01", "2026-10-31", MELBOURNE, utc(2026, 9, 30, 14), utc(2026, 10, 31, 13)),
    ("2026-12-05", "2026-12-11", UTC, utc(2026, 12, 5), utc(2026, 12, 12)),
    ("2018-11-04", "2018-11-04", ZoneInfo("America/Sao_Paulo"), utc(2018, 11, 4, 3), utc(2018, 11, 5, 2)),  # this day had no midnight
    ("2011-12-30", "2011-12-30", ZoneInfo("Pacific/Apia"), utc(2011, 12, 30, 10), utc(2011, 12, 30, 10)),   # this day did not happen
])
def test_local_days_become_half_open_utc_seconds(first, last, place, begin, end):
    assert interval(first, last, place) == (begin, end)


def test_days_touch_without_a_gap_or_an_overlap():
    for place in (SAIGON, MELBOURNE, ZoneInfo("America/New_York"), ZoneInfo("America/Sao_Paulo")):
        edges = [interval(str(date.fromordinal(n)), str(date.fromordinal(n)), place) for n in range(date(2018, 1, 1).toordinal(), date(2021, 1, 1).toordinal())]
        assert all(one[1] == two[0] for one, two in zip(edges, edges[1:]))


@pytest.mark.parametrize("first, last", [("2026-01-02", "2026-01-01"), ("2026-01-01", None), (None, "2026-01-01"), ("2026-02-29", "2026-03-01"), ("2026-02-30", "2026-02-30")])
def test_impossible_ranges_are_refused(first, last):
    with pytest.raises(AppError) as error:
        interval(first, last, UTC)
    assert (error.value.code, error.value.status) == ("INVALID_DATE_RANGE", 422)


@pytest.mark.parametrize("name", ["Mars/Olympus", "", "..", "/etc/passwd", "../UTC", "America"])
def test_only_real_time_zones(name):
    with pytest.raises(AppError) as error:
        history.zone(name)
    assert error.value.code == "INVALID_TIMEZONE"


NOW = utc(2026, 12, 11, 12)


def known(seen=NOW - 60, index=NOW - 60, **months):
    rows = {name.replace("m", "").replace("_", "-"): value for name, value in months.items()}
    return Known({m: v if isinstance(v, tuple) else ("synced", v, 0) for m, v in rows.items()}, index, 0, NOW)


def test_a_period_needs_every_utc_month_it_touches():
    stored = known(m2026_09=utc(2026, 10, 5), m2026_10=("known", None, 0), m2026_11=("error", None, 0), m2026_12=NOW - 60)
    span = interval("2026-10-01", "2026-10-01", SAIGON)  # begins on September 30 in UTC
    assert stored.months(span) == {"2026-09": "loaded", "2026-10": "notLoaded"}
    assert stored.months(None) == {"2026-09": "loaded", "2026-10": "notLoaded", "2026-11": "failed", "2026-12": "loaded"}
    assert certain(stored.months(None)) == dict(complete=False, not_loaded=1, failed=1, stale=0)
    assert stored.months(interval("2027-01-01", "2027-01-31", UTC)) == {}  # the future
    assert stored.months(interval("2001-01-01", "2026-09-02", UTC)) == {"2026-09": "loaded"}  # nothing before the first month
    assert certain(stored.months(interval("2001-01-01", "2001-01-31", UTC)))["complete"]


def test_a_month_counts_as_current_only_for_days_it_was_seen_after():
    stored = known(m2026_11=utc(2026, 11, 10), m2026_12=NOW - 3 * games.RECHECK)
    assert stored.months(interval("2026-11-05", "2026-11-05", UTC)) == {"2026-11": "loaded"}
    assert stored.months(interval("2026-11-09", "2026-11-12", UTC)) == {"2026-11": "stale"}
    assert stored.months(interval("2026-12-11", "2026-12-11", UTC)) == {"2026-12": "stale"}


def test_a_month_that_the_list_of_chess_com_does_not_have():
    old = known(index=utc(2026, 10, 20), m2026_09=utc(2026, 10, 20))
    assert old.months(None) == {"2026-09": "loaded", "2026-10": "notLoaded", "2026-11": "notLoaded", "2026-12": "notLoaded"}
    new = known(m2026_09=utc(2026, 10, 20))
    assert new.months(None) == {"2026-09": "loaded", "2026-10": "empty", "2026-11": "empty", "2026-12": "empty"}
