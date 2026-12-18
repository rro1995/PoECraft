#!/usr/bin/env python3
"""Import all craftable Path of Exile 1 items and mods from a local RePoE export.

Uses Python 3.11+ standard library only.
Reads:
  - <input_dir>/base_items.json
  - <input_dir>/mods.json
  - <input_dir>/stat_translations.json

Writes:
  - <output_dir>/catalog_index.json
  - <output_dir>/bases.json
  - <output_dir>/mods/<item_class_slug>.json
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1


@dataclass(frozen=True)
class ClassSpec:
    item_class: str
    slug: str
    category: str
    max_prefixes: int
    max_suffixes: int
    natural_domains: frozenset[str]
    supports_influences: bool


CRAFTABLE_CLASSES: dict[str, ClassSpec] = {
    # Weapons (3P / 3S)
    "One Hand Sword": ClassSpec("One Hand Sword", "one_hand_sword", "weapon", 3, 3, frozenset({"item"}), True),
    "Thrusting One Hand Sword": ClassSpec("Thrusting One Hand Sword", "thrusting_one_hand_sword", "weapon", 3, 3, frozenset({"item"}), True),
    "Two Hand Sword": ClassSpec("Two Hand Sword", "two_hand_sword", "weapon", 3, 3, frozenset({"item"}), True),
    "One Hand Axe": ClassSpec("One Hand Axe", "one_hand_axe", "weapon", 3, 3, frozenset({"item"}), True),
    "Two Hand Axe": ClassSpec("Two Hand Axe", "two_hand_axe", "weapon", 3, 3, frozenset({"item"}), True),
    "One Hand Mace": ClassSpec("One Hand Mace", "one_hand_mace", "weapon", 3, 3, frozenset({"item"}), True),
    "Two Hand Mace": ClassSpec("Two Hand Mace", "two_hand_mace", "weapon", 3, 3, frozenset({"item"}), True),
    "Sceptre": ClassSpec("Sceptre", "sceptre", "weapon", 3, 3, frozenset({"item"}), True),
    "Dagger": ClassSpec("Dagger", "dagger", "weapon", 3, 3, frozenset({"item"}), True),
    "Rune Dagger": ClassSpec("Rune Dagger", "rune_dagger", "weapon", 3, 3, frozenset({"item"}), True),
    "Claw": ClassSpec("Claw", "claw", "weapon", 3, 3, frozenset({"item"}), True),
    "Wand": ClassSpec("Wand", "wand", "weapon", 3, 3, frozenset({"item"}), True),
    "Bow": ClassSpec("Bow", "bow", "weapon", 3, 3, frozenset({"item"}), True),
    "Staff": ClassSpec("Staff", "staff", "weapon", 3, 3, frozenset({"item"}), True),
    "Warstaff": ClassSpec("Warstaff", "warstaff", "weapon", 3, 3, frozenset({"item"}), True),
    # Armours & Off-hands (3P / 3S)
    "Helmet": ClassSpec("Helmet", "helmet", "armour", 3, 3, frozenset({"item"}), True),
    "Body Armour": ClassSpec("Body Armour", "body_armour", "armour", 3, 3, frozenset({"item"}), True),
    "Gloves": ClassSpec("Gloves", "gloves", "armour", 3, 3, frozenset({"item"}), True),
    "Boots": ClassSpec("Boots", "boots", "armour", 3, 3, frozenset({"item"}), True),
    "Shield": ClassSpec("Shield", "shield", "armour", 3, 3, frozenset({"item"}), True),
    "Quiver": ClassSpec("Quiver", "quiver", "armour", 3, 3, frozenset({"item"}), True),
    # Accessories (3P / 3S)
    "Ring": ClassSpec("Ring", "ring", "accessory", 3, 3, frozenset({"item"}), True),
    "Amulet": ClassSpec("Amulet", "amulet", "accessory", 3, 3, frozenset({"item"}), True),
    "Belt": ClassSpec("Belt", "belt", "accessory", 3, 3, frozenset({"item"}), True),
    # Jewels (2P / 2S)
    "Jewel": ClassSpec("Jewel", "jewel", "jewel", 2, 2, frozenset({"jewel", "affliction_jewel", "item"}), False),
    "AbyssJewel": ClassSpec("AbyssJewel", "abyss_jewel", "jewel", 2, 2, frozenset({"abyss_jewel"}), False),
    "ClusterJewel": ClassSpec("ClusterJewel", "cluster_jewel", "jewel", 2, 2, frozenset({"affliction_jewel", "jewel", "item"}), False),
    # Flasks & Tinctures (1P / 1S)
    "LifeFlask": ClassSpec("LifeFlask", "life_flask", "flask", 1, 1, frozenset({"flask"}), False),
    "ManaFlask": ClassSpec("ManaFlask", "mana_flask", "flask", 1, 1, frozenset({"flask"}), False),
    "HybridFlask": ClassSpec("HybridFlask", "hybrid_flask", "flask", 1, 1, frozenset({"flask"}), False),
    "UtilityFlask": ClassSpec("UtilityFlask", "utility_flask", "flask", 1, 1, frozenset({"flask"}), False),
    "UtilityFlaskCritical": ClassSpec("UtilityFlaskCritical", "utility_flask_critical", "flask", 1, 1, frozenset({"flask"}), False),
    "Tincture": ClassSpec("Tincture", "tincture", "flask", 1, 1, frozenset({"tincture", "flask"}), False),
}

EXCLUDED_ITEM_CLASSES: frozenset[str] = frozenset(
    {
        "Map",
        "MapFragment",
        "MiscMapItem",
        "Currency",
        "StackableCurrency",
        "DivinationCard",
        "Active Skill Gem",
        "Support Skill Gem",
        "QuestItem",
        "HideoutDoodad",
        "Microtransaction",
        "LabyrinthItem",
        "LabyrinthTrinket",
        "LabyrinthMapItem",
        "Incubator",
        "IncubatorStackable",
        "HeistContract",
        "HeistBlueprint",
        "HeistEquipmentWeapon",
        "HeistEquipmentTool",
        "HeistEquipmentUtility",
        "HeistEquipmentReward",
        "HeistObjective",
        "Trinket",
        "ExpeditionLogbook",
        "Relic",
        "SanctumSpecialRelic",
        "SentinelDrone",
        "MemoryLine",
        "NecropolisPack",
        "Gold",
        "Omen",
        "Tattoo",
        "AtlasUpgradeItem",
        "VaultKey",
        "Leaguestone",
        "PantheonSoul",
        "UniqueFragment",
        "MetamorphosisDNA",
        "IncursionItem",
        "Breachstone",
        "InstanceLocalItem",
        "ItemisedCorpse",
        "ItemisedSanctum",
        "Unarmed",
    }
)

EXCLUDED_MOD_DOMAINS: frozenset[str] = frozenset(
    {
        "affliction_charm",
        "area",
        "atlas",
        "atlas_relic",
        "brequel_graft",
        "chest",
        "crucible_map",
        "crucible_remnant",
        "deepwater_chart",
        "delve_area",
        "ducat_crafted",
        "expedition_relic",
        "harvest_tree",
        "heist_area",
        "heist_npc",
        "heist_objective",
        "heist_trinket",
        "leaguestone",
        "map_device",
        "map_relic",
        "memory_lines",
        "mercenary",
        "misc",
        "monster",
        "necropolis_monster",
        "primordial_altar",
        "sanctum_relic",
        "sentinel",
        "synthesis_a",
        "synthesis_bonus",
        "synthesis_globals",
        "templar_relic",
        "uber_blight_map",
        "undefined",
        "unique",
        "watchstone",
    }
)

CRAFTING_DOMAINS: dict[str, str] = {
    "crafted": "bench",
    "veiled": "veiled",
    "unveiled": "veiled",
    "delve": "fossil",
    "harvest": "harvest",
}

# RePoE internal influence tag suffixes -> canonical influence name
INFLUENCE_TAG_ALIASES: dict[str, str] = {
    "shaper": "shaper",
    "elder": "elder",
    "crusader": "crusader",
    "redeemer": "redeemer",
    "eyrie": "redeemer",
    "hunter": "hunter",
    "basilisk": "hunter",
    "warlord": "warlord",
    "adjudicator": "warlord",
}

CANONICAL_TO_REPOE_INFLUENCE_TAGS: dict[str, tuple[str, ...]] = {
    "shaper": ("shaper",),
    "elder": ("elder",),
    "crusader": ("crusader",),
    "redeemer": ("eyrie", "redeemer"),
    "hunter": ("basilisk", "hunter"),
    "warlord": ("adjudicator", "warlord"),
}

_PLACEHOLDER_RE = re.compile(r"\{(\d+)\}")


def _extract_influence_from_tag(tag: str) -> str | None:
    if tag in INFLUENCE_TAG_ALIASES:
        return INFLUENCE_TAG_ALIASES[tag]
    for suffix, canonical in INFLUENCE_TAG_ALIASES.items():
        if tag.endswith(f"_{suffix}"):
            return canonical
    return None


def _build_influence_tags(base_tags: set[str], influence: str) -> set[str]:
    result = set(base_tags)
    suffixes = CANONICAL_TO_REPOE_INFLUENCE_TAGS[influence]
    for suffix in suffixes:
        result.add(suffix)
        for tag in base_tags:
            if tag != "default":
                result.add(f"{tag}_{suffix}")
    return result


def evaluate_spawn_weight(spawn_weights: list[dict[str, Any]], tags: set[str]) -> int:
    """PoE 1 spawn weight evaluation: first matching tag wins."""
    for entry in spawn_weights:
        tag = entry.get("tag")
        if tag in tags or tag == "default":
            return int(entry.get("weight", 0))
    return 0


def _apply_index_handlers(value: float, handlers: list[str]) -> float:
    result = float(value)
    for handler in handlers:
        if handler == "negate":
            result = -result
        elif handler == "divide_by_one_hundred":
            result = result / 100.0
        elif handler == "divide_by_ten_0dp":
            result = round(result / 10.0)
        elif handler == "divide_by_ten_1dp" or handler == "divide_by_ten_1dp_if_required":
            result = round(result / 10.0, 1)
        elif handler == "per_minute_to_per_second":
            result = round(result / 60.0, 1)
        elif handler == "per_minute_to_per_second_0dp":
            result = round(result / 60.0)
        elif handler == "per_minute_to_per_second_1dp":
            result = round(result / 60.0, 1)
        elif handler == "per_minute_to_per_second_2dp":
            result = round(result / 60.0, 2)
        elif handler == "milliseconds_to_seconds":
            result = round(result / 1000.0, 2)
        elif handler == "milliseconds_to_seconds_1dp":
            result = round(result / 1000.0, 1)
        elif handler == "milliseconds_to_seconds_2dp":
            result = round(result / 1000.0, 2)
        elif handler == "deciseconds_to_seconds":
            result = round(result / 10.0, 1)
        elif handler == "60%_of_value":
            result = result * 0.6
        elif handler == "30%_of_value":
            result = result * 0.3
        elif handler == "times_twenty":
            result = result * 20.0
        elif handler == "multiply_by_four":
            result = result * 4.0
    return result


def _format_number(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _condition_matches(condition: dict[str, Any], stat_min: float, stat_max: float) -> bool:
    if not condition:
        return True
    cond_min = condition.get("min")
    cond_max = condition.get("max")
    negated = bool(condition.get("negated"))
    low = min(stat_min, stat_max)
    high = max(stat_min, stat_max)
    matched = True
    if cond_min is not None and high < cond_min:
        matched = False
    if cond_max is not None and low > cond_max:
        matched = False
    return (not matched) if negated else matched


class StatTranslator:
    """Translates RePoE mod stats into display templates and regex text_patterns."""

    def __init__(self, translations: list[dict[str, Any]]) -> None:
        self._by_ids: dict[tuple[str, ...], list[dict[str, Any]]] = defaultdict(list)
        self._by_id_set: dict[frozenset[str], list[dict[str, Any]]] = defaultdict(list)
        self._by_single_id: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for entry in translations:
            ids = tuple(entry.get("ids") or ())
            if not ids:
                continue
            self._by_ids[ids].append(entry)
            self._by_id_set[frozenset(ids)].append(entry)
            for sid in ids:
                self._by_single_id[sid].append(entry)

    def _find_best_entry(self, remaining: list[str]) -> dict[str, Any] | None:
        remaining_set = set(remaining)
        # 1. Prefer exact multi-stat match on prefix of remaining
        for size in range(min(4, len(remaining)), 0, -1):
            candidate_ids = tuple(remaining[:size])
            entries = self._by_ids.get(candidate_ids) or self._by_id_set.get(frozenset(candidate_ids))
            if entries:
                return entries[0]

        # 2. Match entries containing remaining[0] where extra ids in entry["ids"] default to 0
        head = remaining[0]
        candidates = self._by_single_id.get(head)
        if not candidates:
            return None
        # Prefer entry that covers the most remaining stats, with fewest extra absent stats
        best = min(
            candidates,
            key=lambda e: (
                -len(remaining_set.intersection(e.get("ids") or ())),
                len(e.get("ids") or ()),
            ),
        )
        return best

    def _select_english_variant(
        self, entry: dict[str, Any], ordered_stats: list[dict[str, Any]]
    ) -> dict[str, Any] | None:
        variants = entry.get("English") or []
        if not variants:
            return None
        for variant in variants:
            conditions = variant.get("condition") or []
            if len(conditions) != len(ordered_stats):
                if not conditions:
                    return variant
                continue
            if all(
                _condition_matches(
                    cond or {},
                    float(stat.get("min", 0)),
                    float(stat.get("max", 0)),
                )
                for cond, stat in zip(conditions, ordered_stats)
            ):
                return variant
        return variants[0]

    def _render_variant(
        self, variant: dict[str, Any], ordered_stats: list[dict[str, Any]], capture_offset: int
    ) -> tuple[str, str, int]:
        raw_string = str(variant.get("string", ""))
        formats = variant.get("format") or ["#"] * len(ordered_stats)
        index_handlers = variant.get("index_handlers") or [[] for _ in ordered_stats]

        template_parts: list[str] = []
        pattern_parts: list[str] = []
        last_end = 0
        capture_idx = capture_offset

        for match in _PLACEHOLDER_RE.finditer(raw_string):
            literal = raw_string[last_end : match.start()]
            if literal:
                template_parts.append(literal)
                pattern_parts.append(re.escape(literal))

            slot = int(match.group(1))
            fmt = formats[slot] if slot < len(formats) else "#"
            handlers = index_handlers[slot] if slot < len(index_handlers) else []
            stat = ordered_stats[slot] if slot < len(ordered_stats) else {"min": 0, "max": 0}

            if fmt == "ignore":
                last_end = match.end()
                continue

            v_min = _apply_index_handlers(float(stat.get("min", 0)), handlers)
            v_max = _apply_index_handlers(float(stat.get("max", 0)), handlers)
            low_s = _format_number(min(v_min, v_max))
            high_s = _format_number(max(v_min, v_max))
            range_str = low_s if low_s == high_s else f"({low_s}-{high_s})"

            if fmt == "+#":
                template_parts.append(f"+{range_str}")
                pattern_parts.append(rf"\+?(?P<v{capture_idx}>[+-]?\d+(?:\.\d+)?)")
            elif fmt == "+#%":
                template_parts.append(f"+{range_str}%")
                pattern_parts.append(rf"\+?(?P<v{capture_idx}>[+-]?\d+(?:\.\d+)?)%")
            elif fmt == "#%":
                template_parts.append(f"{range_str}%")
                pattern_parts.append(rf"(?P<v{capture_idx}>[+-]?\d+(?:\.\d+)?)%")
            else:
                prefix, _, suffix = fmt.partition("#")
                template_parts.append(f"{prefix}{range_str}{suffix}")
                pattern_parts.append(
                    f"{re.escape(prefix)}(?P<v{capture_idx}>[+-]?\\d+(?:\\.\\d+)?){re.escape(suffix)}"
                )
            capture_idx += 1
            last_end = match.end()

        tail = raw_string[last_end:]
        if tail:
            template_parts.append(tail)
            pattern_parts.append(re.escape(tail))

        template = "".join(template_parts).strip()
        pattern = "".join(pattern_parts).strip()
        return template, pattern, capture_idx

    def translate_mod_stats(self, stats: list[dict[str, Any]]) -> tuple[str, str, list[str]]:
        """Return (text_template, text_pattern, line_patterns) for a mod's stats."""
        if not stats:
            return "", "", []

        stat_by_id = {str(s["id"]): s for s in stats if "id" in s}
        remaining = [str(s["id"]) for s in stats if "id" in s]
        templates: list[str] = []
        line_patterns: list[str] = []
        capture_idx = 0

        while remaining:
            matched_entry = self._find_best_entry(remaining)
            if matched_entry is not None:
                entry_ids = tuple(matched_entry["ids"])
                # Missing stats in a multi-stat translation entry default to 0 in PoE/RePoE
                ordered_stats = [
                    stat_by_id.get(sid, {"id": sid, "min": 0, "max": 0})
                    for sid in entry_ids
                ]
                variant = self._select_english_variant(matched_entry, ordered_stats)
                if variant is not None:
                    tmpl, pat, capture_idx = self._render_variant(variant, ordered_stats, capture_idx)
                    if tmpl:
                        templates.append(tmpl)
                    if pat:
                        line_patterns.append(f"^{pat}$")
                consumed = set(entry_ids)
                remaining = [sid for sid in remaining if sid not in consumed]
            else:
                sid = remaining.pop(0)
                st = stat_by_id[sid]
                low_s = _format_number(float(st.get("min", 0)))
                high_s = _format_number(float(st.get("max", 0)))
                range_s = low_s if low_s == high_s else f"({low_s}-{high_s})"
                label = sid.replace("_", " ")
                templates.append(f"{label}: {range_s}")
                line_patterns.append(
                    rf"^{re.escape(label)}:\s*(?P<v{capture_idx}>[+-]?\d+(?:\.\d+)?)$"
                )
                capture_idx += 1

        text_template = "\n".join(templates)
        if len(line_patterns) == 1:
            text_pattern = line_patterns[0]
        elif line_patterns:
            inner = r"\n".join(p.removeprefix("^").removesuffix("$") for p in line_patterns)
            text_pattern = f"^{inner}$"
        else:
            text_pattern = ""

        if text_pattern:
            re.compile(text_pattern)
        return text_template, text_pattern, line_patterns


