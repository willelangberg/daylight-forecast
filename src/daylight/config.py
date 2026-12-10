"""Load config.toml."""

from __future__ import annotations

import tomllib
import unicodedata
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
    smhi_station: int | None = None

    @property
    def slug(self) -> str:
        """File-name form of the name: lower case ASCII (Göteborg -> goteborg)."""
        ascii_name = unicodedata.normalize("NFKD", self.name).encode("ascii", "ignore").decode()
        return ascii_name.lower().replace(" ", "-")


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
class Verification:
    leads: tuple[int, ...] = (1, 3, 7)
    top_hours: int = 3


@dataclass(frozen=True)
class Config:
    cities: tuple[City, ...]
    days: int
    models: tuple[str, ...]
    scoring: Scoring = field(default_factory=Scoring)
    confidence: Confidence = field(default_factory=Confidence)
    verification: Verification = field(default_factory=Verification)

    @property
    def city(self) -> City:
        """The default city: the first one in the config."""
        return self.cities[0]

    @property
    def primary_model(self) -> str:
        return self.models[0]

    def city_named(self, name: str) -> City:
        for c in self.cities:
            if name.casefold() in (c.name.casefold(), c.slug):
                return c
        raise ValueError(f"No city {name!r} in the config; choose from {', '.join(c.name for c in self.cities)}.")


def load_config(path: Path = DEFAULT_CONFIG) -> Config:
    with open(path, "rb") as f:
        raw = tomllib.load(f)
    forecast = raw["forecast"]
    models = tuple(forecast["models"])
    if len(models) < 2:
        raise ValueError("config.toml: [forecast] models needs at least two models to compare.")
    cities = tuple(City(**c) for c in raw["cities"])
    if not cities:
        raise ValueError("config.toml: add at least one [[cities]] block.")
    scoring = raw.get("scoring", {})
    verification = raw.get("verification", {})
    return Config(
        cities=cities,
        days=int(forecast["days"]),
        models=models,
        scoring=Scoring(
            morning_until=time.fromisoformat(scoring.get("morning_until", "13:00")),
            morning_weight=float(scoring.get("morning_weight", 1.25)),
        ),
        confidence=Confidence(**raw.get("confidence", {})),
        verification=Verification(
            leads=tuple(verification.get("leads", (1, 3, 7))),
            top_hours=int(verification.get("top_hours", 3)),
        ),
    )
