"""Sunrise, sunset and the sun's height, using the astral library."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from astral import Observer
from astral.sun import elevation, sun

from .config import City


@dataclass(frozen=True)
class SunDay:
    date: date
    sunrise: datetime | None  # None when the sun does not rise or does not set that day
    sunset: datetime | None
    noon: datetime
    noon_height: float  # degrees above the horizon


def _observer(city: City) -> Observer:
    return Observer(latitude=city.latitude, longitude=city.longitude)


def sun_height(city: City, when: datetime) -> float:
    """The sun's height above the horizon in degrees, refraction included."""
    return elevation(_observer(city), when, with_refraction=True)


def mid_hour_height(city: City, hour_end: datetime) -> float:
    """Sun height in the middle of the hour that ends at `hour_end`.

    Open-Meteo's radiation values are means over the preceding hour, so this is the
    height that matches a radiation value stamped `hour_end`.
    """
    return sun_height(city, hour_end - timedelta(minutes=30))


def sun_day(city: City, day: date) -> SunDay:
    tz = ZoneInfo(city.timezone)
    observer = _observer(city)
    try:
        times = sun(observer, day, tzinfo=tz)
        sunrise, sunset, noon = times["sunrise"], times["sunset"], times["noon"]
    except ValueError:  # polar day or night
        from astral.sun import noon as solar_noon

        sunrise = sunset = None
        noon = solar_noon(observer, day, tzinfo=tz)
    return SunDay(day, sunrise, sunset, noon, sun_height(city, noon))
