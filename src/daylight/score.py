"""Score each hour for natural light, find the best windows, and rate confidence.

Score. Each hour gets 0-100: the forecast global radiation at ground level as a share
of what a clear sky would give at that day's solar noon. A clear hour around noon
scores close to 100. The same sky an hour after sunrise scores lower, because there is
less light. In December in Stockholm, heavy overcast scores about 15-30. Using the
day's own clear-sky maximum as 100 keeps scores comparable through the year, and the
darkest weeks still get a usable range. Hours with the sun below the horizon score 0.

Open-Meteo radiation is a mean over the hour before its time stamp, so an hour here is
the interval (end - 1 h, end], and the sun's height is taken at the middle of it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .config import City, Confidence, Scoring
from .fetch import Hour
from .sun import mid_hour_height, sun_day

# Cloud labels, in the order the rules are checked.
FOG = "fog"
LOW_OVERCAST = "low_overcast"
CLEAR = "clear"
THIN_HIGH = "thin_high_cloud"
BROKEN = "broken_cloud"
LABELS = (CLEAR, THIN_HIGH, BROKEN, LOW_OVERCAST, FOG)

FOG_MAX_VISIBILITY_M = 1000   # below this the hour is fog, whatever the cloud layers say
LOW_OVERCAST_MIN_LOW = 80     # % low cloud
CLEAR_MAX_TOTAL = 20          # % total cloud
THIN_HIGH_MAX_LOW_MID = 30    # % low and % mid cloud both below this, so the cover is mostly high

# A two-hour window is chosen over the best single hour unless that hour beats the
# two-hour mean by more than this many points.
WINDOW_TWO_HOUR_TOLERANCE = 10

HIGH, MEDIUM, LOW = "high", "medium", "low"


@dataclass(frozen=True)
class ScoredHour:
    end: datetime          # the hour covers (end - 1 h, end]
    score: int             # 0-100, unweighted
    weighted: float        # score times the morning weight, used only for ranking
    label: str | None      # one of LABELS; None when the sun is down
    sun_height: float      # degrees, at the middle of the hour
    radiation: float       # W/m², global horizontal, mean over the hour

    @property
    def start(self) -> datetime:
        return self.end - timedelta(hours=1)

    @property
    def daylight(self) -> bool:
        return self.sun_height > 0


@dataclass(frozen=True)
class Window:
    hours: tuple[ScoredHour, ...]

    @property
    def start(self) -> datetime:
        return self.hours[0].start

    @property
    def end(self) -> datetime:
        return self.hours[-1].end

    @property
    def score(self) -> int:
        return round(sum(h.score for h in self.hours) / len(self.hours))

    @property
    def weighted(self) -> float:
        return sum(h.weighted for h in self.hours) / len(self.hours)

    @property
    def label(self) -> str | None:
        """The label of the window's brightest hour."""
        return max(self.hours, key=lambda h: h.score).label


@dataclass(frozen=True)
class Day:
    date: date
    hours: tuple[ScoredHour, ...]
    window: Window | None    # None if no daylight hour is left that day
    confidence: str
    difference: float | None  # mean hourly score difference to the most different model


def clear_sky_radiation(sun_height: float) -> float:
    """Clear-sky global horizontal radiation in W/m² (Haurwitz model)."""
    if sun_height <= 0:
        return 0.0
    cos_zenith = math.sin(math.radians(sun_height))
    return 1098 * cos_zenith * math.exp(-0.057 / cos_zenith)


def label_hour(cloud_total: float, cloud_low: float, cloud_mid: float, visibility: float | None) -> str:
    if visibility is not None and visibility < FOG_MAX_VISIBILITY_M:
        return FOG
    if cloud_low >= LOW_OVERCAST_MIN_LOW:
        return LOW_OVERCAST
    if cloud_total <= CLEAR_MAX_TOTAL:
        return CLEAR
    if cloud_low < THIN_HIGH_MAX_LOW_MID and cloud_mid < THIN_HIGH_MAX_LOW_MID:
        return THIN_HIGH
    return BROKEN


