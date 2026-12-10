"""Check past forecasts against measured sunlight from SMHI.

    python -m daylight.verify record    # store today's forecasts for 1, 3 and 7 days ahead
    python -m daylight.verify observe   # store SMHI measurements for days that have forecasts
    python -m daylight.verify report    # write output/accuracy.md
    python -m daylight.verify daily     # all three, in that order (what the schedule runs)

Observations are SMHI parameter 11, global irradiance (W/m², mean over one hour) from
the station named in config.toml. The API gives Unix time stamps in milliseconds, UTC.
Each value is the mean of the hour that ENDS at its time stamp. The docs do not say
this; the data shows it: on 2026-12-09 the Stockholm value stamped 14:00 UTC is
10 W/m², and the sun set at 13:48 UTC.

A forecast is a hit when every hour of its best window is among the `top_hours`
brightest measured daylight hours of that day. The baseline picks a window of the
same length from the clear-sky curve alone (around solar noon), so the report shows
whether the forecast does better than simply saying "midday".
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .config import PROJECT_ROOT, City, Config, load_config
from .fetch import FetchError, fetch_models, get_json
from .score import Day, clear_sky_radiation, forecast_days
from .sun import mid_hour_height

SMHI_URL = (
    "https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/11/station/{station}"
    "/period/latest-months/data.json"
)
DATA_DIR = PROJECT_ROOT / "data" / "verification"
OUTPUT_DIR = PROJECT_ROOT / "output"


# --- storage ---------------------------------------------------------------

def _read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _append_jsonl(path: Path, records: list[dict]) -> None:
    if not records:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")


def forecasts_path(city: City, data_dir: Path = DATA_DIR) -> Path:
    return data_dir / city.slug / "forecasts.jsonl"


def observed_path(city: City, data_dir: Path = DATA_DIR) -> Path:
    return data_dir / city.slug / "observed.jsonl"


# --- record forecasts ------------------------------------------------------

def forecast_records(days: list[Day], issued: date, leads: tuple[int, ...], model: str) -> list[dict]:
    by_date = {d.date: d for d in days}
    records = []
    for lead in leads:
        day = by_date.get(issued + timedelta(days=lead))
        if day is None:
            continue
        w = day.window
        records.append({
            "issued": issued.isoformat(),
            "target": day.date.isoformat(),
            "lead": lead,
            "model": model,
            "confidence": day.confidence,
            "window": None if w is None else {
                "start": w.start.isoformat(), "end": w.end.isoformat(), "score": w.score, "label": w.label,
            },
            # Score of every daylight hour, keyed by the local time the hour ends.
            "hourly": {h.end.isoformat(): h.score for h in day.hours if h.daylight},
        })
    return records


def record(city: City, config: Config, today: date, data_dir: Path = DATA_DIR, per_model=None) -> int:
    """Store the forecasts made today for each lead. Returns how many were new."""
    days_needed = max(config.verification.leads) + 1
    if per_model is None:
        _, per_model, _ = fetch_models(city, days_needed, config.models, start=today)
    days = forecast_days(per_model, config.primary_model, city, config.scoring, config.confidence,
                         issued=today)
    path = forecasts_path(city, data_dir)
    have = {(r["issued"], r["lead"]) for r in _read_jsonl(path)}
    new = [r for r in forecast_records(days, today, config.verification.leads, config.primary_model)
           if (r["issued"], r["lead"]) not in have]
    _append_jsonl(path, new)
    return len(new)


# --- observations ----------------------------------------------------------

@dataclass(frozen=True)
class Measurement:
    end: datetime     # local time the hour ends
    value: float      # W/m², mean over the hour; small negative night values set to 0
    quality: str      # G: controlled and approved; Y: suspicious, aggregated or not yet checked


def parse_smhi(raw: dict, tz: ZoneInfo) -> list[Measurement]:
    values = raw.get("value")
    if not isinstance(values, list):
        raise FetchError("The SMHI response has no values.")
    result = []
    for v in values:
        if v.get("value") in (None, ""):
            continue
        end = datetime.fromtimestamp(v["date"] / 1000, timezone.utc).astimezone(tz)
        result.append(Measurement(end, max(0.0, float(v["value"])), v.get("quality", "")))
    return result


def daylight_ends(city: City, day: date) -> list[datetime]:
    """Local end times of the hours of `day` with the sun above the horizon at mid-hour."""
    tz = ZoneInfo(city.timezone)
    start = datetime(day.year, day.month, day.day, tzinfo=tz)
    ends = [start + timedelta(hours=h) for h in range(1, 25)]
    return [e for e in ends if mid_hour_height(city, e) > 0]


def observation_records(city: City, measurements: list[Measurement], days: list[date]) -> list[dict]:
    """One record per day whose daylight hours were all measured. Other days are skipped."""
    by_end = {m.end: m for m in measurements}
    records = []
    for day in days:
        ends = daylight_ends(city, day)
        if not ends or any(e not in by_end for e in ends):
            continue
        quality: dict[str, int] = {}
        for e in ends:
            quality[by_end[e].quality] = quality.get(by_end[e].quality, 0) + 1
        records.append({
            "date": day.isoformat(),
            "station": city.smhi_station,
            "hourly": {e.isoformat(): by_end[e].value for e in ends},
            "quality": quality,
        })
    return records


def observe(city: City, today: date, data_dir: Path = DATA_DIR, raw: dict | None = None) -> int:
    """Store measurements for past days that have a stored forecast. Returns how many new."""
    if city.smhi_station is None:
        return 0
    have = {r["date"] for r in _read_jsonl(observed_path(city, data_dir))}
    wanted = sorted({
        date.fromisoformat(r["target"]) for r in _read_jsonl(forecasts_path(city, data_dir))
        if r["target"] not in have and date.fromisoformat(r["target"]) < today
    })
    if not wanted:
        return 0
    if raw is None:
        raw = get_json(SMHI_URL.format(station=city.smhi_station), "SMHI", f"SMHI observations for {city.name}")
    records = observation_records(city, parse_smhi(raw, ZoneInfo(city.timezone)), wanted)
    _append_jsonl(observed_path(city, data_dir), records)
    return len(records)


# --- accuracy --------------------------------------------------------------

def _window_ends(window: dict) -> list[str]:
    start, end = datetime.fromisoformat(window["start"]), datetime.fromisoformat(window["end"])
    hours = round((end - start) / timedelta(hours=1))
    return [(start + timedelta(hours=i + 1)).isoformat() for i in range(hours)]


def brightest(observed: dict[str, float], n: int) -> set[str]:
    """The n brightest measured hours (ties go to the earlier hour)."""
    ranked = sorted(observed, key=lambda end: (-observed[end], end))
    return set(ranked[:n])


def clear_sky_window(city: City, ends: list[str], length: int) -> list[str]:
    """The `length` consecutive hours with the most clear-sky radiation."""
    if length > len(ends):
        return ends
    energy = [clear_sky_radiation(mid_hour_height(city, datetime.fromisoformat(e))) for e in ends]
    best = max(range(len(ends) - length + 1), key=lambda i: sum(energy[i:i + length]))
    return ends[best:best + length]


@dataclass
class LeadStats:
    lead: int
    verified: int = 0
    hits: int = 0
    baseline_hits: int = 0


def accuracy(city: City, config: Config, data_dir: Path = DATA_DIR) -> tuple[dict[int, LeadStats], list[str]]:
    """Hit rates per lead, and the verified target dates."""
    observed = {r["date"]: r["hourly"] for r in _read_jsonl(observed_path(city, data_dir))}
    stats = {lead: LeadStats(lead) for lead in config.verification.leads}
    dates = set()
    for f in _read_jsonl(forecasts_path(city, data_dir)):
        obs = observed.get(f["target"])
        if obs is None or f["lead"] not in stats or f["window"] is None:
            continue
        top = brightest(obs, config.verification.top_hours)
        window = _window_ends(f["window"])
        baseline = clear_sky_window(city, sorted(obs), len(window))
        s = stats[f["lead"]]
        s.verified += 1
        s.hits += all(e in top for e in window)
        s.baseline_hits += all(e in top for e in baseline)
        dates.add(f["target"])
    return stats, sorted(dates)


def _pct(part: int, whole: int) -> str:
    return f"{round(100 * part / whole)}%" if whole else "–"


def report(config: Config, cities: list[City], today: date, data_dir: Path = DATA_DIR) -> str:
    top = config.verification.top_hours
    lines = [
        "# Daylight forecast accuracy",
        "",
        f"Made {today.isoformat()}. A forecast is a hit when every hour of its best window was among "
        f"the {top} brightest measured daylight hours of that day. The baseline picks a window of the "
        "same length around solar noon, from the clear-sky curve alone.",
        "",
    ]
    for city in cities:
        stats, dates = accuracy(city, config, data_dir)
        lines += [f"## {city.name}", ""]
        if not dates:
            lines += ["No forecast can be checked yet: it needs a stored forecast and a full day of "
                      "measurements for the same day.", ""]
            continue
        lines += [
            f"{len(dates)} days checked, {dates[0]} to {dates[-1]}. Station: SMHI {city.smhi_station}.",
            "",
            "| Made ahead | Checked | Hits | Hit rate | Baseline hit rate |",
            "|---|---|---|---|---|",
        ]
        for s in stats.values():
            lines.append(f"| {s.lead} day{'s' if s.lead != 1 else ''} | {s.verified} | {s.hits} | "
                         f"{_pct(s.hits, s.verified)} | {_pct(s.baseline_hits, s.verified)} |")
        lines.append("")
    lines += [
        "Forecasts: Open-Meteo.com (CC BY 4.0). Measurements: SMHI open data (CC BY 4.0), hourly "
        "global irradiance, ranked per day by this tool. Recent SMHI values are not yet fully "
        "quality-checked.",
    ]
    return "\n".join(lines) + "\n"


# --- command line ----------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=["record", "observe", "report", "daily"])
    parser.add_argument("--city", nargs="+", help="cities from config.toml (default: all)")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    config = load_config()
    cities = [config.city_named(c) for c in args.city] if args.city else list(config.cities)
    failed = False
    for city in cities:
        today = datetime.now(ZoneInfo(city.timezone)).date()
        try:
            if args.step in ("record", "daily"):
                print(f"{city.name}: stored {record(city, config, today)} new forecasts.")
            if args.step in ("observe", "daily"):
                print(f"{city.name}: stored {observe(city, today)} new days of measurements.")
        except FetchError as e:
            # One city failing should not stop the others.
            print(f"Error ({city.name}): {e}", file=sys.stderr)
            failed = True
    if args.step in ("report", "daily"):
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        path = OUTPUT_DIR / "accuracy.md"
        path.write_text(report(config, cities, datetime.now(ZoneInfo(config.city.timezone)).date()),
                        encoding="utf-8")
        print(f"Saved {path}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