def _is_excluded_mod(mod_id: str, mod: dict[str, Any]) -> bool:
    gen_type = str(mod.get("generation_type", "")).lower()
    if gen_type not in {"prefix", "suffix"}:
        return True
    if mod.get("is_unique") is True:
        return True
    domain = str(mod.get("domain", "")).lower()
    if not domain or domain in EXCLUDED_MOD_DOMAINS:
        return True
    if "unique" in domain or mod_id.lower().startswith("unique"):
        return True
    return False


def _mod_groups(mod: dict[str, Any], mod_id: str) -> list[str]:
    groups = mod.get("groups")
    if isinstance(groups, list) and groups:
        return [str(g) for g in groups]
    group = mod.get("group")
    if isinstance(group, str) and group:
        return [group]
    return [mod_id]


def _classify_mod_source(
    mod_id: str,
    mod: dict[str, Any],
    matched_influence: str | None,
) -> str:
    domain = str(mod.get("domain", "")).lower()
    if mod.get("is_essence_only") is True or mod_id.startswith("Essence"):
        return "essence"
    if domain in CRAFTING_DOMAINS:
        return CRAFTING_DOMAINS[domain]
    if mod_id.startswith("Harvest") or any(
        str(sw.get("tag", "")).startswith("harvest") for sw in (mod.get("spawn_weights") or [])
    ):
        return "harvest"
    if matched_influence is not None:
        return "influence"
    return "natural"


