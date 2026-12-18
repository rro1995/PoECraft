"""External configuration loader (JSON file + environment variable overrides)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_CONFIG_PATH = Path("config/poecraft.json")
MIN_CACHE_TTL_SECONDS = 900  # 15 minutes minimum per poe.ninja refresh cadence


@dataclass(frozen=True)
class DatasetMetadata:
    source: str
    poe_patch: str
    imported_at: str


@dataclass(frozen=True)
class AppConfig:
    league: str | None
    http_timeout_seconds: float
    cache_ttl_seconds: int
    max_retries: int
    retry_backoff_seconds: float
    user_agent: str
    cache_dir: Path
    sessions_dir: Path
    schemas_dir: Path
    dataset_metadata: DatasetMetadata
    monte_carlo_trials: int
    monte_carlo_seed: int


def load_config(config_path: Path | str | None = None) -> AppConfig:
    """Load configuration from JSON file with environment variable overrides."""
    path = Path(config_path or os.environ.get("POECRAFT_CONFIG", str(DEFAULT_CONFIG_PATH)))
    raw: dict[str, Any] = {}
    if path.exists():
        with path.open("r", encoding="utf-8") as fh:
            raw = json.load(fh)

    league_env = os.environ.get("POECRAFT_LEAGUE")
    league = league_env.strip() if league_env and league_env.strip() else raw.get("league")

    ttl_raw = int(os.environ.get("POECRAFT_CACHE_TTL", str(raw.get("cache_ttl_seconds", MIN_CACHE_TTL_SECONDS))))
    cache_ttl_seconds = max(MIN_CACHE_TTL_SECONDS, ttl_raw)

    timeout = float(os.environ.get("POECRAFT_TIMEOUT", str(raw.get("http_timeout_seconds", 12))))
    max_retries = int(os.environ.get("POECRAFT_MAX_RETRIES", str(raw.get("max_retries", 3))))
    backoff = float(os.environ.get("POECRAFT_RETRY_BACKOFF", str(raw.get("retry_backoff_seconds", 1.5))))
    user_agent = os.environ.get(
        "POECRAFT_USER_AGENT",
        str(raw.get("user_agent", "PoECraftPlanner/1.0 (https://github.com/rro1995/PoECraft)")),
    )

    cache_dir = Path(os.environ.get("POECRAFT_CACHE_DIR", str(raw.get("cache_dir", "data/cache"))))
    sessions_dir = Path(os.environ.get("POECRAFT_SESSIONS_DIR", str(raw.get("sessions_dir", "data/sessions"))))
    schemas_dir = Path(os.environ.get("POECRAFT_SCHEMAS_DIR", str(raw.get("schemas_dir", "schemas"))))

    ds_raw = raw.get("dataset_metadata") or {}
    dataset_metadata = DatasetMetadata(
        source=str(ds_raw.get("source", "repoe-fork/repoe-fork.github.io")),
        poe_patch=str(ds_raw.get("poe_patch", "3.30.0.6")),
        imported_at=str(ds_raw.get("imported_at", "2026-12-18")),
    )

    mc_trials = int(os.environ.get("POECRAFT_MC_TRIALS", str(raw.get("monte_carlo_trials", 4000))))
    mc_seed = int(os.environ.get("POECRAFT_MC_SEED", str(raw.get("monte_carlo_seed", 33042))))

    return AppConfig(
        league=str(league) if league else None,
        http_timeout_seconds=timeout,
        cache_ttl_seconds=cache_ttl_seconds,
        max_retries=max_retries,
        retry_backoff_seconds=backoff,
        user_agent=user_agent,
        cache_dir=cache_dir,
        sessions_dir=sessions_dir,
        schemas_dir=schemas_dir,
        dataset_metadata=dataset_metadata,
        monte_carlo_trials=mc_trials,
        monte_carlo_seed=mc_seed,
    )
