"""Load config.toml."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from datetime import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "config.toml"


@dataclass(frozen=True)
class City:
    name: str
    latitude: float
    longitude: float
    timezone: str


@dataclass(frozen=True)
class Scoring:
    morning_until: time = time(13, 0)
    morning_weight: float = 1.25


@dataclass(frozen=True)
class Confidence:
    high_max_difference: float = 10
    medium_max_difference: float = 20
    high_max_days_ahead: int = 3


@dataclass(frozen=True)
class Config:
    city: City
    days: int
    models: tuple[str, ...]
    scoring: Scoring = field(default_factory=Scoring)
    confidence: Confidence = field(default_factory=Confidence)

    @property
    def primary_model(self) -> str:
        return self.models[0]


def load_config(path: Path = DEFAULT_CONFIG) -> Config:
    with open(path, "rb") as f:
        raw = tomllib.load(f)
    forecast = raw["forecast"]
    models = tuple(forecast["models"])
    if len(models) < 2:
        raise ValueError("config.toml: [forecast] models needs at least two models to compare.")
    scoring = raw.get("scoring", {})
    return Config(
        city=City(**raw["city"]),
        days=int(forecast["days"]),
        models=models,
        scoring=Scoring(
            morning_until=time.fromisoformat(scoring.get("morning_until", "13:00")),
            morning_weight=float(scoring.get("morning_weight", 1.25)),
        ),
        confidence=Confidence(**raw.get("confidence", {})),
    )
