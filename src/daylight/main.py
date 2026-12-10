"""Fetch the forecast, score it, print the message and save it to output/.

    python -m daylight.main                      # every city, English, Monday to Sunday
    python -m daylight.main --city Umeå --lang sv
    python -m daylight.main --lang en sv --email  # also email everyone in recipients.txt
    python -m daylight.main --start today         # seven days from today instead
    python -m daylight.main --sample data/samples/stockholm_2026-12-10_models.json

The week starts on the coming Monday: tomorrow when run on a Sunday, today when run
on a Monday.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .config import DEFAULT_CONFIG, PROJECT_ROOT, City, Config, load_config
from .fetch import FetchError, fetch_models, parse_models
from .mail import MailError, load_recipients, send
from .message import LANGUAGES, MAX_WORDS, compose, word_count
from .score import forecast_days

OUTPUT_DIR = PROJECT_ROOT / "output"


def week_start(today: date, mode: str = "monday") -> date:
    """First day of the forecast: today, or the coming Monday (today if it is Monday)."""
    if mode == "today":
        return today
    return today + timedelta(days=(7 - today.weekday()) % 7)


def run(
    lang: str = "en",
    sample: Path | None = None,
    config_path: Path = DEFAULT_CONFIG,
    output_dir: Path = OUTPUT_DIR,
    now: datetime | None = None,
    city: str | None = None,
    start: str = "monday",
) -> tuple[str, Path]:
    """Build one city's message in one language and save it. Returns the text and file."""
    config = load_config(config_path)
    messages = run_many([lang], [config.city_named(city) if city else config.city], config,
                        sample=sample, output_dir=output_dir, now=now, start=start)
    return next(iter(messages.values()))


def run_many(
    langs: list[str],
    cities: list[City],
    config: Config,
    *,
    sample: Path | None = None,
    output_dir: Path = OUTPUT_DIR,
    now: datetime | None = None,
    start: str = "monday",
) -> dict[tuple[str, str], tuple[str, Path]]:
    """Build and save every city and language. Keys are (city name, language)."""
    results = {}
    for city in cities:
        if sample:
            raw = json.loads(sample.read_text(encoding="utf-8"))
            per_model, warnings = parse_models(raw, len(raw["hourly"]["time"]) // 24, config.models)
            issued = None
        else:
            now = now or datetime.now(ZoneInfo(city.timezone))
            issued = now.date()
            _, per_model, warnings = fetch_models(
                city, config.days, config.models, week_start(issued, start)
            )
        for w in warnings:
            print(f"Warning ({city.name}): {w}", file=sys.stderr)

        days = forecast_days(per_model, config.primary_model, city, config.scoring,
                             config.confidence, now, issued)
        output_dir.mkdir(parents=True, exist_ok=True)
        for lang in langs:
            text = compose(days, city, lang)
            if word_count(text) > MAX_WORDS:
                print(f"Warning: the {city.name} message has {word_count(text)} words "
                      f"(limit {MAX_WORDS}).", file=sys.stderr)
            path = output_dir / f"{days[0].date.isoformat()}_{city.slug}_{lang}.md"
            path.write_text(text, encoding="utf-8")
            results[(city.name, lang)] = (text, path)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lang", nargs="+", choices=LANGUAGES, default=["en"], help="message languages (default: en)")
    parser.add_argument("--city", nargs="+", help="cities from config.toml (default: all)")
    parser.add_argument("--start", choices=["monday", "today"], default="monday",
                        help="first day: the coming Monday (default) or today")
    parser.add_argument("--email", action="store_true", help="email the messages to the recipients")
    parser.add_argument("--sample", type=Path, help="use a saved multi-model response instead of fetching")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    try:
        config = load_config()
        cities = [config.city_named(c) for c in args.city] if args.city else list(config.cities)
        langs = list(args.lang)
        recipients = []
        if args.email:
            recipients = load_recipients()
            for r in recipients:
                # Make sure every recipient's city and language is built.
                c = config.city_named(r.city) if r.city else config.city
                if r.lang not in LANGUAGES:
                    raise ValueError(f"Recipient {r.address}: unknown language {r.lang!r}.")
                if c not in cities:
                    cities.append(c)
                if r.lang not in langs:
                    langs.append(r.lang)
        results = run_many(langs, cities, config, sample=args.sample, start=args.start)
    except (FetchError, MailError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    for text, path in results.values():
        print(text)
        print(f"Saved {path}\n")

    if args.email:
        emails = []
        for r in recipients:
            c = config.city_named(r.city) if r.city else config.city
            emails.append((r.address, results[(c.name, r.lang)][0]))
        try:
            sent = send(emails)
        except MailError as e:
            print(f"Error: {e} The messages were saved but not emailed.", file=sys.stderr)
            return 1
        print(f"Emailed {sent} recipient{'s' if sent != 1 else ''}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
