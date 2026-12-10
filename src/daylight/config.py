"""Load config.toml."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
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
class Config:
    city: City
    days: int


def load_config(path: Path = DEFAULT_CONFIG) -> Config:
    with open(path, "rb") as f:
        raw = tomllib.load(f)
    return Config(city=City(**raw["city"]), days=int(raw["forecast"]["days"]))
