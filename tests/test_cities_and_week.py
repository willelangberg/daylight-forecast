import json
from datetime import date

import pytest

from conftest import MODELS, SAMPLES, STOCKHOLM, overcast_week, parsed
from daylight.config import Confidence, Scoring, load_config
from daylight.fetch import build_url, parse_models
from daylight.main import run_many, week_start
from daylight.score import HIGH, MEDIUM, forecast_days


def test_config_has_four_cities_with_smhi_stations():
    config = load_config()
    assert [c.name for c in config.cities] == ["Stockholm", "Göteborg", "Malmö", "Umeå"]
    assert all(c.smhi_station for c in config.cities)
    assert config.city_named("goteborg").name == "Göteborg"
    assert config.city_named("UMEÅ").slug == "umea"
    with pytest.raises(ValueError, match="No city 'Oslo'"):
        config.city_named("Oslo")


@pytest.mark.parametrize("today,expected", [
    (date(2026, 12, 13), date(2026, 12, 14)),  # Sunday -> tomorrow
    (date(2026, 12, 14), date(2026, 12, 14)),  # Monday -> today
    (date(2026, 12, 10), date(2026, 12, 14)),  # Thursday -> next Monday
])
def test_week_starts_on_the_coming_monday(today, expected):
    assert week_start(today) == expected
    assert week_start(today, "today") == today


def test_url_uses_explicit_dates_when_a_start_is_given():
    url = build_url(STOCKHOLM, 7, MODELS, date(2026, 12, 14))
    assert "start_date=2026-12-14" in url and "end_date=2026-12-20" in url
    assert "forecast_days" not in url
    assert "forecast_days=7" in build_url(STOCKHOLM, 7, MODELS)


def test_days_ahead_count_from_the_day_the_forecast_was_made():
    # The sample covers 10-16 Dec and the models agree, so only days ahead matters.
    raw = overcast_week()
    days = forecast_days(parsed(raw), MODELS[0], STOCKHOLM, Scoring(), Confidence(),
                         issued=date(2026, 12, 7))
    assert [d.confidence for d in days] == [HIGH] + [MEDIUM] * 6  # the 10th is 3 days after the 7th
    days = forecast_days(parsed(raw), MODELS[0], STOCKHOLM, Scoring(), Confidence(),
                         issued=date(2026, 12, 9))
    assert [d.confidence for d in days] == [HIGH] * 3 + [MEDIUM] * 4


def test_comparison_model_with_gaps_is_kept_for_the_days_it_covers():
    raw = overcast_week()
    icon = raw["hourly"]["shortwave_radiation_icon_seamless"]
    for i in range(24 * 5, len(icon)):  # ICON ends after five days
        icon[i] = None
    per_model, warnings = parse_models(raw, 7, MODELS)
    assert not warnings
    assert len(per_model["icon_seamless"]) == 24 * 5
    days = forecast_days(per_model, MODELS[0], STOCKHOLM, Scoring(), Confidence())
    assert all(d.difference == 0 for d in days)  # ECMWF still covers the last two days


def test_primary_model_with_gaps_is_an_error():
    raw = overcast_week()
    raw["hourly"]["shortwave_radiation_metno_seamless"][50] = None
    with pytest.raises(Exception, match="Primary model metno_seamless"):
        parse_models(raw, 7, MODELS)


def test_every_city_and_language_is_saved(tmp_path):
    sample = tmp_path / "week.json"
    sample.write_text(json.dumps(overcast_week()), encoding="utf-8")
    config = load_config()
    results = run_many(["en", "sv"], list(config.cities), config, sample=sample, output_dir=tmp_path)
    names = sorted(p.name for _, p in results.values())
    assert names == sorted(f"2026-12-10_{slug}_{lang}.md"
                           for slug in ["stockholm", "goteborg", "malmo", "umea"] for lang in ["en", "sv"])
    assert "Umeå" in results[("Umeå", "en")][0]
