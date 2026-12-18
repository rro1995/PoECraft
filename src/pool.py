"""Dynamic mod pool calculator respecting item_class limits, tags, ilvl, and influences."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from src.catalog import Catalog

INFLUENCE_REPOE_TAGS: dict[str, tuple[str, ...]] = {
    "shaper": ("shaper",),
    "elder": ("elder",),
    "crusader": ("crusader",),
    "redeemer": ("eyrie", "redeemer"),
    "hunter": ("basilisk", "hunter"),
    "warlord": ("adjudicator", "warlord"),
}


def build_effective_tags(base_tags: list[str], influences: list[str]) -> set[str]:
    tags = set(base_tags)
    tags.add("default")
    for inf in influences:
        key = inf.lower().strip()
        suffixes = INFLUENCE_REPOE_TAGS.get(key)
        if not suffixes:
            continue
        for suffix in suffixes:
            tags.add(suffix)
            for bt in base_tags:
                if bt != "default":
                    tags.add(f"{bt}_{suffix}")
    return tags


def compute_spawn_weight(spawn_weights: list[dict[str, Any]], effective_tags: set[str]) -> int:
    """PoE 1 spawn weight rule: first matching tag wins."""
    for sw in spawn_weights:
        tag = sw.get("tag")
        if tag in effective_tags or tag == "default":
            return int(sw.get("weight", 0))
    return 0


def compute_mod_pool(
    catalog: Catalog,
    *,
    item_class: str,
    base_name: str | None = None,
    tags: list[str] | None = None,
    item_level: int = 86,
    influences: list[str] | None = None,
    prefixes: Sequence[dict[str, Any] | str] | None = None,
    suffixes: Sequence[dict[str, Any] | str] | None = None,
    allowed_sources: list[str] | None = None,
) -> dict[str, Any]:
    """Compute available prefix and suffix pools for any craftable item_class."""
    resolved_class = catalog.resolve_item_class(item_class)
    if not resolved_class:
        raise KeyError(f"Unknown item_class: {item_class}")

    meta = catalog.get_class_meta(resolved_class)
    max_prefixes = int(meta["max_prefixes"])
    max_suffixes = int(meta["max_suffixes"])
    supports_influences = bool(meta.get("supports_influences", False))

    resolved_base: dict[str, Any] | None = None
    if base_name:
        found = catalog.find_base(base_name, item_class=resolved_class)
        if found:
            resolved_base = found[1]
    if resolved_base is None:
        class_bases = catalog.get_bases(resolved_class)
        if class_bases:
            resolved_base = class_bases[0]

    base_tags = list(tags) if tags is not None else list((resolved_base or {}).get("tags", ["default"]))
    active_influences = [inf.lower() for inf in (influences or [])] if supports_influences else []
    effective_tags = build_effective_tags(base_tags, active_influences)

    existing_prefixes = list(prefixes or [])
    existing_suffixes = list(suffixes or [])

    used_groups: set[str] = set()
    for mod in existing_prefixes + existing_suffixes:
        if isinstance(mod, str):
            used_groups.add(mod)
        elif isinstance(mod, dict):
            if mod.get("group"):
                used_groups.add(str(mod["group"]))
            for g in mod.get("groups") or []:
                used_groups.add(str(g))

    open_prefixes = max(0, max_prefixes - len(existing_prefixes))
    open_suffixes = max(0, max_suffixes - len(existing_suffixes))

    source_filter = {s.lower() for s in allowed_sources} if allowed_sources else None
    mod_catalog = catalog.get_mods(resolved_class)

    def _filter_side(groups_list: list[dict[str, Any]], open_slots: int) -> tuple[list[dict[str, Any]], int]:
        if open_slots <= 0:
            return [], 0

        eligible_groups: list[dict[str, Any]] = []
        total_weight = 0

        for group_obj in groups_list:
            group_name = str(group_obj["group"])
            if group_name in used_groups:
                continue

            source = str(group_obj.get("source", "natural")).lower()
            if source_filter is not None and source not in source_filter:
                continue

            group_inf = group_obj.get("influence")
            if group_inf and group_inf not in active_influences:
                continue

            eligible_tiers: list[dict[str, Any]] = []
            group_weight = 0

            for tier in group_obj.get("tiers", []):
                req_lvl = int(tier.get("required_level", 1))
                if req_lvl > item_level:
                    continue

                if source == "essence":
                    weight = max(1, compute_spawn_weight(tier.get("spawn_weights") or [], effective_tags))
                else:
                    weight = compute_spawn_weight(tier.get("spawn_weights") or [], effective_tags)
                    if weight <= 0:
                        continue

                tier_copy = {
                    "tier": tier["tier"],
                    "id": tier["id"],
                    "name": tier["name"],
                    "required_level": req_lvl,
                    "source": source,
                    "influence": group_inf,
                    "weight": weight,
                    "text_template": tier.get("text_template", ""),
                    "text_pattern": tier.get("text_pattern", ""),
                    "stats": tier.get("stats", []),
                }
                eligible_tiers.append(tier_copy)
                group_weight += weight

            if eligible_tiers:
                total_weight += group_weight
                eligible_groups.append(
                    {
                        "group": group_name,
                        "affix": group_obj["affix"],
                        "source": source,
                        "influence": group_inf,
                        "total_weight": group_weight,
                        "tiers": eligible_tiers,
                    }
                )

        for grp in eligible_groups:
            grp["chance_pct"] = round((grp["total_weight"] / total_weight) * 100.0, 2) if total_weight > 0 else 0.0
            for tier in grp["tiers"]:
                tier["chance_pct"] = round((tier["weight"] / total_weight) * 100.0, 2) if total_weight > 0 else 0.0

        eligible_groups.sort(key=lambda g: (-g["total_weight"], g["group"]))
        return eligible_groups, total_weight

    avail_prefixes, prefix_total_weight = _filter_side(mod_catalog.get("prefixes", []), open_prefixes)
    avail_suffixes, suffix_total_weight = _filter_side(mod_catalog.get("suffixes", []), open_suffixes)

    return {
        "item_class": resolved_class,
        "base_name": (resolved_base or {}).get("name", base_name or resolved_class),
        "item_level": item_level,
        "influences": active_influences,
        "supports_influences": supports_influences,
        "max_prefixes": max_prefixes,
        "max_suffixes": max_suffixes,
        "prefix_count": len(existing_prefixes),
        "suffix_count": len(existing_suffixes),
        "open_prefixes": open_prefixes,
        "open_suffixes": open_suffixes,
        "prefix_total_weight": prefix_total_weight,
        "suffix_total_weight": suffix_total_weight,
        "available_prefixes": avail_prefixes,
        "available_suffixes": avail_suffixes,
    }
