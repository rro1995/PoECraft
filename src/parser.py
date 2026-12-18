"""Parser for Path of Exile 1 Ctrl+C item clipboard text.

Dynamically resolves item_class, base, max_prefixes/max_suffixes, and matches
mod lines using regex text_patterns from schemas/mods/<slug>.json.
"""

from __future__ import annotations

import re
from typing import Any

from src.catalog import Catalog


_SEPARATOR_RE = re.compile(r"^-{5,}$")
_ITEM_CLASS_RE = re.compile(r"^Item Class:\s*(.+)$", re.IGNORECASE)
_RARITY_RE = re.compile(r"^Rarity:\s*(.+)$", re.IGNORECASE)
_ILVL_RE = re.compile(r"^Item Level:\s*(\d+)$", re.IGNORECASE)
_MOD_TAG_RE = re.compile(r"\s*\((implicit|crafted|fractured|enchant|scourge)\)\s*$", re.IGNORECASE)

_INFLUENCE_LINES: dict[str, str] = {
    "shaper item": "shaper",
    "elder item": "elder",
    "crusader item": "crusader",
    "redeemer item": "redeemer",
    "hunter item": "hunter",
    "warlord item": "warlord",
}

_NON_MOD_PREFIXES = (
    "Item Class:",
    "Rarity:",
    "Quality:",
    "Physical Damage:",
    "Elemental Damage:",
    "Chaos Damage:",
    "Critical Strike Chance:",
    "Attacks per Second:",
    "Weapon Range:",
    "Armour:",
    "Evasion Rating:",
    "Energy Shield:",
    "Chance to Block:",
    "Requirements:",
    "Level:",
    "Str:",
    "Dex:",
    "Int:",
    "Sockets:",
    "Item Level:",
    "Lasts ",
    "Consumes ",
    "Currently has ",
    "Right click to drink",
    "Place into an allocated Jewel Socket",
    "Corrupted",
    "Unidentified",
    "Mirrored",
    "Synthesised Item",
    "Split",
    "Note:",
)


def _extract_values(match: re.Match[str]) -> list[float]:
    values: list[float] = []
    idx = 0
    groupdict = match.groupdict()
    while f"v{idx}" in groupdict:
        try:
            values.append(float(groupdict[f"v{idx}"]))
        except (TypeError, ValueError):
            pass
        idx += 1
    return values


def _values_fit_tier(values: list[float], tier: dict[str, Any]) -> bool:
    stats = tier.get("stats") or []
    if not values or not stats:
        return True
    for val, stat in zip(values, stats):
        low = min(float(stat.get("min", val)), float(stat.get("max", val)))
        high = max(float(stat.get("min", val)), float(stat.get("max", val)))
        if not (low - 1e-6 <= val <= high + 1e-6):
            return False
    return True


def _compile_class_patterns(mod_catalog: dict[str, Any]) -> list[tuple[re.Pattern[str], dict[str, Any], dict[str, Any]]]:
    compiled: list[tuple[re.Pattern[str], dict[str, Any], dict[str, Any]]] = []
    for affix_key in ("prefixes", "suffixes"):
        for group_obj in mod_catalog.get(affix_key, []):
            for tier in group_obj.get("tiers", []):
                pattern_str = tier.get("text_pattern")
                if not pattern_str:
                    continue
                try:
                    regex = re.compile(pattern_str, re.IGNORECASE)
                except re.error:
                    continue
                compiled.append((regex, group_obj, tier))
    return compiled


