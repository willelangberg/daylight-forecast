"""Print one day's hourly forecast with the sun's height next to it.

    python -m daylight.day                       # today, live data
    python -m daylight.day --date 2026-12-11     # another day in the forecast
    python -m daylight.day --sample data/samples/stockholm_2026-12-10.json
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from .config import load_config
from .fetch import FetchError, fetch_models, parse
from .sun import mid_hour_height, sun_day, sun_height


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--date", type=date.fromisoformat, help="day to show (default: first forecast day)")
    parser.add_argument("--sample", type=Path, help="read a saved response instead of fetching")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    config = load_config()
    city = config.city
    try:
        if args.sample:
            raw = json.loads(args.sample.read_text(encoding="utf-8"))
            hours = parse(raw, len(raw["hourly"]["time"]) // 24, config.primary_model)
        else:
            _, per_model, _ = fetch_models(city, config.days, config.models)
            hours = per_model[config.primary_model]
    except FetchError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    day = args.date or hours[0].time.date()
    rows = [h for h in hours if h.time.date() == day]
    if not rows:
        print(f"Error: {day} is not in the forecast.", file=sys.stderr)
        return 1

    s = sun_day(city, day)
    rise = f"{s.sunrise:%H:%M}" if s.sunrise else "none"
    set_ = f"{s.sunset:%H:%M}" if s.sunset else "none"
    print(f"{city.name}, {day:%A %Y-%m-%d}, model {config.primary_model}. Sunrise {rise}, sunset {set_}, "
          f"solar noon {s.noon:%H:%M} at {s.noon_height:.1f}°")
    print("Radiation and sunshine are means/sums over the hour ending at the time shown;")
    print("'sun mid' is the sun's height in the middle of that hour.\n")
    print(" time  sun@h  sun mid  cloud  low  mid high  global  direct  diffuse  sunshine")
    print("        (°)     (°)     (%)   (%)  (%)  (%)  (W/m²)  (W/m²)   (W/m²)    (min)")
    for h in rows:
        print(f"{h.time:%H:%M} {sun_height(city, h.time):6.1f} {mid_hour_height(city, h.time):7.1f}"
              f" {h.cloud_cover:6.0f} {h.cloud_cover_low:4.0f} {h.cloud_cover_mid:4.0f}"
              f" {h.cloud_cover_high:4.0f} {h.shortwave_radiation:7.0f} {h.direct_radiation:7.0f}"
              f" {h.diffuse_radiation:8.0f} {h.sunshine_duration / 60:9.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
