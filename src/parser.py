"""Parser for Path of Exile 1 Ctrl+C item clipboard text.

Properly separates Enchants, Implicits (including Eldritch implicits without Alt),
and Explicits (including multi-line affixes, Essence, Fractured, and Crafted mods).
"""

from __future__ import annotations

import re
from typing import Any

from src.catalog import Catalog

_SEPARATOR_RE = re.compile(r"^-{5,}$")
_ITEM_CLASS_RE = re.compile(r"^Item Class:\s*(.+)$", re.IGNORECASE)
_RARITY_RE = re.compile(r"^Rarity:\s*(.+)$", re.IGNORECASE)
_ILVL_RE = re.compile(r"^Item Level:\s*(\d+)$", re.IGNORECASE)
_QUALITY_RE = re.compile(r"^Quality:\s*\+?(\d+)%", re.IGNORECASE)
_SOCKETS_RE = re.compile(r"^Sockets:\s*(.+)$", re.IGNORECASE)
_MOD_TAG_RE = re.compile(r"\s*\((implicit|crafted|fractured|enchant|scourge)\)\s*$", re.IGNORECASE)

_CONQUEROR_INFLUENCE_LINES: dict[str, str] = {
    "shaper item": "shaper",
    "elder item": "elder",
    "crusader item": "crusader",
    "redeemer item": "redeemer",
    "hunter item": "hunter",
    "warlord item": "warlord",
}

_ELDRITCH_INFLUENCE_LINES: dict[str, str] = {
    "searing exarch item": "searing_exarch",
    "eater of worlds item": "eater_of_worlds",
}