def parse_item_text(raw_text: str, catalog: Catalog) -> dict[str, Any]:
    """Parse PoE 1 Ctrl+C clipboard text into structured item data."""
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        raise ValueError("Empty item text.")

    sections: list[list[str]] = []
    current: list[str] = []
    for raw_line in normalized.split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        if _SEPARATOR_RE.match(line):
            if current:
                sections.append(current)
                current = []
        else:
            current.append(line)
    if current:
        sections.append(current)

    if not sections:
        raise ValueError("Could not parse item sections.")

    header = sections[0]
    raw_item_class: str | None = None
    rarity = "Rare"
    name_lines: list[str] = []

    for line in header:
        m_cls = _ITEM_CLASS_RE.match(line)
        if m_cls:
            raw_item_class = m_cls.group(1).strip()
            continue
        m_rar = _RARITY_RE.match(line)
        if m_rar:
            rarity = m_rar.group(1).strip()
            continue
        name_lines.append(line)

    item_level = 86
    influences: list[str] = []
    implicits: list[str] = []
    candidate_mod_lines: list[tuple[str, str | None]] = []

    for section in sections[1:]:
        for line in section:
            m_ilvl = _ILVL_RE.match(line)
            if m_ilvl:
                item_level = int(m_ilvl.group(1))
                continue
            low = line.lower()
            if low in _INFLUENCE_LINES:
                inf = _INFLUENCE_LINES[low]
                if inf not in influences:
                    influences.append(inf)
                continue
            if any(line.startswith(prefix) for prefix in _NON_MOD_PREFIXES):
                continue

            tag_match = _MOD_TAG_RE.search(line)
            mod_tag = tag_match.group(1).lower() if tag_match else None
            clean_line = _MOD_TAG_RE.sub("", line).strip()

            if mod_tag in {"implicit", "enchant"}:
                implicits.append(clean_line)
            else:
                candidate_mod_lines.append((clean_line, mod_tag))

    resolved_class = catalog.resolve_item_class(raw_item_class)
    item_name = name_lines[0] if name_lines else ""
    base_match: tuple[str, dict[str, Any]] | None = None

    # For Rare items, base name is typically the second line; for Magic/Normal, first line.
    for candidate_name in reversed(name_lines):
        found = catalog.find_base(candidate_name, item_class=resolved_class)
        if found is not None:
            base_match = found
            break

    if base_match is not None:
        resolved_class, base_obj = base_match
    elif resolved_class is not None:
        bases = catalog.get_bases(resolved_class)
        base_obj = bases[0] if bases else {
            "name": name_lines[-1] if name_lines else resolved_class,
            "item_class": resolved_class,
            "tags": ["default"],
            "max_prefixes": catalog.get_class_limits(resolved_class)[0],
            "max_suffixes": catalog.get_class_limits(resolved_class)[1],
        }
    else:
        raise ValueError(
            f"Unsupported or unknown item class/base: class={raw_item_class!r}, lines={name_lines!r}"
        )

    max_prefixes, max_suffixes = catalog.get_class_limits(resolved_class)
    mod_catalog = catalog.get_mods(resolved_class)
    compiled = _compile_class_patterns(mod_catalog)

    prefixes: list[dict[str, Any]] = []
    suffixes: list[dict[str, Any]] = []
    unmatched: list[str] = []
    used_groups: set[str] = set()

    for clean_line, mod_tag in candidate_mod_lines:
        matches: list[tuple[int, dict[str, Any], dict[str, Any], list[float]]] = []
        for regex, group_obj, tier in compiled:
            m = regex.match(clean_line)
            if not m:
                continue
            vals = _extract_values(m)
            score = 0
            if _values_fit_tier(vals, tier):
                score += 10
            if mod_tag == "crafted" and tier.get("source") == "bench":
                score += 8
            elif mod_tag != "crafted" and tier.get("source") == "natural":
                score += 4
            if tier.get("influence") and tier.get("influence") in influences:
                score += 5
            if tier.get("required_level", 1) <= item_level:
                score += 2
            matches.append((score, group_obj, tier, vals))

        if not matches:
            unmatched.append(clean_line)
            continue

        matches.sort(key=lambda item: (-item[0], item[2].get("tier", 999)))
        _, best_group, best_tier, best_vals = matches[0]

        parsed_mod = {
            "id": best_tier["id"],
            "name": best_tier["name"],
            "group": best_group["group"],
            "affix": best_group["affix"],
            "tier": best_tier["tier"],
            "source": best_tier.get("source", "natural"),
            "influence": best_tier.get("influence"),
            "required_level": best_tier.get("required_level", 1),
            "text": clean_line,
            "values": best_vals,
            "crafted": mod_tag == "crafted",
            "fractured": mod_tag == "fractured",
        }

        used_groups.add(best_group["group"])
        if best_group["affix"] == "prefix":
            prefixes.append(parsed_mod)
        else:
            suffixes.append(parsed_mod)

    warnings: list[str] = []
    if len(prefixes) > max_prefixes:
        warnings.append(
            f"Detected {len(prefixes)} prefixes, exceeding max_prefixes={max_prefixes} for {resolved_class}."
        )
    if len(suffixes) > max_suffixes:
        warnings.append(
            f"Detected {len(suffixes)} suffixes, exceeding max_suffixes={max_suffixes} for {resolved_class}."
        )

    return {
        "item_class": resolved_class,
        "rarity": rarity,
        "name": item_name,
        "base_name": base_obj["name"],
        "tags": list(base_obj.get("tags", [])),
        "item_level": item_level,
        "influences": influences,
        "max_prefixes": max_prefixes,
        "max_suffixes": max_suffixes,
        "implicits": implicits,
        "prefixes": prefixes,
        "suffixes": suffixes,
        "open_prefixes": max(0, max_prefixes - len(prefixes)),
        "open_suffixes": max(0, max_suffixes - len(suffixes)),
        "unmatched_lines": unmatched,
        "warnings": warnings,
    }
