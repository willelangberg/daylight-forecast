from datetime import date, datetime, time

import pytest

from conftest import (
    CLEAR, MODELS, STOCKHOLM, TZ, load_models_raw, one_clear_day, overcast_week, parsed, set_sky,
)
from daylight.config import Confidence, Scoring
from daylight.fetch import Hour
from daylight.score import (
    BROKEN, CLEAR as CLEAR_LABEL, FOG, HIGH, LOW, LOW_OVERCAST, MEDIUM, THIN_HIGH,
    ScoredHour, Window, best_of_week, best_window, clear_sky_radiation, forecast_days,
    label_hour, rate_confidence, score_hours,
)

PRIMARY = MODELS[0]


def week(raw, scoring=Scoring(), now=None):
    return forecast_days(parsed(raw), PRIMARY, STOCKHOLM, scoring, Confidence(), now)


def hour(end_hhmm: str, radiation: float, *, low=100, total=100, mid=0, high=0, visibility=None, day=11):
    h, m = map(int, end_hhmm.split(":"))
    return Hour(datetime(2026, 12, day, h, m, tzinfo=TZ), total, low, mid, high,
                radiation, 0, radiation, 0, visibility)


# --- scoring ---------------------------------------------------------------

def test_clear_sky_radiation_is_zero_below_horizon_and_grows_with_height():
    assert clear_sky_radiation(-1) == 0
    assert 0 < clear_sky_radiation(5) < clear_sky_radiation(8) < clear_sky_radiation(50)
    assert clear_sky_radiation(7.8) == pytest.approx(98, abs=2)


def test_night_hours_score_zero_with_no_label():
    scored = score_hours([hour("05:00", 0), hour("06:00", 50)], STOCKHOLM, Scoring())
    assert [s.score for s in scored] == [0, 0]  # the sun is down, whatever the radiation
    assert all(s.label is None for s in scored)


def test_score_is_radiation_as_share_of_noon_clear_sky():
    noon_clear = clear_sky_radiation(7.85)  # sun height at solar noon on 11 Dec
    scored = score_hours([hour("11:00", noon_clear / 2), hour("12:00", noon_clear * 2)], STOCKHOLM, Scoring())
    assert scored[0].score == pytest.approx(50, abs=1)
    assert scored[1].score == 100  # capped


def test_morning_weight_applies_to_hours_ending_by_13_and_comes_from_config():
    hours = [hour("12:00", 50), hour("13:00", 50), hour("14:00", 50)]
    scored = score_hours(hours, STOCKHOLM, Scoring(time(13, 0), 1.5))
    assert [s.weighted / s.score for s in scored] == [1.5, 1.5, 1.0]
    plain = score_hours(hours, STOCKHOLM, Scoring(time(13, 0), 1.0))
    assert all(s.weighted == s.score for s in plain)


@pytest.mark.parametrize("total,low,mid,visibility,expected", [
    (100, 100, 0, 300, FOG),
    (100, 100, 0, None, LOW_OVERCAST),   # no visibility from the model: cannot call it fog
    (100, 85, 50, 8000, LOW_OVERCAST),
    (10, 5, 5, 20000, CLEAR_LABEL),
    (80, 10, 10, 20000, THIN_HIGH),
    (70, 50, 40, 20000, BROKEN),
    (90, 20, 70, 20000, BROKEN),
])
def test_labels(total, low, mid, visibility, expected):
    assert label_hour(total, low, mid, visibility) == expected


# --- windows ---------------------------------------------------------------

def _scored(scores, start_hour=10):
    return [ScoredHour(datetime(2026, 12, 11, start_hour + i, tzinfo=TZ), s, s, LOW_OVERCAST, 5, s)
            for i, s in enumerate(scores)]


def test_window_prefers_two_hours_when_close():
    w = best_window(_scored([20, 50, 55, 30]))
    assert [h.score for h in w.hours] == [50, 55]


def test_window_is_one_hour_when_one_hour_stands_out():
    w = best_window(_scored([10, 80, 20, 10]))
    assert [h.score for h in w.hours] == [80]


def test_window_times_cover_the_hours_before_the_stamps():
    w = Window(tuple(_scored([50, 55], start_hour=12)))
    assert (w.start.hour, w.end.hour) == (11, 13)


def test_no_window_without_daylight():
    night = [ScoredHour(datetime(2026, 12, 11, 2, tzinfo=TZ), 0, 0, None, -40, 0)]
    assert best_window(night) is None


def test_all_overcast_week_still_has_a_window_every_day():
    days = week(overcast_week())
    assert len(days) == 7
    assert all(d.window is not None for d in days)
    assert all(d.window.label == LOW_OVERCAST for d in days)
    assert all(15 <= d.window.score <= 25 for d in days)  # 20% of clear sky, near noon


def test_clear_day_is_the_best_of_the_week():
    raw = one_clear_day(date(2026, 12, 13))
    days = week(raw)
    best = best_of_week(days)
    assert best.date == date(2026, 12, 13)
    assert best.window.label == CLEAR_LABEL
    assert best.window.score >= 70
    assert all(d.window.score < 30 for d in days if d is not best)


def test_morning_weight_moves_the_window_earlier():
    # Equal light all day: with the weight, the window lands before 13:00.
    days = week(overcast_week(), Scoring(time(13, 0), 2.0))
    assert all(d.window.end.time() <= time(13, 0) for d in days)


def test_hours_already_past_are_not_offered():
    now = datetime(2026, 12, 10, 12, 30, tzinfo=TZ)
    today = week(overcast_week(), now=now)[0]
    assert today.window.start >= now.replace(minute=0)


def test_real_sample_scores_every_day():
    days = week(load_models_raw())
    assert [d.date for d in days] == [date(2026, 12, d) for d in range(10, 17)]
    for d in days:
        assert d.window is not None
        assert all(0 <= h.score <= 100 for h in d.hours)


# --- confidence ------------------------------------------------------------

def test_models_that_agree_give_high_confidence_up_to_three_days_ahead():
    days = week(overcast_week())
    assert [d.confidence for d in days] == [HIGH] * 4 + [MEDIUM] * 3
    assert all(d.difference == 0 for d in days)


def test_a_model_that_disagrees_lowers_confidence():
    raw = overcast_week()
    set_sky(raw, "icon_seamless", date(2026, 12, 11), **CLEAR)
    days = {d.date: d for d in week(raw)}
    assert days[date(2026, 12, 11)].confidence == LOW
    assert days[date(2026, 12, 12)].confidence == HIGH


@pytest.mark.parametrize("difference,days_ahead,expected", [
    (5, 0, HIGH), (10, 3, HIGH), (5, 4, MEDIUM), (15, 1, MEDIUM), (25, 0, LOW), (None, 0, LOW),
])
def test_rate_confidence(difference, days_ahead, expected):
    assert rate_confidence(difference, days_ahead, Confidence()) == expected
