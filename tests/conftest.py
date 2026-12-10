"""Shared fixtures. Test weeks are built from the real saved response, with the cloud and
radiation fields rewritten so the expected result is known."""

import copy
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from daylight.config import City, Confidence, Config, Scoring
from daylight.fetch import parse_models
from daylight.score import clear_sky_radiation
from daylight.sun import mid_hour_height

SAMPLES = Path(__file__).resolve().parents[1] / "data" / "samples"
MODELS_SAMPLE = SAMPLES / "stockholm_2026-12-10_models.json"
STOCKHOLM = City("Stockholm", 59.33, 18.07, "Europe/Stockholm")
MODELS = ("metno_seamless", "ecmwf_ifs025", "icon_seamless")
CONFIG = Config((STOCKHOLM,), 7, MODELS, Scoring(), Confidence())
TZ = ZoneInfo("Europe/Stockholm")


def load_models_raw() -> dict:
    return json.loads(MODELS_SAMPLE.read_text(encoding="utf-8"))


def set_sky(raw: dict, model: str, day: date | None, *, total, low, mid, high, light, visibility=20000):
    """Rewrite one model's sky for one day (or the whole week when day is None).

    `light` is the share of clear-sky radiation that reaches the ground (0-1).
    """
    hourly = raw["hourly"]
    for i, t in enumerate(hourly["time"]):
        end = datetime.fromisoformat(t).replace(tzinfo=TZ)
        if day is not None and (end - timedelta(minutes=30)).date() != day:
            continue
        for field, value in [("cloud_cover", total), ("cloud_cover_low", low),
                             ("cloud_cover_mid", mid), ("cloud_cover_high", high)]:
            hourly[f"{field}_{model}"][i] = value
        if f"visibility_{model}" in hourly and hourly[f"visibility_{model}"][i] is not None:
            hourly[f"visibility_{model}"][i] = visibility
        hourly[f"shortwave_radiation_{model}"][i] = round(
            light * clear_sky_radiation(mid_hour_height(STOCKHOLM, end)), 1
        )
    return raw


OVERCAST = dict(total=100, low=100, mid=60, high=0, light=0.2)
CLEAR = dict(total=5, low=0, mid=0, high=5, light=0.8)


def overcast_week() -> dict:
    raw = load_models_raw()
    for m in MODELS:
        set_sky(raw, m, None, **OVERCAST)
    return raw


def one_clear_day(day: date) -> dict:
    raw = overcast_week()
    for m in MODELS:
        set_sky(raw, m, day, **CLEAR)
    return raw


def parsed(raw: dict) -> dict:
    per_model, warnings = parse_models(raw, 7, MODELS)
    assert not warnings
    return per_model


@pytest.fixture
def config():
    return CONFIG
