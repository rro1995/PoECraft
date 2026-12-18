"""Persistent local history store for AI crafting guides (stdlib only).

Saves every generated AI crafting guide to a JSON file so players can review
previously crafted items instantly without making new API calls.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DEFAULT_HISTORY_PATH = Path("data") / "ai_history.json"
MAX_HISTORY_ENTRIES = 100


def compute_item_fingerprint(item_state: dict[str, Any], target_mod_ids: list[str] | None = None) -> str:
    """Compute a stable SHA-256 short fingerprint identifying an item + target mods."""
    item_class = str(item_state.get("item_class") or "").strip().lower()
    base_name = str(item_state.get("base_name") or "").strip().lower()
    item_level = item_state.get("item_level")
    max_req_level = item_state.get("max_req_level")
    influences = sorted(str(inf).strip().lower() for inf in (item_state.get("influences") or []) if inf)

    mod_ids = list(target_mod_ids or [])
    if not mod_ids:
        for mod in list(item_state.get("prefixes") or []) + list(item_state.get("suffixes") or []):
            mid = mod.get("id") or mod.get("group") or mod.get("text")
            if mid:
                mod_ids.append(str(mid))
    sorted_mods = sorted(str(m).strip().lower() for m in mod_ids if m)

    canonical = json.dumps(
        {
            "item_class": item_class,
            "base_name": base_name,
            "item_level": item_level,
            "max_req_level": max_req_level,
            "influences": influences,
            "mods": sorted_mods,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def _extract_mod_summary(item_state: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for mod in list(item_state.get("prefixes") or []) + list(item_state.get("suffixes") or []):
        label = mod.get("text") or mod.get("text_template") or mod.get("group") or mod.get("id")
        if label:
            out.append(str(label))
    return out


class AIHistoryStore:
    """Thread-safe-enough atomic JSON store for AI crafting guide history."""

    def __init__(self, path: Path | str = DEFAULT_HISTORY_PATH, *, max_entries: int = MAX_HISTORY_ENTRIES) -> None:
        self.path = Path(path)
        self.max_entries = max(1, int(max_entries))

    def _read_all(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        if isinstance(raw, list):
            return [e for e in raw if isinstance(e, dict)]
        if isinstance(raw, dict) and isinstance(raw.get("entries"), list):
            return [e for e in raw["entries"] if isinstance(e, dict)]
        return []

    def _write_all(self, entries: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_suffix(".tmp")
        payload = {"version": 1, "entries": entries[: self.max_entries]}
        tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp_path.replace(self.path)

    def list_entries(self) -> list[dict[str, Any]]:
        """Return saved history entries sorted newest first."""
        return self._read_all()

    def get_entry(self, entry_id: str) -> dict[str, Any] | None:
        for entry in self._read_all():
            if entry.get("id") == entry_id:
                return entry
        return None

    def find_by_fingerprint(self, fingerprint: str) -> dict[str, Any] | None:
        for entry in self._read_all():
            if entry.get("fingerprint") == fingerprint:
                return entry
        return None

    def save_entry(
        self,
        *,
        item_state: dict[str, Any],
        target_mod_ids: list[str],
        provider: str,
        model: str,
        guide: str,
        prompt_chars: int = 0,
    ) -> dict[str, Any]:
        """Persist a generated AI guide to history and return the saved record."""
        entries = self._read_all()
        fingerprint = compute_item_fingerprint(item_state, target_mod_ids)
        base_name = str(item_state.get("base_name") or item_state.get("item_class") or "Item")
        raw_name = str(item_state.get("name") or "").strip()
        item_title = f"{raw_name} ({base_name})" if raw_name and raw_name.lower() != base_name.lower() else base_name

        record: dict[str, Any] = {
            "id": uuid.uuid4().hex[:12],
            "fingerprint": fingerprint,
            "created_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "item_title": item_title,
            "item_class": str(item_state.get("item_class") or "Unknown"),
            "base_name": base_name,
            "item_level": item_state.get("item_level"),
            "provider": provider,
            "model": model,
            "prompt_chars": int(prompt_chars),
            "target_mod_ids": list(target_mod_ids),
            "mod_summary": _extract_mod_summary(item_state),
            "item_state": item_state,
            "guide": guide,
        }

        # Keep latest guide for same fingerprint+provider+model at top without duplicates
        filtered = [
            e
            for e in entries
            if not (
                e.get("fingerprint") == fingerprint
                and e.get("provider") == provider
                and e.get("model") == model
            )
        ]
        updated = [record, *filtered][: self.max_entries]
        self._write_all(updated)
        return record

    def delete_entry(self, entry_id: str) -> bool:
        entries = self._read_all()
        remaining = [e for e in entries if e.get("id") != entry_id]
        if len(remaining) == len(entries):
            return False
        self._write_all(remaining)
        return True

    def clear(self) -> int:
        entries = self._read_all()
        count = len(entries)
        self._write_all([])
        return count
