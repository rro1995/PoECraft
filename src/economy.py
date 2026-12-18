"""poe.ninja PoE 1 economy client with dynamic league discovery, 15-min TTL cache, and retry/backoff."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

from src.config import MIN_CACHE_TTL_SECONDS, AppConfig, load_config

INDEX_STATE_URL = "https://poe.ninja/poe1/api/data/index-state"
EXCHANGE_OVERVIEW_URL = "https://poe.ninja/poe1/api/economy/exchange/current/overview"
STASH_CURRENCY_URL = "https://poe.ninja/poe1/api/economy/stash/current/currency/overview"
LEGACY_CURRENCY_URL = "https://poe.ninja/api/data/currencyoverview"
LEGACY_ITEM_URL = "https://poe.ninja/api/data/itemoverview"

REQUIRED_MANUAL_PRICE_ITEMS: tuple[str, ...] = (
    "Divine Orb",
    "Orb of Alteration",
    "Orb of Augmentation",
    "Regal Orb",
    "Exalted Orb",
    "Orb of Annulment",
    "Fracturing Orb",
    "Veiled Orb",
    "Eldritch Chaos Orb",
    "Eldritch Exalted Orb",
    "Eldritch Orb of Annulment",
    "Hollow Fossil",
    "Primitive Chaotic Resonator",
    "Essence of Insanity",
)


class EconomyUnavailableError(RuntimeError):
    """Raised when poe.ninja cannot be reached and no fresh cache is available."""

    def __init__(self, message: str, required_items: tuple[str, ...] = REQUIRED_MANUAL_PRICE_ITEMS) -> None:
        super().__init__(message)
        self.required_items = required_items


@dataclass(frozen=True)
class PriceEntry:
    name: str
    chaos_value: float
    source: str
    fetched_at: str

    def as_fraction(self) -> Fraction:
        return Fraction(str(round(self.chaos_value, 4)))


@dataclass(frozen=True)
class EconomySnapshot:
    league: str
    fetched_at: str
    source: str
    divine_chaos: float
    prices: dict[str, PriceEntry]

    def get_chaos(self, item_name: str) -> Fraction | None:
        if item_name.lower() == "chaos orb":
            return Fraction(1, 1)
        entry = self.prices.get(item_name)
        if entry is None:
            low = item_name.lower()
            for key, val in self.prices.items():
                if key.lower() == low:
                    entry = val
                    break
        return entry.as_fraction() if entry is not None else None

    def get_entry(self, item_name: str) -> PriceEntry | None:
        if item_name.lower() == "chaos orb":
            return PriceEntry("Chaos Orb", 1.0, self.source, self.fetched_at)
        entry = self.prices.get(item_name)
        if entry is not None:
            return entry
        low = item_name.lower()
        for key, val in self.prices.items():
            if key.lower() == low:
                return val
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "league": self.league,
            "fetched_at": self.fetched_at,
            "source": self.source,
            "divine_chaos": self.divine_chaos,
            "prices": {k: asdict(v) for k, v in self.prices.items()},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EconomySnapshot:
        prices = {
            name: PriceEntry(
                name=str(entry["name"]),
                chaos_value=float(entry["chaos_value"]),
                source=str(entry["source"]),
                fetched_at=str(entry["fetched_at"]),
            )
            for name, entry in (data.get("prices") or {}).items()
        }
        return cls(
            league=str(data["league"]),
            fetched_at=str(data["fetched_at"]),
            source=str(data["source"]),
            divine_chaos=float(data["divine_chaos"]),
            prices=prices,
        )


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _http_get_json(
    url: str,
    *,
    timeout: float,
    user_agent: str,
    max_retries: int,
    backoff_seconds: float,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Perform a single HTTP GET returning JSON, with exponential backoff on 429 and 5xx."""
    last_error: Exception | None = None
    for attempt in range(max(1, max_retries)):
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": user_agent,
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8")
                parsed: dict[str, Any] = json.loads(raw)
                return parsed
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code in {429, 500, 502, 503, 504} and attempt + 1 < max_retries:
                delay = backoff_seconds * (2**attempt)
                sleep_fn(delay)
                continue
            raise
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_error = exc
            if attempt + 1 < max_retries:
                delay = backoff_seconds * (2**attempt)
                sleep_fn(delay)
                continue
            raise
    assert last_error is not None
    raise last_error