def _mod_stat_power(mod: dict[str, Any]) -> float:
    stats = mod.get("stats") or []
    if not stats:
        return 0.0
    return max(max(abs(float(s.get("min", 0))), abs(float(s.get("max", 0)))) for s in stats)


def _match_mod_to_class(
    mod_id: str,
    mod: dict[str, Any],
    spec: ClassSpec,
    class_base_tag_sets: list[set[str]],
) -> tuple[bool, str | None]:
    """Check whether a mod can apply to at least one base of the given item_class.

    Returns (matches, matched_influence).
    """
    domain = str(mod.get("domain", "")).lower()
    is_essence = mod.get("is_essence_only") is True or mod_id.startswith("Essence")
    allowed_domains = set(spec.natural_domains)
    if spec.category in {"weapon", "armour", "accessory"}:
        allowed_domains.update(CRAFTING_DOMAINS.keys())
    elif spec.category == "jewel":
        allowed_domains.update({"delve", "harvest"})
    elif spec.category == "flask":
        allowed_domains.update({"crafted"})

    if domain not in allowed_domains and not is_essence:
        return False, None

    spawn_weights = mod.get("spawn_weights") or []
    if not spawn_weights:
        return False, None

    # 1. Check natural / crafting tag match against any base in this class
    for base_tags in class_base_tag_sets:
        if evaluate_spawn_weight(spawn_weights, base_tags) > 0:
            return True, None

    # 2. Essence-only mods sometimes carry weight 0 on all tags in RePoE; allow if non-default tag matches
    if is_essence and spec.category in {"weapon", "armour", "accessory"}:
        all_class_tags = set().union(*class_base_tag_sets)
        for sw in spawn_weights:
            tag = sw.get("tag")
            if tag and tag != "default" and tag in all_class_tags:
                return True, None

    # 3. Check influence tags (Shaper / Elder / Conquerors) for gear/weapons/accessories
    if spec.supports_influences and domain in spec.natural_domains:
        # Quick pre-filter: does spawn_weights mention any influence tag with weight > 0?
        candidate_influences: list[str] = []
        for sw in spawn_weights:
            if int(sw.get("weight", 0)) <= 0:
                continue
            inf = _extract_influence_from_tag(str(sw.get("tag", "")))
            if inf and inf not in candidate_influences:
                candidate_influences.append(inf)

        for inf in candidate_influences:
            for base_tags in class_base_tag_sets:
                inf_tags = _build_influence_tags(base_tags, inf)
                if evaluate_spawn_weight(spawn_weights, inf_tags) > 0:
                    return True, inf

    return False, None


