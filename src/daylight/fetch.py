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
from datetime import date, datetime, timedelta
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
# Fields some models leave empty. ECMWF and ICON return no visibility at all.
OPTIONAL_FIELDS = (
    "visibility",           # m, instant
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
    visibility: float | None = None


def build_url(city: City, days: int, models: tuple[str, ...] = (), start: date | None = None) -> str:
    """Without `start` the forecast begins today; with it, it covers `days` days from `start`."""
    query = {
        "latitude": city.latitude,
        "longitude": city.longitude,
        "hourly": ",".join(HOURLY_FIELDS + OPTIONAL_FIELDS),
        "timezone": city.timezone,
    }
    if start:
        query["start_date"] = start.isoformat()
        query["end_date"] = (start + timedelta(days=days - 1)).isoformat()
    else:
        query["forecast_days"] = days
    if models:
        query["models"] = ",".join(models)
    return f"{API_URL}?{urllib.parse.urlencode(query)}"


def _http_get(url: str, timeout: float) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def fetch_raw(
    city: City,
    days: int,
    models: tuple[str, ...] = (),
    start: date | None = None,
    *,
    get: Callable[[str, float], bytes] = _http_get,
    pause: float = RETRY_PAUSE_SECONDS,
) -> dict:
    """Return the decoded JSON response, retrying network and server errors."""
    return get_json(build_url(city, days, models, start), "Open-Meteo", "the forecast", get=get, pause=pause)


def get_json(
    url: str,
    service: str,
    what: str,
    *,
    get: Callable[[str, float], bytes] = _http_get,
    pause: float = RETRY_PAUSE_SECONDS,
) -> dict:
    """GET a JSON document: time out after TIMEOUT_SECONDS, retry network errors, time-outs
    and HTTP 5xx or 429 up to RETRIES times, and raise FetchError if it still fails."""
    last_error = "unknown error"
    for attempt in range(1 + RETRIES):
        if attempt:
            time.sleep(pause)
        try:
            body = get(url, TIMEOUT_SECONDS)
        except urllib.error.HTTPError as e:
            reason = _error_reason(e)
            if 400 <= e.code < 500 and e.code != 429:
                raise FetchError(f"{service} rejected the request (HTTP {e.code}): {reason}") from e
            last_error = f"HTTP {e.code}: {reason}"
            continue
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as e:
            last_error = str(getattr(e, "reason", e))
            continue
        try:
            return json.loads(body)
        except json.JSONDecodeError as e:
            last_error = f"response was not valid JSON ({e})"
    raise FetchError(f"Could not fetch {what} after {1 + RETRIES} attempts: {last_error}")


def _error_reason(e: urllib.error.HTTPError) -> str:
    try:
        return json.loads(e.read()).get("reason", e.reason)
    except Exception:
        return str(e.reason)


def _key(hourly: dict, field: str, model: str | None) -> str:
    """Field name in the response. With several models, Open-Meteo appends the model id;
    with one model, or none, it does not."""
    if model and f"{field}_{model}" in hourly:
        return f"{field}_{model}"
    return field


def parse(raw: dict, days: int, model: str | None = None, allow_gaps: bool = False) -> list[Hour]:
    """Turn a response into hourly rows, or raise FetchError if anything is missing.

    `model` picks one model's fields from a multi-model response. With `allow_gaps`,
    hours with an empty value are left out instead (ICON, for example, ends about 7.5
    days ahead), and only a model with no complete hour at all is an error.
    """
    hourly = raw.get("hourly")
    if not isinstance(hourly, dict) or "time" not in hourly:
        raise FetchError("The response has no hourly data.")
    keys = {f: _key(hourly, f, model) for f in HOURLY_FIELDS + OPTIONAL_FIELDS}
    missing = [keys[f] for f in HOURLY_FIELDS if keys[f] not in hourly]
    if missing:
        raise FetchError(f"The response is missing hourly fields: {', '.join(missing)}")

    expected = days * 24
    times = hourly["time"]
    if len(times) != expected:
        raise FetchError(f"Expected {expected} hours, got {len(times)}.")
    for field in HOURLY_FIELDS:
        key = keys[field]
        values = hourly[key]
        if len(values) != expected:
            raise FetchError(f"Field {key} has {len(values)} values, expected {expected}.")
        gaps = [times[i] for i, v in enumerate(values) if v is None]
        if gaps and not allow_gaps:
            raise FetchError(
                f"Field {key} has no value for {len(gaps)} hours (first: {gaps[0]})."
            )
    optional = {}
    for field in OPTIONAL_FIELDS:
        values = hourly.get(keys[field])
        optional[field] = values if values and len(values) == expected else [None] * expected

    tz = ZoneInfo(raw.get("timezone", "UTC"))
    hours = [
        Hour(
            time=datetime.fromisoformat(t).replace(tzinfo=tz),
            **{f: float(hourly[keys[f]][i]) for f in HOURLY_FIELDS},
            **{f: None if optional[f][i] is None else float(optional[f][i]) for f in OPTIONAL_FIELDS},
        )
        for i, t in enumerate(times)
        if all(hourly[keys[f]][i] is not None for f in HOURLY_FIELDS)
    ]
    if not hours:
        raise FetchError(f"No complete hour for model {model or 'best_match'}.")
    return hours


def parse_models(raw: dict, days: int, models: tuple[str, ...]) -> tuple[dict[str, list[Hour]], list[str]]:
    """Parse every model in a multi-model response.

    The first model is the primary one: if its data is incomplete, FetchError is raised.
    The other models may have gaps: they are compared only on the hours they cover. A
    model with no usable data at all is left out, and a warning says so.
    """
    result: dict[str, list[Hour]] = {}
    warnings: list[str] = []
    for i, model in enumerate(models):
        try:
            result[model] = parse(raw, days, model, allow_gaps=i > 0)
        except FetchError as e:
            if i == 0:
                raise FetchError(f"Primary model {model}: {e}") from e
            warnings.append(f"Left out model {model} for the confidence check: {e}")
    return result, warnings


def fetch_models(
    city: City, days: int, models: tuple[str, ...], start: date | None = None
) -> tuple[dict, dict[str, list[Hour]], list[str]]:
    """Fetch all models in one request. Returns the raw response, the parsed hours per
    model, and warnings about models that were left out."""
    raw = fetch_raw(city, days, models, start)
    parsed, warnings = parse_models(raw, days, models)
    return raw, parsed, warnings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch the hourly forecast.")
    parser.add_argument("--save-sample", action="store_true", help="save the raw response to data/samples/")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    config = load_config()
    try:
        raw, per_model, warnings = fetch_models(config.city, config.days, config.models)
    except FetchError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    for w in warnings:
        print(f"Warning: {w}", file=sys.stderr)
    hours = per_model[config.primary_model]

    if args.save_sample:
        name = f"{config.city.slug}_{hours[0].time.date().isoformat()}_models.json"
        path = PROJECT_ROOT / "data" / "samples" / name
        path.write_text(json.dumps(raw, indent=1), encoding="utf-8")
        print(f"Saved {path}")
    print(f"{len(hours)} hours for {config.city.name}, {hours[0].time:%Y-%m-%d %H:%M} to "
          f"{hours[-1].time:%Y-%m-%d %H:%M}, models: {', '.join(per_model)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
