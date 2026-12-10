import copy
import json
import urllib.error
from pathlib import Path

import pytest

from daylight.config import City
from daylight.fetch import HOURLY_FIELDS, FetchError, fetch_raw, parse

SAMPLE = Path(__file__).resolve().parents[1] / "data" / "samples" / "stockholm_2026-12-10.json"
CITY = City("Stockholm", 59.33, 18.07, "Europe/Stockholm")


@pytest.fixture
def raw():
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def test_parse_sample_gives_seven_local_days(raw):
    hours = parse(raw, 7)
    assert len(hours) == 168
    assert hours[0].time.isoformat() == "2026-12-10T00:00:00+01:00"
    assert hours[-1].time.isoformat() == "2026-12-16T23:00:00+01:00"
    assert all(0 <= h.cloud_cover <= 100 for h in hours)
    assert all(h.shortwave_radiation >= 0 for h in hours)


def test_missing_field_is_an_error(raw):
    del raw["hourly"]["cloud_cover_low"]
    with pytest.raises(FetchError, match="cloud_cover_low"):
        parse(raw, 7)


def test_null_values_are_an_error(raw):
    raw["hourly"]["shortwave_radiation"][30] = None
    with pytest.raises(FetchError, match="shortwave_radiation has no value for 1 hours"):
        parse(raw, 7)


def test_too_few_hours_is_an_error(raw):
    short = copy.deepcopy(raw)
    for key in ["time", *HOURLY_FIELDS]:
        short["hourly"][key] = short["hourly"][key][:100]
    with pytest.raises(FetchError, match="Expected 168 hours, got 100"):
        parse(short, 7)


def test_no_hourly_block_is_an_error():
    with pytest.raises(FetchError, match="no hourly data"):
        parse({"latitude": 59.3}, 7)


def test_retries_twice_then_gives_up():
    calls = []

    def failing_get(url, timeout):
        calls.append(timeout)
        raise TimeoutError("timed out")

    with pytest.raises(FetchError, match="after 3 attempts: timed out"):
        fetch_raw(CITY, 7, get=failing_get, pause=0)
    assert calls == [20, 20, 20]


def test_recovers_on_retry(raw):
    attempts = iter([urllib.error.URLError("network down"), json.dumps(raw).encode()])

    def flaky_get(url, timeout):
        result = next(attempts)
        if isinstance(result, Exception):
            raise result
        return result

    assert fetch_raw(CITY, 7, get=flaky_get, pause=0) == raw


def test_bad_request_is_not_retried():
    calls = []

    def bad_request(url, timeout):
        calls.append(url)
        raise urllib.error.HTTPError(url, 400, "Bad Request", {}, None)

    with pytest.raises(FetchError, match="HTTP 400"):
        fetch_raw(CITY, 7, get=bad_request, pause=0)
    assert len(calls) == 1