_FLAG_LINES: dict[str, str] = {
    "fractured item": "fractured",
    "corrupted": "corrupted",
    "synthesised item": "synthesised",
    "mirrored": "mirrored",
    "split": "split",
    "unidentified": "unidentified",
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
    "Ward:",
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


def _compile_class_patterns(
    mod_catalog: dict[str, Any],
) -> list[tuple[re.Pattern[str], int, dict[str, Any], dict[str, Any]]]:
    compiled: list[tuple[re.Pattern[str], int, dict[str, Any], dict[str, Any]]] = []
    for affix_key in ("prefixes", "suffixes"):
        for group_obj in mod_catalog.get(affix_key, []):
            for tier in group_obj.get("tiers", []):
                pattern_str = tier.get("text_pattern")
                if not pattern_str:
                    continue
                line_count = max(1, len(tier.get("line_patterns") or [pattern_str]))
                try:
                    regex = re.compile(pattern_str, re.IGNORECASE)
                except re.error:
                    continue
                compiled.append((regex, line_count, group_obj, tier))
    return compiled


def _is_metadata_line(line: str) -> bool:
    low = line.lower()
    if low in _CONQUEROR_INFLUENCE_LINES or low in _ELDRITCH_INFLUENCE_LINES or low in _FLAG_LINES:
        return True
    return any(line.startswith(prefix) for prefix in _NON_MOD_PREFIXES)


def _match_text_against_patterns(
    text: str,
    span_lines: int,
    mod_tag: str | None,
    compiled: list[tuple[re.Pattern[str], int, dict[str, Any], dict[str, Any]]],
    influences: list[str],
    item_level: int,
) -> tuple[dict[str, Any], dict[str, Any], list[float]] | None:
    matches: list[tuple[int, dict[str, Any], dict[str, Any], list[float]]] = []
    for regex, line_count, group_obj, tier in compiled:
        if line_count != span_lines:
            continue
        m = regex.match(text)
        if not m:
            continue
        vals = _extract_values(m)
        score = 0
        if _values_fit_tier(vals, tier):
            score += 30
        else:
            score -= 25
        tier_inf = tier.get("influence")
        if tier_inf:
            if tier_inf in influences:
                score += 10
            else:
                score -= 30
        source = str(tier.get("source", "natural"))
        if mod_tag == "crafted":
            score += 20 if source == "bench" else -10
        else:
            if source == "natural":
                score += 8
            elif source == "fossil":
                score += 6
            elif source == "veiled":
                score += 5
            elif source == "bench":
                score += 4
            elif source == "essence":
                score += 3
        if int(tier.get("required_level", 1)) <= item_level:
            score += 2
        matches.append((score, group_obj, tier, vals))

    if not matches:
        return None
    matches.sort(key=lambda item: (-item[0], int(item[2].get("tier", 999))))
    _, best_group, best_tier, best_vals = matches[0]
    return best_group, best_tier, best_vals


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
    quality = 0
    sockets = ""
    influences: list[str] = []
    eldritch_influences: list[str] = []
    flags: set[str] = set()
    enchants: list[str] = []
    implicits: list[str] = []

    # Collect mod sections in order after stripping metadata/footer lines
    mod_sections: list[list[tuple[str, str | None]]] = []

    for section in sections[1:]:
        section_mods: list[tuple[str, str | None]] = []
        for line in section:
            m_ilvl = _ILVL_RE.match(line)
            if m_ilvl:
                item_level = int(m_ilvl.group(1))
                continue
            m_qual = _QUALITY_RE.match(line)
            if m_qual:
                quality = int(m_qual.group(1))
                continue
            m_sock = _SOCKETS_RE.match(line)
            if m_sock:
                sockets = m_sock.group(1).strip()
                continue

            low = line.lower()
            if low in _CONQUEROR_INFLUENCE_LINES:
                inf = _CONQUEROR_INFLUENCE_LINES[low]
                if inf not in influences:
                    influences.append(inf)
                continue
            if low in _ELDRITCH_INFLUENCE_LINES:
                e_inf = _ELDRITCH_INFLUENCE_LINES[low]
                if e_inf not in eldritch_influences:
                    eldritch_influences.append(e_inf)
                continue
            if low in _FLAG_LINES:
                flags.add(_FLAG_LINES[low])
                continue
            if _is_metadata_line(line):
                continue

            tag_match = _MOD_TAG_RE.search(line)
            mod_tag = tag_match.group(1).lower() if tag_match else None
            clean_line = _MOD_TAG_RE.sub("", line).strip()

            if mod_tag == "enchant":
                enchants.append(clean_line)
            elif mod_tag == "implicit":
                implicits.append(clean_line)
            else:
                section_mods.append((clean_line, mod_tag))

        if section_mods:
            mod_sections.append(section_mods)

    # Separate untagged Enchant / Implicit / Explicit sections (PoE Ctrl+C without Alt):
    # - 1 mod section -> Explicit
    # - 2 mod sections -> [0] = Implicits, [1] = Explicits
    # - 3+ mod sections -> [0..-3] = Enchants, [-2] = Implicits, [-1] = Explicits
    explicit_lines: list[tuple[str, str | None]] = []
    if len(mod_sections) == 1:
        explicit_lines = mod_sections[0]
    elif len(mod_sections) == 2:
        implicits.extend(line for line, _ in mod_sections[0])
        explicit_lines = mod_sections[1]
    elif len(mod_sections) >= 3:
        for sec in mod_sections[:-2]:
            enchants.extend(line for line, _ in sec)
        implicits.extend(line for line, _ in mod_sections[-2])
        explicit_lines = mod_sections[-1]

    resolved_class = catalog.resolve_item_class(raw_item_class)
    item_name = name_lines[0] if name_lines else ""
    base_match: tuple[str, dict[str, Any]] | None = None

    for candidate_name in reversed(name_lines):
        found = catalog.find_base(candidate_name, item_class=resolved_class)
        if found is not None:
            base_match = found
            break

    if base_match is not None:
        resolved_class, base_obj = base_match
    elif resolved_class is not None:
        bases = catalog.get_bases(resolved_class)
        base_obj = (
            bases[0]
            if bases
            else {
                "name": name_lines[-1] if name_lines else resolved_class,
                "item_class": resolved_class,
                "tags": ["default"],
                "max_prefixes": catalog.get_class_limits(resolved_class)[0],
                "max_suffixes": catalog.get_class_limits(resolved_class)[1],
                "icon_art": "",
            }
        )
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

    idx = 0
    total_lines = len(explicit_lines)
    while idx < total_lines:
        matched_span = 0
        matched_result: tuple[dict[str, Any], dict[str, Any], list[float]] | None = None
        matched_text = ""
        matched_tag: str | None = None

        # Try multi-line affixes (3 lines, then 2 lines) before single-line match
        for span in (3, 2, 1):
            if idx + span > total_lines:
                continue
            chunk = explicit_lines[idx : idx + span]
            joined = "\n".join(line for line, _ in chunk)
            chunk_tag = next((t for _, t in chunk if t), None)
            res = _match_text_against_patterns(
                joined, span, chunk_tag, compiled, influences, item_level
            )
            if res is not None:
                matched_span = span
                matched_result = res
                matched_text = joined
                matched_tag = chunk_tag
                break

        if matched_result is None:
            unmatched.append(explicit_lines[idx][0])
            idx += 1
            continue

        best_group, best_tier, best_vals = matched_result
        parsed_mod = {
            "id": best_tier["id"],
            "name": best_tier["name"],
            "group": best_group["group"],
            "affix": best_group["affix"],
            "tier": best_tier["tier"],
            "source": best_tier.get("source", "natural"),
            "influence": best_tier.get("influence"),
            "essence_name": best_tier.get("essence_name"),
            "required_level": best_tier.get("required_level", 1),
            "text": matched_text,
            "values": best_vals,
            "crafted": matched_tag == "crafted" or best_tier.get("source") == "bench",
            "fractured": matched_tag == "fractured",
        }
        if best_group["affix"] == "prefix":
            prefixes.append(parsed_mod)
        else:
            suffixes.append(parsed_mod)
        idx += matched_span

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
        "icon_art": base_obj.get("icon_art", ""),
        "tags": list(base_obj.get("tags", [])),
        "item_level": item_level,
        "quality": quality,
        "sockets": sockets,
        "influences": influences,
        "eldritch_influences": eldritch_influences,
        "is_fractured": "fractured" in flags,
        "is_corrupted": "corrupted" in flags,
        "max_prefixes": max_prefixes,
        "max_suffixes": max_suffixes,
        "enchants": enchants,
        "implicits": implicits,
        "prefixes": prefixes,
        "suffixes": suffixes,
        "open_prefixes": max(0, max_prefixes - len(prefixes)),
        "open_suffixes": max(0, max_suffixes - len(suffixes)),
        "unmatched_lines": unmatched,
        "warnings": warnings,
    }
