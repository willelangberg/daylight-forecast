import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from conftest import SAMPLES, STOCKHOLM, TZ
from daylight.config import Confidence, Config, Scoring, Verification
from daylight.fetch import FetchError, parse_models
from daylight.verify import (
    accuracy, brightest, clear_sky_window, daylight_ends, forecasts_path, observe,
    observation_records, observed_path, parse_smhi, record, report,
)

CITY = STOCKHOLM.__class__("Stockholm", 59.33, 18.07, "Europe/Stockholm", 98735)
MODELS = ("metno_seamless", "ecmwf_ifs025", "icon_seamless")
CONFIG = Config((CITY,), 7, MODELS, Scoring(), Confidence(), Verification((1, 3, 7), 3))
SMHI = json.loads((SAMPLES / "smhi_98735_radiation_2026-12-10.json").read_text(encoding="utf-8"))
EIGHT_DAYS = json.loads((SAMPLES / "stockholm_2026-12-10_8days.json").read_text(encoding="utf-8"))


def test_smhi_values_are_hour_ends_in_local_time():
    m = {x.end: x for x in parse_smhi(SMHI, TZ)}
    # 14:00 UTC on 9 Dec is 15:00 local; that hour (14-15 local) holds the last light.
    last_light = m[datetime(2026, 12, 9, 15, tzinfo=TZ)]
    assert 0 < last_light.value < 20
    assert all(x.value >= 0 for x in m.values())  # small negative night values are clipped
    assert {x.quality for x in m.values()} <= {"G", "Y"}


def test_smhi_response_without_values_is_an_error():
    with pytest.raises(FetchError, match="no values"):
        parse_smhi({"parameter": {}}, TZ)


def test_daylight_hours_in_december():
    ends = daylight_ends(CITY, date(2026, 12, 9))
    # Sunrise 08:31, sunset 14:48. The hour 08-09 is out: at 08:30 the sun's centre is
    # still below the horizon. The hour 14-15 is in: at 14:30 it is still above.
    assert [e.hour for e in ends] == [10, 11, 12, 13, 14, 15]


def test_observation_skips_days_not_fully_measured():
    measurements = parse_smhi(SMHI, TZ)
    records = observation_records(CITY, measurements, [date(2026, 12, 9), date(2026, 12, 10)])
    assert [r["date"] for r in records] == ["2026-12-09"]  # the 10th is still in progress
    assert len(records[0]["hourly"]) == 6


def test_record_stores_each_lead_once(tmp_path):
    per_model, _ = parse_models(EIGHT_DAYS, 8, MODELS)
    today = date(2026, 12, 10)
    assert record(CITY, CONFIG, today, tmp_path, per_model) == 3
    assert record(CITY, CONFIG, today, tmp_path, per_model) == 0  # running twice adds nothing
    rows = [json.loads(line) for line in forecasts_path(CITY, tmp_path).read_text(encoding="utf-8").splitlines()]
    assert [(r["lead"], r["target"]) for r in rows] == [(1, "2026-12-11"), (3, "2026-12-13"), (7, "2026-12-17")]
    assert all(r["window"] and r["hourly"] for r in rows)
    assert rows[2]["confidence"] != "high"  # seven days ahead


def test_observe_fetches_only_past_days_with_forecasts(tmp_path):
    _write_forecast(tmp_path, "2026-12-09", lead=1, window=("12:00", "13:00"))
    _write_forecast(tmp_path, "2026-12-12", lead=3, window=("12:00", "13:00"))  # future: skipped
    assert observe(CITY, date(2026, 12, 10), tmp_path, raw=SMHI) == 1
    assert observe(CITY, date(2026, 12, 10), tmp_path, raw=SMHI) == 0
    assert "2026-12-09" in observed_path(CITY, tmp_path).read_text(encoding="utf-8")


def test_brightest_and_clear_sky_window():
    obs = {f"2026-12-09T{h:02d}:00:00+01:00": v for h, v in [(10, 10), (11, 47), (12, 80), (13, 99), (14, 65)]}
    assert brightest(obs, 3) == {"2026-12-09T12:00:00+01:00", "2026-12-09T13:00:00+01:00", "2026-12-09T14:00:00+01:00"}
    # Solar noon is 11:40, so the best clear-sky pair is 11-13 (hours ending 12 and 13).
    assert clear_sky_window(CITY, sorted(obs), 2) == ["2026-12-09T12:00:00+01:00", "2026-12-09T13:00:00+01:00"]


def test_accuracy_counts_hits_and_baseline(tmp_path):
    observe_raw = SMHI
    # 9 Dec measured: brightest hours end 11, 12, 13 (values 80, 99, 65 W/m²).
    _write_forecast(tmp_path, "2026-12-09", lead=1, window=("10:00", "12:00"))  # ends 11, 12: hit
    _write_forecast(tmp_path, "2026-12-09", lead=3, window=("08:00", "10:00"), issued="2026-12-06")  # miss
    observe(CITY, date(2026, 12, 10), tmp_path, raw=observe_raw)
    stats, dates = accuracy(CITY, CONFIG, tmp_path)
    assert dates == ["2026-12-09"]
    assert (stats[1].verified, stats[1].hits) == (1, 1)
    assert (stats[3].verified, stats[3].hits) == (1, 0)
    assert stats[1].baseline_hits == 1  # the clear-sky pair 11-13 was also among the brightest
    text = report(CONFIG, [CITY], date(2026, 12, 10), tmp_path)
    assert "| 1 day | 1 | 1 | 100% | 100% |" in text
    assert "| 3 days | 1 | 0 | 0% | 100% |" in text
    assert "| 7 days | 0 | 0 | – | – |" in text
    assert "SMHI" in text and "Open-Meteo.com" in text


def test_report_before_any_data(tmp_path):
    assert "No forecast can be checked yet" in report(CONFIG, [CITY], date(2026, 12, 10), tmp_path)


def _write_forecast(data_dir, target, lead, window, issued=None):
    t = date.fromisoformat(target)
    start = datetime.fromisoformat(f"{target}T{window[0]}").replace(tzinfo=TZ)
    end = datetime.fromisoformat(f"{target}T{window[1]}").replace(tzinfo=TZ)
    row = {
        "issued": issued or (t - timedelta(days=lead)).isoformat(), "target": target, "lead": lead,
        "model": "metno_seamless", "confidence": "medium",
        "window": {"start": start.isoformat(), "end": end.isoformat(), "score": 30, "label": "low_overcast"},
        "hourly": {},
    }
    path = forecasts_path(CITY, data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