def _load_essence_mod_map(input_dir: Path) -> dict[tuple[str, str], str]:
    """Map (item_class, mod_id) -> essence_name from optional RePoE essences.json."""
    essences_path = input_dir / "essences.json"
    if not essences_path.exists():
        return {}
    with essences_path.open("r", encoding="utf-8") as fh:
        raw_essences: dict[str, dict[str, Any]] = json.load(fh)
    mapping: dict[tuple[str, str], str] = {}
    for ess in raw_essences.values():
        ess_name = str(ess.get("name", ""))
        for item_class, mod_id in (ess.get("mods") or {}).items():
            if item_class and mod_id and ess_name:
                mapping[(str(item_class), str(mod_id))] = ess_name
    return mapping


def _load_bench_mod_map(input_dir: Path) -> dict[tuple[str, str], dict[str, int]]:
    """Map (item_class, mod_id) -> cost dict from optional RePoE crafting_bench_options.json."""
    bench_path = input_dir / "crafting_bench_options.json"
    if not bench_path.exists():
        return {}
    with bench_path.open("r", encoding="utf-8") as fh:
        raw_options: list[dict[str, Any]] = json.load(fh)
    mapping: dict[tuple[str, str], dict[str, int]] = {}
    for opt in raw_options:
        mod_id = (opt.get("actions") or {}).get("add_explicit_mod")
        if not mod_id:
            continue
        cost = {str(k): int(v) for k, v in (opt.get("cost") or {}).items()}
        for item_class in opt.get("item_classes") or []:
            mapping[(str(item_class), str(mod_id))] = cost
    return mapping


