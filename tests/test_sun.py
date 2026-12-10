"""Check sun.py against published sunrise and sunset times for Stockholm.

Reference: timeanddate.com, Stockholm, December 2026, read on 2026-12-10.
The site prints whole minutes; we allow two minutes for that and for small
differences in the coordinates and refraction model used.
"""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from daylight.config import City
from daylight.sun import mid_hour_height, sun_day, sun_height

STOCKHOLM = City("Stockholm", 59.33, 18.07, "Europe/Stockholm")
TZ = ZoneInfo("Europe/Stockholm")
TOLERANCE = timedelta(minutes=2)

PUBLISHED = [
    # date, sunrise, sunset
    (date(2026, 12, 10), "08:32", "14:48"),
    (date(2026, 12, 11), "08:33", "14:47"),
    (date(2026, 12, 12), "08:35", "14:47"),
    (date(2026, 12, 21), "08:43", "14:48"),
]


def _at(day: date, hhmm: str) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime(day.year, day.month, day.day, h, m, tzinfo=TZ)


@pytest.mark.parametrize("day,sunrise,sunset", PUBLISHED)
def test_matches_published_times(day, sunrise, sunset):
    s = sun_day(STOCKHOLM, day)
    assert abs(s.sunrise - _at(day, sunrise)) <= TOLERANCE
    assert abs(s.sunset - _at(day, sunset)) <= TOLERANCE


def test_noon_height_matches_published():
    # Published: solar noon 11:40 at 7.8 degrees on 2026-12-10.
    s = sun_day(STOCKHOLM, date(2026, 12, 10))
    assert abs(s.noon - _at(date(2026, 12, 10), "11:40")) <= TOLERANCE
    assert s.noon_height == pytest.approx(7.8, abs=0.2)


def test_height_is_near_zero_at_sunrise():
    s = sun_day(STOCKHOLM, date(2026, 12, 10))
    # Sunrise is defined by the upper edge of the sun, so the centre is just below.
    assert -0.6 < sun_height(STOCKHOLM, s.sunrise) < 0.1


def test_mid_hour_height_uses_the_preceding_half_hour():
    end = datetime(2026, 12, 10, 10, 0, tzinfo=TZ)
    assert mid_hour_height(STOCKHOLM, end) == sun_height(STOCKHOLM, end - timedelta(minutes=30))


def test_midsummer_in_the_far_north_has_no_sunset():
    kiruna = City("Kiruna", 67.86, 20.23, "Europe/Stockholm")
    s = sun_day(kiruna, date(2026, 6, 21))
    assert s.sunrise is None and s.sunset is None
    assert s.noon_height > 40
