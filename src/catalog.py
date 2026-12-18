"""Dynamic catalog loader for schemas/catalog_index.json, bases.json, and mods/*.json."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")

# Plural/display aliases from PoE Ctrl+C "Item Class:" -> canonical RePoE item_class
_ITEM_CLASS_ALIASES: dict[str, str] = {
    "onehandswords": "One Hand Sword",
    "thrustingonehandswords": "Thrusting One Hand Sword",
    "twohandswords": "Two Hand Sword",
    "onehandaxes": "One Hand Axe",
    "twohandaxes": "Two Hand Axe",
    "onehandmaces": "One Hand Mace",
    "twohandmaces": "Two Hand Mace",
    "sceptres": "Sceptre",
    "daggers": "Dagger",
    "runedaggers": "Rune Dagger",
    "claws": "Claw",
    "wands": "Wand",
    "bows": "Bow",
    "staves": "Staff",
    "warstaves": "Warstaff",
    "helmets": "Helmet",
    "bodyarmours": "Body Armour",
    "gloves": "Gloves",
    "boots": "Boots",
    "shields": "Shield",
    "quivers": "Quiver",
    "rings": "Ring",
    "amulets": "Amulet",
    "belts": "Belt",
    "jewels": "Jewel",
    "abyssjewels": "AbyssJewel",
    "clusterjewels": "ClusterJewel",
    "lifeflasks": "LifeFlask",
    "manaflasks": "ManaFlask",
    "hybridflasks": "HybridFlask",
    "utilityflasks": "UtilityFlask",
    "criticalutilityflasks": "UtilityFlaskCritical",
    "tinctures": "Tincture",
}


def _norm_key(value: str) -> str:
    return _NON_ALNUM_RE.sub("", value.lower())


class Catalog:
    """Dynamically loads all item classes, bases, and mod catalogs from schemas/."""

    def __init__(self, schemas_dir: Path | str = Path("schemas")) -> None:
        self.schemas_dir = Path(schemas_dir)
        self._index: dict[str, Any] = self._load_json(self.schemas_dir / "catalog_index.json")
        self._bases: dict[str, Any] = self._load_json(self.schemas_dir / "bases.json")
        self._mods_cache: dict[str, dict[str, Any]] = {}

        self._class_lookup: dict[str, str] = {}
        self._base_lookup: dict[str, tuple[str, dict[str, Any]]] = {}
        self._bases_sorted_desc: list[tuple[str, str, dict[str, Any]]] = []

        for item_class, meta in self._index.get("classes", {}).items():
            self._class_lookup[_norm_key(item_class)] = item_class
            slug = meta.get("slug")
            if slug:
                self._class_lookup[_norm_key(str(slug))] = item_class

        for item_class, cls_data in self._bases.get("classes", {}).items():
            for base in cls_data.get("bases", []):
                name = str(base["name"])
                self._base_lookup[name.lower()] = (item_class, base)
                self._bases_sorted_desc.append((name, item_class, base))

        # Longest base names first for reliable substring matching on Magic items
        self._bases_sorted_desc.sort(key=lambda t: len(t[0]), reverse=True)

    @staticmethod
    def _load_json(path: Path) -> dict[str, Any]:
        if not path.exists():
            raise FileNotFoundError(f"Schema file not found: {path}")
        with path.open("r", encoding="utf-8") as fh:
            data: dict[str, Any] = json.load(fh)
            return data

    @property
    def index(self) -> dict[str, Any]:
        return self._index

    @property
    def bases_data(self) -> dict[str, Any]:
        return self._bases

    def list_classes(self) -> list[dict[str, Any]]:
        return list(self._index.get("classes", {}).values())

    def resolve_item_class(self, raw_class: str | None) -> str | None:
        if not raw_class:
            return None
        if raw_class in self._index.get("classes", {}):
            return raw_class
        norm = _norm_key(raw_class)
        if norm in self._class_lookup:
            return self._class_lookup[norm]
        alias = _ITEM_CLASS_ALIASES.get(norm)
        if alias and alias in self._index.get("classes", {}):
            return alias
        # Try stripping trailing plural 's'
        if norm.endswith("s") and norm[:-1] in self._class_lookup:
            return self._class_lookup[norm[:-1]]
        return None

    def get_class_meta(self, item_class: str) -> dict[str, Any]:
        resolved = self.resolve_item_class(item_class)
        if not resolved:
            raise KeyError(f"Unknown item_class: {item_class}")
        meta: dict[str, Any] = self._index["classes"][resolved]
        return meta

    def get_class_limits(self, item_class: str) -> tuple[int, int]:
        meta = self.get_class_meta(item_class)
        return int(meta["max_prefixes"]), int(meta["max_suffixes"])

    def get_bases(self, item_class: str) -> list[dict[str, Any]]:
        resolved = self.resolve_item_class(item_class)
        if not resolved:
            raise KeyError(f"Unknown item_class: {item_class}")
        return list(self._bases.get("classes", {}).get(resolved, {}).get("bases", []))

    def find_base(self, name: str, item_class: str | None = None) -> tuple[str, dict[str, Any]] | None:
        cleaned = name.strip()
        if not cleaned:
            return None
        resolved_class = self.resolve_item_class(item_class) if item_class else None

        # 1. Exact match
        exact = self._base_lookup.get(cleaned.lower())
        if exact and (resolved_class is None or exact[0] == resolved_class):
            return exact

        # 2. Substring match (handles Magic items like "Experimenter's Quicksilver Flask of the Cheetah")
        lower_cleaned = cleaned.lower()
        for base_name, b_class, base_obj in self._bases_sorted_desc:
            if resolved_class is not None and b_class != resolved_class:
                continue
            if base_name.lower() in lower_cleaned:
                return b_class, base_obj

        return None

    def get_mods(self, item_class: str) -> dict[str, Any]:
        resolved = self.resolve_item_class(item_class)
        if not resolved:
            raise KeyError(f"Unknown item_class: {item_class}")
        if resolved not in self._mods_cache:
            meta = self._index["classes"][resolved]
            slug = meta["slug"]
            mod_path = self.schemas_dir / "mods" / f"{slug}.json"
            self._mods_cache[resolved] = self._load_json(mod_path)
        return self._mods_cache[resolved]