def _parse_exchange_payload(payload: dict[str, Any], source: str, fetched_at: str) -> dict[str, PriceEntry]:
    id_to_name = {str(item["id"]): str(item["name"]) for item in (payload.get("items") or []) if "id" in item and "name" in item}
    out: dict[str, PriceEntry] = {}
    for line in payload.get("lines") or []:
        item_id = str(line.get("id", ""))
        name = id_to_name.get(item_id)
        val = line.get("primaryValue")
        if name and isinstance(val, (int, float)) and val > 0:
            out[name] = PriceEntry(name=name, chaos_value=float(val), source=source, fetched_at=fetched_at)
    return out


def _parse_legacy_payload(payload: dict[str, Any], source: str, fetched_at: str) -> dict[str, PriceEntry]:
    out: dict[str, PriceEntry] = {}
    for line in payload.get("lines") or []:
        name = line.get("currencyTypeName") or line.get("name")
        val = line.get("chaosEquivalent") or line.get("chaosValue")
        if name and isinstance(val, (int, float)) and val > 0:
            out[str(name)] = PriceEntry(name=str(name), chaos_value=float(val), source=source, fetched_at=fetched_at)
    return out


class EconomyClient:
    """Fetches and caches PoE 1 economy prices from poe.ninja."""

    def __init__(
        self,
        config: AppConfig | None = None,
        *,
        fetcher: Callable[[str], dict[str, Any]] | None = None,
    ) -> None:
        self.config = config or load_config()
        self.ttl_seconds = max(MIN_CACHE_TTL_SECONDS, self.config.cache_ttl_seconds)
        self.cache_dir = self.config.cache_dir
        self._fetcher = fetcher or self._default_fetch

    def _default_fetch(self, url: str) -> dict[str, Any]:
        return _http_get_json(
            url,
            timeout=self.config.http_timeout_seconds,
            user_agent=self.config.user_agent,
            max_retries=self.config.max_retries,
            backoff_seconds=self.config.retry_backoff_seconds,
        )

    def _cache_path(self, key: str) -> Path:
        safe = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in key.lower())
        return self.cache_dir / f"{safe}.json"

    def _read_cache(self, key: str) -> dict[str, Any] | None:
        path = self._cache_path(key)
        if not path.exists():
            return None
        age = time.time() - path.stat().st_mtime
        if age >= self.ttl_seconds:
            return None
        with path.open("r", encoding="utf-8") as fh:
            data: dict[str, Any] = json.load(fh)
            return data

    def _write_cache(self, key: str, payload: dict[str, Any]) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        path = self._cache_path(key)
        with path.open("w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)

    def discover_current_league(self) -> str:
        """Discover active softcore trade league dynamically from poe.ninja (never hardcoded)."""
        if self.config.league:
            return self.config.league

        cached = self._read_cache("index_state")
        if cached and cached.get("league"):
            return str(cached["league"])

        try:
            state = self._fetcher(INDEX_STATE_URL)
            leagues = state.get("economyLeagues") or []
            if not leagues:
                raise EconomyUnavailableError("poe.ninja index-state returned no active economy leagues.")
            league_name = str(leagues[0]["name"])
            self._write_cache("index_state", {"league": league_name, "fetched_at": _now_iso()})
            return league_name
        except EconomyUnavailableError:
            raise
        except Exception as exc:
            raise EconomyUnavailableError(
                f"Falha ao descobrir a liga atual no poe.ninja ({exc}). Informe os preços manualmente."
            ) from exc

    def _fetch_category(self, league: str, category: str, fetched_at: str) -> dict[str, PriceEntry]:
        q_league = urllib.parse.quote(league)
        q_type = urllib.parse.quote(category)

        # Primary: poe.ninja current exchange overview
        primary_url = f"{EXCHANGE_OVERVIEW_URL}?league={q_league}&type={q_type}"
        try:
            payload = self._fetcher(primary_url)
            parsed = _parse_exchange_payload(payload, f"poe.ninja/exchange/{category}", fetched_at)
            if parsed:
                return parsed
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError, RuntimeError):
            # Fall through to stash/legacy endpoints below
            parsed = {}

        # Fallback 1: stash currency overview (for Currency)
        if category == "Currency":
            for fallback_url in (
                f"{STASH_CURRENCY_URL}?league={q_league}&type=Currency",
                f"{LEGACY_CURRENCY_URL}?league={q_league}&type=Currency",
            ):
                try:
                    payload = self._fetcher(fallback_url)
                    parsed = _parse_legacy_payload(payload, f"poe.ninja/{category}", fetched_at)
                    if parsed:
                        return parsed
                except (urllib.error.URLError, TimeoutError, ValueError, KeyError, RuntimeError):
                    continue
        else:
            fallback_url = f"{LEGACY_ITEM_URL}?league={q_league}&type={q_type}"
            try:
                payload = self._fetcher(fallback_url)
                parsed = _parse_legacy_payload(payload, f"poe.ninja/{category}", fetched_at)
                if parsed:
                    return parsed
            except (urllib.error.URLError, TimeoutError, ValueError, KeyError, RuntimeError):
                return {}

        return {}

    def get_snapshot(self, league: str | None = None) -> EconomySnapshot:
        """Return cached or freshly fetched economy snapshot for Currency, Essence, Fossil, Resonator."""
        active_league = league or self.discover_current_league()
        cache_key = f"economy_{active_league}"
        cached = self._read_cache(cache_key)
        if cached:
            return EconomySnapshot.from_dict(cached)

        fetched_at = _now_iso()
        merged: dict[str, PriceEntry] = {
            "Chaos Orb": PriceEntry("Chaos Orb", 1.0, "base_unit", fetched_at)
        }

        for category in ("Currency", "Essence", "Fossil", "Resonator"):
            entries = self._fetch_category(active_league, category, fetched_at)
            merged.update(entries)

        divine_entry = merged.get("Divine Orb")
        if divine_entry is None or divine_entry.chaos_value <= 0:
            raise EconomyUnavailableError(
                f"Não foi possível obter os preços da liga '{active_league}' no poe.ninja. "
                "Informe os preços manualmente para continuar."
            )

        snapshot = EconomySnapshot(
            league=active_league,
            fetched_at=fetched_at,
            source=f"poe.ninja ({active_league})",
            divine_chaos=divine_entry.chaos_value,
            prices=merged,
        )
        self._write_cache(cache_key, snapshot.to_dict())
        return snapshot


def build_manual_snapshot(league: str, chaos_prices: dict[str, float]) -> EconomySnapshot:
    """Create an EconomySnapshot from user-provided Chaos prices (fallback when offline)."""
    fetched_at = _now_iso()
    if "Divine Orb" not in chaos_prices or chaos_prices["Divine Orb"] <= 0:
        raise ValueError("É obrigatório informar o preço de 'Divine Orb' em Chaos.")
    entries: dict[str, PriceEntry] = {
        "Chaos Orb": PriceEntry("Chaos Orb", 1.0, "manual_user_input", fetched_at)
    }
    for name, val in chaos_prices.items():
        if val <= 0:
            raise ValueError(f"Preço inválido para {name}: {val}")
        entries[name] = PriceEntry(name=name, chaos_value=float(val), source="manual_user_input", fetched_at=fetched_at)
    return EconomySnapshot(
        league=league,
        fetched_at=fetched_at,
        source="manual_user_input",
        divine_chaos=float(chaos_prices["Divine Orb"]),
        prices=entries,
    )
