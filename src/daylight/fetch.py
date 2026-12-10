"""Fetch hourly cloud and radiation forecasts from the Open-Meteo forecast API.

Field names and units were checked against https://open-meteo.com/en/docs and a
live response on 2026-12-10; see the README for the list.
"""

from __future__ import annotations

import argparse
import json
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

from .config import PROJECT_ROOT, City, load_config

API_URL = "https://api.open-meteo.com/v1/forecast"
USER_AGENT = "daylight-forecast/0.1"
TIMEOUT_SECONDS = 20
RETRIES = 2  # extra attempts after the first one
RETRY_PAUSE_SECONDS = 2

HOURLY_FIELDS = (
    "cloud_cover",          # %, instant
    "cloud_cover_low",      # %, instant, clouds and fog up to 3 km
    "cloud_cover_mid",      # %, instant, 3-8 km
    "cloud_cover_high",     # %, instant, above 8 km
    "shortwave_radiation",  # W/m², mean over the preceding hour (global horizontal)
    "direct_radiation",     # W/m², mean over the preceding hour
    "diffuse_radiation",    # W/m², mean over the preceding hour
    "sunshine_duration",    # s, sum over the preceding hour
)


class FetchError(Exception):
    """The forecast could not be fetched, or came back missing or incomplete."""


@dataclass(frozen=True)
class Hour:
    """One forecast hour. Radiation and sunshine describe the hour that ends at `time`."""

    time: datetime  # local, time zone aware
    cloud_cover: float
    cloud_cover_low: float
    cloud_cover_mid: float
    cloud_cover_high: float
    shortwave_radiation: float
    direct_radiation: float
    diffuse_radiation: float
    sunshine_duration: float


def build_url(city: City, days: int) -> str:
    query = {
        "latitude": city.latitude,
        "longitude": city.longitude,
        "hourly": ",".join(HOURLY_FIELDS),
        "timezone": city.timezone,
        "forecast_days": days,
    }
    return f"{API_URL}?{urllib.parse.urlencode(query)}"


def _http_get(url: str, timeout: float) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def fetch_raw(
    city: City,
    days: int,
    *,
    get: Callable[[str, float], bytes] = _http_get,
    pause: float = RETRY_PAUSE_SECONDS,
) -> dict:
    """Return the decoded JSON response, retrying network and server errors."""
    url = build_url(city, days)
    last_error = "unknown error"
    for attempt in range(1 + RETRIES):
        if attempt:
            time.sleep(pause)
        try:
            body = get(url, TIMEOUT_SECONDS)
        except urllib.error.HTTPError as e:
            reason = _error_reason(e)
            if 400 <= e.code < 500 and e.code != 429:
                raise FetchError(f"Open-Meteo rejected the request (HTTP {e.code}): {reason}") from e
            last_error = f"HTTP {e.code}: {reason}"
            continue
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as e:
            last_error = str(getattr(e, "reason", e))
            continue
        try:
            return json.loads(body)
        except json.JSONDecodeError as e:
            last_error = f"response was not valid JSON ({e})"
    raise FetchError(f"Could not fetch the forecast after {1 + RETRIES} attempts: {last_error}")


def _error_reason(e: urllib.error.HTTPError) -> str:
    try:
        return json.loads(e.read()).get("reason", e.reason)
    except Exception:
        return str(e.reason)


def parse(raw: dict, days: int) -> list[Hour]:
    """Turn a response into hourly rows, or raise FetchError if anything is missing."""
    hourly = raw.get("hourly")
    if not isinstance(hourly, dict) or "time" not in hourly:
        raise FetchError("The response has no hourly data.")
    missing = [f for f in HOURLY_FIELDS if f not in hourly]
    if missing:
        raise FetchError(f"The response is missing hourly fields: {', '.join(missing)}")

    expected = days * 24
    times = hourly["time"]
    if len(times) != expected:
        raise FetchError(f"Expected {expected} hours, got {len(times)}.")
    for field in HOURLY_FIELDS:
        values = hourly[field]
        if len(values) != expected:
            raise FetchError(f"Field {field} has {len(values)} values, expected {expected}.")
        gaps = [times[i] for i, v in enumerate(values) if v is None]
        if gaps:
            raise FetchError(
                f"Field {field} has no value for {len(gaps)} hours (first: {gaps[0]})."
            )

    tz = ZoneInfo(raw.get("timezone", "UTC"))
    return [
        Hour(
            time=datetime.fromisoformat(t).replace(tzinfo=tz),
            **{f: float(hourly[f][i]) for f in HOURLY_FIELDS},
        )
        for i, t in enumerate(times)
    ]


def fetch(city: City, days: int) -> list[Hour]:
    return parse(fetch_raw(city, days), days)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch the hourly forecast.")
    parser.add_argument("--save-sample", action="store_true", help="save the raw response to data/samples/")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    config = load_config()
    try:
        raw = fetch_raw(config.city, config.days)
        hours = parse(raw, config.days)
    except FetchError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    if args.save_sample:
        name = f"{config.city.name.lower()}_{hours[0].time.date().isoformat()}.json"
        path = PROJECT_ROOT / "data" / "samples" / name
        path.write_text(json.dumps(raw, indent=1), encoding="utf-8")
        print(f"Saved {path}")
    print(f"{len(hours)} hours for {config.city.name}, {hours[0].time:%Y-%m-%d %H:%M} to {hours[-1].time:%Y-%m-%d %H:%M}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
