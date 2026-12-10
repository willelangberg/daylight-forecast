"""Fetch the forecast, score it, print the message and save it to output/.

    python -m daylight.main                 # English
    python -m daylight.main --lang sv       # Swedish
    python -m daylight.main --sample data/samples/stockholm_2026-12-10_models.json
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .config import DEFAULT_CONFIG, PROJECT_ROOT, load_config
from .fetch import FetchError, fetch_models, parse_models
from .message import LANGUAGES, MAX_WORDS, compose, word_count
from .score import forecast_days

OUTPUT_DIR = PROJECT_ROOT / "output"


def run(
    lang: str = "en",
    sample: Path | None = None,
    config_path: Path = DEFAULT_CONFIG,
    output_dir: Path = OUTPUT_DIR,
    now: datetime | None = None,
) -> tuple[str, Path]:
    """Build the message and save it. Returns the text and the file it was saved to."""
    config = load_config(config_path)
    city = config.city
    if sample:
        raw = json.loads(sample.read_text(encoding="utf-8"))
        per_model, warnings = parse_models(raw, len(raw["hourly"]["time"]) // 24, config.models)
    else:
        now = now or datetime.now(ZoneInfo(city.timezone))
        _, per_model, warnings = fetch_models(city, config.days, config.models)
    for w in warnings:
        print(f"Warning: {w}", file=sys.stderr)

    days = forecast_days(per_model, config.primary_model, city, config.scoring, config.confidence, now)
    text = compose(days, city, lang)
    if word_count(text) > MAX_WORDS:
        print(f"Warning: the message has {word_count(text)} words (limit {MAX_WORDS}).", file=sys.stderr)

    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / f"{days[0].date.isoformat()}_{city.name.lower()}_{lang}.md"
    path.write_text(text, encoding="utf-8")
    return text, path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lang", choices=LANGUAGES, default="en", help="message language (default: en)")
    parser.add_argument("--sample", type=Path, help="use a saved multi-model response instead of fetching")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    try:
        text, path = run(args.lang, args.sample)
    except FetchError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    print(text)
    print(f"Saved {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