def score_hours(hours: list[Hour], city: City, scoring: Scoring) -> list[ScoredHour]:
    """Score every hour. Cloud cover is an instant value, so an hour's label uses the
    mean of the values at its start and end."""
    references: dict[date, float] = {}
    result = []
    for i, hour in enumerate(hours):
        prev = hours[i - 1] if i else hour
        day = (hour.time - timedelta(minutes=30)).date()
        if day not in references:
            references[day] = clear_sky_radiation(sun_day(city, day).noon_height)
        height = mid_hour_height(city, hour.time)

        if height <= 0 or references[day] <= 0:
            score, label = 0, None
        else:
            score = round(min(100.0, 100 * hour.shortwave_radiation / references[day]))
            visibility = None
            if hour.visibility is not None and prev.visibility is not None:
                visibility = min(hour.visibility, prev.visibility)
            label = label_hour(
                (hour.cloud_cover + prev.cloud_cover) / 2,
                (hour.cloud_cover_low + prev.cloud_cover_low) / 2,
                (hour.cloud_cover_mid + prev.cloud_cover_mid) / 2,
                visibility,
            )
        morning = hour.time.time() <= scoring.morning_until and hour.time.date() == day
        weight = scoring.morning_weight if morning and score else 1.0
        result.append(ScoredHour(hour.time, score, score * weight, label, height, hour.shortwave_radiation))
    return result


def best_window(hours: list[ScoredHour] | tuple[ScoredHour, ...]) -> Window | None:
    """The best block of one or two consecutive daylight hours, ranked by weighted score.

    A single hour always has a mean at least as high as any pair that contains it, so the
    best pair is preferred unless the best single hour beats it by more than
    WINDOW_TWO_HOUR_TOLERANCE points. Ties go to the earlier window.
    """
    usable = [h for h in hours if h.daylight]
    if not usable:
        return None
    singles = [Window((h,)) for h in usable]
    pairs = [
        Window((a, b)) for a, b in zip(usable, usable[1:]) if b.end - a.end == timedelta(hours=1)
    ]
    best_single = max(singles, key=lambda w: w.weighted)  # max keeps the first of equals
    if not pairs:
        return best_single
    best_pair = max(pairs, key=lambda w: w.weighted)
    if best_single.weighted - best_pair.weighted > WINDOW_TWO_HOUR_TOLERANCE:
        return best_single
    return best_pair


def _by_day(hours: list[ScoredHour]) -> dict[date, list[ScoredHour]]:
    days: dict[date, list[ScoredHour]] = {}
    for h in hours:
        days.setdefault(h.start.date(), []).append(h)
    return days


def day_difference(primary: list[ScoredHour], other: list[ScoredHour]) -> float | None:
    """Mean absolute difference in score over the daylight hours of one day, or None if
    the other model does not cover every daylight hour of that day."""
    other_by_end = {h.end: h for h in other}
    daylight = [h for h in primary if h.daylight]
    if not daylight or any(h.end not in other_by_end for h in daylight):
        return None
    return sum(abs(h.score - other_by_end[h.end].score) for h in daylight) / len(daylight)


def rate_confidence(difference: float | None, days_ahead: int, rules: Confidence) -> str:
    if difference is None:
        return LOW
    if difference <= rules.high_max_difference:
        level = HIGH
    elif difference <= rules.medium_max_difference:
        level = MEDIUM
    else:
        level = LOW
    if level == HIGH and days_ahead > rules.high_max_days_ahead:
        level = MEDIUM
    return level


def forecast_days(
    per_model: dict[str, list[Hour]],
    primary: str,
    city: City,
    scoring: Scoring,
    confidence: Confidence,
    now: datetime | None = None,
    issued: date | None = None,
) -> list[Day]:
    """Score the primary model, find each day's window, and rate each day's confidence
    by comparing the primary model with the others.

    With `now`, hours that have already ended are not offered as windows. `issued` is
    the day the forecast was made, which sets how many days ahead each day is; it
    defaults to the first forecast day.
    """
    scored = {m: score_hours(hours, city, scoring) for m, hours in per_model.items()}
    first = per_model[primary][0].time.date()
    # The 00:00 hour covers the last hour of the day before the forecast: drop that day.
    primary_days = {d: h for d, h in _by_day(scored[primary]).items() if d >= first}
    other_days = {m: _by_day(s) for m, s in scored.items() if m != primary}

    days = []
    for day, hours in sorted(primary_days.items()):
        upcoming = [h for h in hours if now is None or h.end > now]
        differences = [
            d for d in (day_difference(hours, o.get(day, [])) for o in other_days.values()) if d is not None
        ]
        difference = max(differences) if differences else None
        days.append(
            Day(
                date=day,
                hours=tuple(hours),
                window=best_window(upcoming),
                confidence=rate_confidence(difference, (day - (issued or first)).days, confidence),
                difference=difference,
            )
        )
    return days


def best_of_week(days: list[Day]) -> Day | None:
    """The day with the best window, by weighted score. Ties go to the earlier day."""
    with_window = [d for d in days if d.window]
    return max(with_window, key=lambda d: d.window.weighted) if with_window else None