def import_repoe(input_dir: Path, output_dir: Path) -> dict[str, Any]:
    """Run the full RePoE import pipeline and write schemas to output_dir."""
    base_items_path = input_dir / "base_items.json"
    mods_path = input_dir / "mods.json"
    stat_translations_path = input_dir / "stat_translations.json"

    for required_file in (base_items_path, mods_path, stat_translations_path):
        if not required_file.exists():
            raise FileNotFoundError(f"Required RePoE file not found: {required_file}")

    with base_items_path.open("r", encoding="utf-8") as fh:
        raw_base_items: dict[str, dict[str, Any]] = json.load(fh)
    with mods_path.open("r", encoding="utf-8") as fh:
        raw_mods: dict[str, dict[str, Any]] = json.load(fh)
    with stat_translations_path.open("r", encoding="utf-8") as fh:
        raw_translations: list[dict[str, Any]] = json.load(fh)

    essence_mod_map = _load_essence_mod_map(input_dir)
    bench_mod_map = _load_bench_mod_map(input_dir)
    translator = StatTranslator(raw_translations)

    # 1. Filter valid craftable bases
    bases_by_class: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item_id, item in raw_base_items.items():
        if item.get("release_state") != "released":
            continue
        item_class = str(item.get("item_class", ""))
        if not item_class or item_class in EXCLUDED_ITEM_CLASSES:
            continue
        spec = CRAFTABLE_CLASSES.get(item_class)
        if spec is None:
            continue
        domain = str(item.get("domain", "")).lower()
        if domain in EXCLUDED_MOD_DOMAINS:
            continue

        tags = [str(t) for t in (item.get("tags") or [])]
        if "default" not in tags:
            tags.append("default")

        vis = item.get("visual_identity") or {}
        dds = str(vis.get("dds_file", ""))
        icon_art = dds.replace(".dds", ".png") if dds else ""

        bases_by_class[item_class].append(
            {
                "id": item_id,
                "name": str(item.get("name", item_id)),
                "item_class": item_class,
                "drop_level": int(item.get("drop_level", 1) or 1),
                "tags": tags,
                "max_prefixes": spec.max_prefixes,
                "max_suffixes": spec.max_suffixes,
                "icon_art": icon_art,
            }
        )

    for class_bases in bases_by_class.values():
        class_bases.sort(key=lambda b: (b["drop_level"], b["name"]))

    # 2. Pre-filter valid craftable mods (excluding uniques and map/area/monster domains)
    valid_mods: list[tuple[str, dict[str, Any]]] = []
    for mod_id, mod in raw_mods.items():
        if _is_excluded_mod(mod_id, mod):
            continue
        valid_mods.append((mod_id, mod))

    # 3. Build output directories
    mods_dir = output_dir / "mods"
    mods_dir.mkdir(parents=True, exist_ok=True)
    for old_file in mods_dir.glob("*.json"):
        old_file.unlink()

    bases_payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "placeholder": False,
        "classes": {},
    }
    catalog_index: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "placeholder": False,
        "bases_file": "schemas/bases.json",
        "classes": {},
    }

    # 4. Generate schemas/bases.json, schemas/mods/<slug>.json, and schemas/catalog_index.json
    for item_class in sorted(bases_by_class.keys()):
        spec = CRAFTABLE_CLASSES[item_class]
        class_bases = bases_by_class[item_class]
        class_base_tag_sets = [set(b["tags"]) for b in class_bases]

        bases_payload["classes"][item_class] = {
            "item_class": item_class,
            "slug": spec.slug,
            "category": spec.category,
            "max_prefixes": spec.max_prefixes,
            "max_suffixes": spec.max_suffixes,
            "supports_influences": spec.supports_influences,
            "bases": class_bases,
        }

        grouped_mods: dict[tuple[str, str, str, str | None], list[dict[str, Any]]] = defaultdict(list)

        for mod_id, mod in valid_mods:
            essence_name = essence_mod_map.get((item_class, mod_id))
            bench_cost = bench_mod_map.get((item_class, mod_id))

            natural_matches, matched_influence = _match_mod_to_class(
                mod_id, mod, spec, class_base_tag_sets
            )

            if bench_cost is not None and str(mod.get("domain", "")).lower() == "crafted":
                matches = True
                source = "bench"
                matched_influence = None
                is_essence_exclusive = False
            elif natural_matches:
                # Preserve natural/influence/fossil/veiled source even if an Essence can also grant the same mod!
                matches = True
                source = _classify_mod_source(mod_id, mod, matched_influence)
                is_essence_exclusive = bool(mod.get("is_essence_only", False))
            elif essence_name:
                # True Essence-exclusive mod (spawn_weights are all 0)
                matches = True
                source = "essence"
                matched_influence = None
                is_essence_exclusive = True
            else:
                matches = False
                source = "natural"
                is_essence_exclusive = False

            if not matches:
                continue

            affix = str(mod["generation_type"]).lower()
            groups = _mod_groups(mod, mod_id)
            primary_group = groups[0]
            stats = mod.get("stats") or []
            text_template, text_pattern, line_patterns = translator.translate_mod_stats(stats)

            entry = {
                "id": mod_id,
                "name": str(mod.get("name", mod_id)),
                "group": primary_group,
                "groups": groups,
                "affix": affix,
                "required_level": int(mod.get("required_level", 1) or 1),
                "domain": str(mod.get("domain", "item")),
                "source": source,
                "influence": matched_influence,
                "is_essence_only": is_essence_exclusive,
                "essence_name": essence_name,
                "placeholder": False,
                "spawn_weights": [
                    {"tag": str(sw["tag"]), "weight": int(sw.get("weight", 0))}
                    for sw in (mod.get("spawn_weights") or [])
                    if "tag" in sw
                ],
                "stats": [
                    {
                        "id": str(s["id"]),
                        "min": s.get("min", 0),
                        "max": s.get("max", 0),
                    }
                    for s in stats
                    if "id" in s
                ],
                "text_template": text_template,
                "text_pattern": text_pattern,
                "line_patterns": line_patterns,
                "_power": _mod_stat_power(mod),
            }
            grouped_mods[(affix, primary_group, source, matched_influence)].append(entry)

        prefixes: list[dict[str, Any]] = []
        suffixes: list[dict[str, Any]] = []

        for (affix, group, source, influence), items in sorted(
            grouped_mods.items(), key=lambda kv: (kv[0][0], kv[0][2], kv[0][3] or "", kv[0][1])
        ):
            # Sort descending: T1 = highest required_level / roll magnitude
            items.sort(key=lambda m: (-m["required_level"], -m["_power"], m["id"]))
            tiers: list[dict[str, Any]] = []
            for idx, item_mod in enumerate(items, start=1):
                tier_entry = {k: v for k, v in item_mod.items() if k != "_power"}
                tier_entry["tier"] = idx
                tiers.append(tier_entry)

            group_obj = {
                "group": group,
                "affix": affix,
                "source": source,
                "influence": influence,
                "placeholder": False,
                "tiers": tiers,
            }
            if affix == "prefix":
                prefixes.append(group_obj)
            else:
                suffixes.append(group_obj)

        mod_catalog = {
            "schema_version": SCHEMA_VERSION,
            "placeholder": False,
            "item_class": item_class,
            "slug": spec.slug,
            "category": spec.category,
            "max_prefixes": spec.max_prefixes,
            "max_suffixes": spec.max_suffixes,
            "supports_influences": spec.supports_influences,
            "prefixes": prefixes,
            "suffixes": suffixes,
        }

        mod_file_path = mods_dir / f"{spec.slug}.json"
        with mod_file_path.open("w", encoding="utf-8") as fh:
            json.dump(mod_catalog, fh, indent=2, ensure_ascii=False)

        catalog_index["classes"][item_class] = {
            "item_class": item_class,
            "slug": spec.slug,
            "category": spec.category,
            "max_prefixes": spec.max_prefixes,
            "max_suffixes": spec.max_suffixes,
            "supports_influences": spec.supports_influences,
            "base_count": len(class_bases),
            "prefix_groups": len(prefixes),
            "suffix_groups": len(suffixes),
            "mods_file": f"schemas/mods/{spec.slug}.json",
        }

    with (output_dir / "bases.json").open("w", encoding="utf-8") as fh:
        json.dump(bases_payload, fh, indent=2, ensure_ascii=False)

    with (output_dir / "catalog_index.json").open("w", encoding="utf-8") as fh:
        json.dump(catalog_index, fh, indent=2, ensure_ascii=False)

    return catalog_index


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Import all craftable Path of Exile 1 items/mods from local RePoE JSON files."
    )
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=Path("data/repoe"),
        help="Directory containing base_items.json, mods.json, stat_translations.json",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("schemas"),
        help="Output directory for catalog_index.json, bases.json, and mods/*.json",
    )
    args = parser.parse_args(argv)

    index = import_repoe(args.input_dir, args.output_dir)
    print(
        f"Imported {len(index['classes'])} craftable item classes into {args.output_dir}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
