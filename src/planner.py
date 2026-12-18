"""Step-by-step Path of Exile 1 crafting route planner backed by real RePoE pool weights."""

from __future__ import annotations

import math
from typing import Any

from src.catalog import Catalog
from src.pool import compute_mod_pool

# Heuristic mapping from mod group/text keywords to PoE 1 Harvest Reforge / Fossil hints
_HARVEST_HINTS: list[tuple[tuple[str, ...], str, str]] = [
    (("life", "maximum life"), "Harvest Reforge Life", "Pristine Fossil"),
    (("physical", "bleed"), "Harvest Reforge Physical", "Jagged Fossil"),
    (("fire", "burning", "ignite"), "Harvest Reforge Fire", "Scorched Fossil"),
    (("cold", "freeze", "chill"), "Harvest Reforge Cold", "Frigid Fossil"),
    (("lightning", "shock"), "Harvest Reforge Lightning", "Metallic Fossil"),
    (("chaos", "poison"), "Harvest Reforge Chaos", "Aberrant Fossil"),
    (("critical", "crit"), "Harvest Reforge Critical", "Deft Fossil"),
    (("attack speed", "cast speed", "movement speed", "speed"), "Harvest Reforge Speed", "Shuddering Fossil"),
    (("armour", "evasion", "energy shield", "defence", "defences"), "Harvest Reforge Defence", "Dense Fossil"),
    (("spell", "caster", "mana"), "Harvest Reforge Caster", "Aetheric Fossil"),
    (("attack", "accuracy", "weapon"), "Harvest Reforge Attack", "Serrated Fossil"),
]


def _detect_craft_tag_hint(mods: list[dict[str, Any]]) -> tuple[str | None, str | None]:
    """Return (harvest_reforge_name, fossil_name) if mods share a recognizable theme."""
    if not mods:
        return None, None
    blob = " ".join(
        f"{m.get('group', '')} {m.get('text_template', '')} {m.get('text', '')}".lower()
        for m in mods
    )
    for keywords, harvest_name, fossil_name in _HARVEST_HINTS:
        if any(kw in blob for kw in keywords):
            return harvest_name, fossil_name
    return None, None


def _mod_label(mod: dict[str, Any]) -> str:
    text = mod.get("text_template") or mod.get("text") or mod.get("group") or "Mod"
    tier = mod.get("tier")
    return f"T{tier} {text}" if tier else str(text)


def _lookup_mod_hit_chance(
    pool_groups: list[dict[str, Any]],
    total_weight: int,
    target_mod: dict[str, Any],
) -> tuple[int, float]:
    """Return (matching_weight, chance_pct) for hitting target_mod's tier or better."""
    if total_weight <= 0:
        return 0, 0.0
    target_group = str(target_mod.get("group", ""))
    target_tier = int(target_mod.get("tier", 999) or 999)
    target_source = str(target_mod.get("source", "natural")).lower()

    matched_weight = 0
    for grp in pool_groups:
        if grp["group"] != target_group:
            continue
        if target_source != "any" and grp.get("source", "natural") != target_source:
            continue
        for t in grp.get("tiers", []):
            if int(t.get("tier", 999)) <= target_tier:
                matched_weight += int(t.get("weight", 0))

    # Fallback: match by group regardless of source if exact source had 0 weight
    if matched_weight == 0:
        for grp in pool_groups:
            if grp["group"] != target_group:
                continue
            for t in grp.get("tiers", []):
                if int(t.get("tier", 999)) <= target_tier:
                    matched_weight += int(t.get("weight", 0))

    chance_pct = round((matched_weight / total_weight) * 100.0, 2) if matched_weight > 0 else 0.0
    return matched_weight, chance_pct


def _expected_attempts(chance_pct: float) -> float | None:
    if chance_pct <= 0:
        return None
    return round(100.0 / chance_pct, 1)


def _find_best_bench_block(
    pool_groups: list[dict[str, Any]],
    exclude_groups: set[str],
) -> dict[str, Any] | None:
    """Find highest-weight unwanted natural mod group to block on the Crafting Bench."""
    candidates = [
        grp
        for grp in pool_groups
        if grp["group"] not in exclude_groups and grp.get("source") == "natural" and grp.get("total_weight", 0) > 0
    ]
    if not candidates:
        return None
    candidates.sort(key=lambda g: -g["total_weight"])
    top = candidates[0]
    sample_text = top["tiers"][0]["text_template"] if top.get("tiers") else top["group"]
    return {
        "group": top["group"],
        "weight": top["total_weight"],
        "sample_text": sample_text,
    }


def _normalize_target_mods(
    catalog: Catalog,
    item_class: str,
    raw_mods: list[dict[str, Any]],
    affix: str,
) -> list[dict[str, Any]]:
    """Enrich target mods with catalog metadata (required_level, text_template, source, influence)."""
    mod_cat = catalog.get_mods(item_class)
    side_key = "prefixes" if affix == "prefix" else "suffixes"
    by_id: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    by_group_tier: dict[tuple[str, int], tuple[dict[str, Any], dict[str, Any]]] = {}

    for grp in mod_cat.get(side_key, []):
        for tier in grp.get("tiers", []):
            by_id[str(tier["id"])] = (grp, tier)
            by_group_tier[(str(grp["group"]), int(tier["tier"]))] = (grp, tier)

    normalized: list[dict[str, Any]] = []
    for raw in raw_mods:
        mod = dict(raw)
        mod["affix"] = affix
        found = None
        if mod.get("id") and str(mod["id"]) in by_id:
            found = by_id[str(mod["id"])]
        elif mod.get("group") and mod.get("tier"):
            found = by_group_tier.get((str(mod["group"]), int(mod["tier"])))

        if found:
            grp, tier = found
            mod.setdefault("id", tier["id"])
            mod.setdefault("group", grp["group"])
            mod.setdefault("tier", tier["tier"])
            mod.setdefault("required_level", tier["required_level"])
            mod.setdefault("source", tier.get("source", "natural"))
            mod.setdefault("influence", tier.get("influence"))
            mod.setdefault("text_template", tier.get("text_template", ""))
        else:
            mod.setdefault("required_level", 1)
            mod.setdefault("source", "natural")
            mod.setdefault("influence", None)
            mod.setdefault("text_template", mod.get("text", mod.get("group", "")))

        normalized.append(mod)
    return normalized


def _step(
    number: int,
    title: str,
    method: str,
    details: str,
    *,
    chance_pct: float | None = None,
    expected_attempts: float | None = None,
    tip: str | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "step": number,
        "title": title,
        "method": method,
        "details": details,
    }
    if chance_pct is not None:
        out["chance_pct"] = chance_pct
    if expected_attempts is not None:
        out["expected_attempts"] = expected_attempts
    if tip:
        out["tip"] = tip
    return out


def plan_craft(
    catalog: Catalog,
    *,
    item_class: str,
    base_name: str | None = None,
    tags: list[str] | None = None,
    item_level: int = 86,
    influences: list[str] | None = None,
    prefixes: list[dict[str, Any]] | None = None,
    suffixes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Generate a step-by-step Path of Exile 1 crafting plan for the target item."""
    resolved_class = catalog.resolve_item_class(item_class)
    if not resolved_class:
        raise KeyError(f"Unknown item_class: {item_class}")

    meta = catalog.get_class_meta(resolved_class)
    max_p = int(meta["max_prefixes"])
    max_s = int(meta["max_suffixes"])
    category = str(meta.get("category", "weapon"))

    target_prefixes = _normalize_target_mods(catalog, resolved_class, list(prefixes or []), "prefix")
    target_suffixes = _normalize_target_mods(catalog, resolved_class, list(suffixes or []), "suffix")
    all_targets = target_prefixes + target_suffixes

    if not all_targets:
        raise ValueError("Selecione ou cole pelo menos 1 afixo (prefixo ou sufixo) para gerar o passo a passo de craft.")

    # Resolve base info
    resolved_base = None
    if base_name:
        found_base = catalog.find_base(base_name, item_class=resolved_class)
        if found_base:
            resolved_base = found_base[1]
    if resolved_base is None:
        bases = catalog.get_bases(resolved_class)
        resolved_base = bases[0] if bases else {"name": base_name or resolved_class, "tags": ["default"]}

    base_tags = list(tags) if tags is not None else list(resolved_base.get("tags", ["default"]))
    base_display = resolved_base["name"]

    # Determine required influences (explicitly chosen + required by target mods)
    req_influences: list[str] = [inf.lower() for inf in (influences or [])]
    for m in all_targets:
        inf = m.get("influence")
        if inf and inf.lower() not in req_influences:
            req_influences.append(inf.lower())

    min_ilvl = max(int(m.get("required_level", 1) or 1) for m in all_targets)
    effective_ilvl = max(item_level, min_ilvl)

    warnings: list[str] = []
    if item_level < min_ilvl:
        warnings.append(
            f"O Item Level atual ({item_level}) é menor que o necessário ({min_ilvl}) para os tiers escolhidos. Use uma base ilvl {min_ilvl}+."
        )
    if len(target_prefixes) > max_p:
        warnings.append(f"Você selecionou {len(target_prefixes)} prefixos, acima do limite {max_p} de {resolved_class}.")
    if len(target_suffixes) > max_s:
        warnings.append(f"Você selecionou {len(target_suffixes)} sufixos, acima do limite {max_s} de {resolved_class}.")

    # Fresh pool (empty item) to calculate exact natural/influence hit probabilities
    fresh_pool = compute_mod_pool(
        catalog,
        item_class=resolved_class,
        base_name=base_display,
        tags=base_tags,
        item_level=effective_ilvl,
        influences=req_influences,
        prefixes=[],
        suffixes=[],
        allowed_sources=["natural", "influence"],
    )

    steps: list[dict[str, Any]] = []
    alternatives: list[str] = []
    step_no = 1

    # =========================================================================
    # ROUTE 1: FLASKS & TINCTURES (1P / 1S) -> Alt-Aug Spam
    # =========================================================================
    if max_p == 1 and max_s == 1:
        strategy = "Alt-Aug Spam (Alteration + Augmentation)"
        steps.append(
            _step(
                step_no,
                f"Preparar a base ({base_display} ilvl {min_ilvl}+)",
                "Base + Qualidade",
                (
                    f"Consiga um(a) {base_display} com Item Level {min_ilvl}+. "
                    + (
                        "Aplique Glassblower's Baubles até 20% de qualidade enquanto estiver Normal (branco), "
                        "e transforme em Magic com Orb of Transmutation."
                        if resolved_class != "Tincture"
                        else "Transforme a Tincture em Magic com Orb of Transmutation."
                    )
                ),
            )
        )
        step_no += 1

        p_mod = target_prefixes[0] if target_prefixes else None
        s_mod = target_suffixes[0] if target_suffixes else None

        p_w, p_pct = (
            _lookup_mod_hit_chance(fresh_pool["available_prefixes"], fresh_pool["prefix_total_weight"], p_mod)
            if p_mod
            else (0, 0.0)
        )
        s_w, s_pct = (
            _lookup_mod_hit_chance(fresh_pool["available_suffixes"], fresh_pool["suffix_total_weight"], s_mod)
            if s_mod
            else (0, 0.0)
        )

        if p_mod and s_mod:
            # Roll the rarer one with Alts, then Aug the other
            harder, harder_pct, easier, easier_pct = (
                (p_mod, p_pct, s_mod, s_pct) if p_pct <= s_pct else (s_mod, s_pct, p_mod, p_pct)
            )
            combined_pct = round((p_pct / 100.0) * (s_pct / 100.0) * 100.0, 3) if p_pct > 0 and s_pct > 0 else 0.0
            steps.append(
                _step(
                    step_no,
                    f"Rolar o afixo mais raro: {_mod_label(harder)}",
                    "Orb of Alteration",
                    (
                        f"Use Orb of Alteration até acertar {_mod_label(harder)}. "
                        f"Se vier sozinho (sem o outro afixo), avance para o Orb of Augmentation; "
                        f"se vier com o segundo afixo errado, continue rolando Alterations."
                    ),
                    chance_pct=harder_pct or None,
                    expected_attempts=_expected_attempts(harder_pct),
                )
            )
            step_no += 1
            steps.append(
                _step(
                    step_no,
                    f"Completar com {_mod_label(easier)}",
                    "Orb of Augmentation",
                    (
                        f"Com {_mod_label(harder)} isolado, aplique Orb of Augmentation para tentar acertar "
                        f"{_mod_label(easier)}. Se falhar, volte ao Orb of Alteration."
                    ),
                    chance_pct=easier_pct or None,
                    expected_attempts=_expected_attempts(combined_pct) if combined_pct > 0 else _expected_attempts(easier_pct),
                    tip="Para flasks com sufixo de imunidade (Bleed/Freeze/Curse), você também pode aplicar o sufixo garantido no Menagerie (Einhar Beastcrafting).",
                )
            )
        else:
            only_mod = p_mod or s_mod
            assert only_mod is not None
            only_pct = p_pct if p_mod else s_pct
            steps.append(
                _step(
                    step_no,
                    f"Rolar {_mod_label(only_mod)}",
                    "Orb of Alteration + Augmentation",
                    (
                        f"Use Orb of Alteration (e Orb of Augmentation quando o slot do alvo vier aberto) "
                        f"até acertar {_mod_label(only_mod)}."
                    ),
                    chance_pct=only_pct or None,
                    expected_attempts=_expected_attempts(only_pct),
                )
            )

        if resolved_class != "Tincture":
            step_no += 1
            steps.append(
                _step(
                    step_no,
                    "Encantar o Flask (opcional)",
                    "Instilling Orb / Enkindling Orb",
                    "Use Instilling Orb (ou Crafting Bench) para automatizar o uso (ex.: 'Used when Charges reach full') ou Enkindling Orb para aumentar o efeito.",
                )
            )

        return {
            "item_class": resolved_class,
            "base_name": base_display,
            "min_item_level": min_ilvl,
            "strategy": strategy,
            "warnings": warnings,
            "steps": steps,
            "alternatives": alternatives,
        }

    # =========================================================================
    # ROUTE 2: JEWELS & ABYSS JEWELS (2P / 2S)
    # =========================================================================
    if max_p == 2 and max_s == 2:
        harvest_hint, fossil_hint = _detect_craft_tag_hint(all_targets)
        use_fracture = len(all_targets) >= 3

        # Rank target mods by rarity (lowest hit chance first)
        scored: list[tuple[float, dict[str, Any]]] = []
        for m in all_targets:
            side_groups = fresh_pool["available_prefixes"] if m["affix"] == "prefix" else fresh_pool["available_suffixes"]
            side_total = fresh_pool["prefix_total_weight"] if m["affix"] == "prefix" else fresh_pool["suffix_total_weight"]
            _, pct = _lookup_mod_hit_chance(side_groups, side_total, m)
            scored.append((pct, m))
        scored.sort(key=lambda pair: pair[0])

        if use_fracture:
            strategy = (
                f"Base Fraturada + {harvest_hint or 'Alt-Regal'} + Exalt"
                if len(all_targets) == 4
                else f"Base Fraturada + {harvest_hint or 'Alt-Regal'}"
            )
            rarest_pct, rarest_mod = scored[0]
            remaining = [m for _, m in scored[1:]]
            steps.append(
                _step(
                    step_no,
                    f"Comprar {base_display} ilvl {min_ilvl}+ com mod Fraturado",
                    "Base Fraturada",
                    (
                        f"Comece comprando um(a) {base_display} (ilvl {min_ilvl}+) com o afixo mais difícil já fraturado: "
                        f"{_mod_label(rarest_mod)} (chance natural isolada: {rarest_pct}%)."
                    ),
                )
            )
            step_no += 1
            method_mid = harvest_hint or (f"Resonator + {fossil_hint}" if fossil_hint else "Chaos / Harvest Reforge")
            rem_text = ", ".join(_mod_label(m) for m in remaining[:2])
            steps.append(
                _step(
                    step_no,
                    f"Rolar os próximos mods: {rem_text}",
                    method_mid,
                    (
                        f"Use {method_mid} (ou Alteration + Regal se estiver buscando 1 prefixo + 1 sufixo) "
                        f"na base fraturada até acertar {rem_text}."
                    ),
                )
            )
            if len(remaining) >= 3:
                step_no += 1
                last_mod = remaining[2]
                last_side = fresh_pool["available_prefixes"] if last_mod["affix"] == "prefix" else fresh_pool["available_suffixes"]
                last_total = fresh_pool["prefix_total_weight"] if last_mod["affix"] == "prefix" else fresh_pool["suffix_total_weight"]
                _, last_pct = _lookup_mod_hit_chance(last_side, last_total, last_mod)
                steps.append(
                    _step(
                        step_no,
                        f"Finalizar o 4º afixo: {_mod_label(last_mod)}",
                        "Exalted Orb",
                        f"Com os 3 primeiros mods prontos, aplique Exalted Orb para tentar fechar {_mod_label(last_mod)}.",
                        chance_pct=last_pct or None,
                        expected_attempts=_expected_attempts(last_pct),
                    )
                )
            alternatives.append(
                "Sem base fraturada: role 2 mods com Alteration + Augmentation, aplique Regal Orb para o 3º mod e Exalted Orb para o 4º."
            )
        else:
            if len(scored) == 1:
                strategy = "Orb of Alteration"
            elif scored[1][1]["affix"] != scored[0][1]["affix"]:
                strategy = "Alt-Aug (Alteration + Augmentation)"
            else:
                strategy = "Alt + Regal"

            steps.append(
                _step(
                    step_no,
                    f"Preparar base {base_display} (ilvl {min_ilvl}+)",
                    "Base Magic",
                    f"Consiga um(a) {base_display} ilvl {min_ilvl}+ e deixe Magic com Orb of Transmutation.",
                )
            )
            step_no += 1
            first_pct, first_mod = scored[0]
            if len(scored) >= 2 and scored[1][1]["affix"] != first_mod["affix"]:
                second_pct, second_mod = scored[1]
                steps.append(
                    _step(
                        step_no,
                        f"Rolar {_mod_label(first_mod)} e completar com {_mod_label(second_mod)}",
                        "Orb of Alteration + Augmentation",
                        (
                            f"Use Orb of Alteration até acertar {_mod_label(first_mod)} e aplique Orb of Augmentation "
                            f"quando o outro lado estiver aberto para buscar {_mod_label(second_mod)} "
                            f"(chance do 2º mod: {second_pct}%)."
                        ),
                        chance_pct=first_pct or None,
                        expected_attempts=_expected_attempts(first_pct),
                    )
                )
            else:
                steps.append(
                    _step(
                        step_no,
                        f"Rolar {_mod_label(first_mod)}",
                        "Orb of Alteration",
                        f"Use Orb of Alteration até acertar {_mod_label(first_mod)}.",
                        chance_pct=first_pct or None,
                        expected_attempts=_expected_attempts(first_pct),
                    )
                )
                if len(scored) >= 2 and scored[1][1]["affix"] == first_mod["affix"]:
                    step_no += 1
                    second_pct, second_mod = scored[1]
                    steps.append(
                        _step(
                            step_no,
                            f"Acertar o 2º {first_mod['affix']}: {_mod_label(second_mod)}",
                            "Regal Orb",
                            f"Como ambos são {first_mod['affix']}es, aplique Regal Orb para tentar adicionar {_mod_label(second_mod)}.",
                            chance_pct=second_pct or None,
                            expected_attempts=_expected_attempts(second_pct),
                        )
                    )
            if harvest_hint:
                alternatives.append(f"Alternativa rápida: usar {harvest_hint} diretamente em uma joia Rare.")

        return {
            "item_class": resolved_class,
            "base_name": base_display,
            "min_item_level": min_ilvl,
            "strategy": strategy,
            "warnings": warnings,
            "steps": steps,
            "alternatives": alternatives,
        }

    # =========================================================================
    # ROUTE 3: GEAR, WEAPONS & ACCESSORIES (3P / 3S)
    # =========================================================================
    bench_mods = [m for m in all_targets if m.get("source") == "bench" or m.get("crafted")]
    veiled_mods = [m for m in all_targets if m.get("source") == "veiled" and m not in bench_mods]
    essence_mods = [m for m in all_targets if m.get("source") == "essence" and m not in bench_mods]
    fossil_mods = [m for m in all_targets if m.get("source") == "fossil" and m not in bench_mods]
    influence_mods = [m for m in all_targets if m.get("influence") and m not in bench_mods]

    non_bench_p = [m for m in target_prefixes if m not in bench_mods]
    non_bench_s = [m for m in target_suffixes if m not in bench_mods]

    # Decide which side (prefixes vs suffixes) to craft FIRST
    if essence_mods:
        first_side = essence_mods[0]["affix"]
    elif fossil_mods:
        first_side = fossil_mods[0]["affix"]
    elif len(req_influences) >= 2:
        # Awakener's Orb combines 2 influenced mods; build around whichever side has more mods
        first_side = "prefix" if len(non_bench_p) >= len(non_bench_s) else "suffix"
    elif non_bench_p and not non_bench_s:
        first_side = "prefix"
    elif non_bench_s and not non_bench_p:
        first_side = "suffix"
    else:
        # Finish the side with more non-bench mods (or without veiled mod, leaving veiled for step 2)
        p_has_veiled = any(m in veiled_mods for m in non_bench_p)
        s_has_veiled = any(m in veiled_mods for m in non_bench_s)
        if p_has_veiled and not s_has_veiled:
            first_side = "suffix"
        elif s_has_veiled and not p_has_veiled:
            first_side = "prefix"
        else:
            first_side = "prefix" if len(non_bench_p) >= len(non_bench_s) else "suffix"

    second_side = "suffix" if first_side == "prefix" else "prefix"
    first_mods = non_bench_p if first_side == "prefix" else non_bench_s
    second_mods = non_bench_s if first_side == "prefix" else non_bench_p
    first_label = "Prefixos" if first_side == "prefix" else "Sufixos"
    second_label = "Sufixos" if first_side == "prefix" else "Prefixos"

    # Determine overall strategy title
    strategy_parts: list[str] = []
    if len(req_influences) >= 2:
        strategy_parts.append("Awakener's Orb")
    elif essence_mods:
        strategy_parts.append("Essence Spam")
    elif fossil_mods:
        strategy_parts.append("Fossil Crafting (Delve)")
    elif not req_influences and len(first_mods) >= 2:
        strategy_parts.append("Base Fraturada")
    else:
        harvest_1, _ = _detect_craft_tag_hint(first_mods)
        strategy_parts.append(harvest_1 or "Alt-Regal / Harvest")

    if second_mods:
        if any(m in veiled_mods for m in second_mods):
            strategy_parts.append("Metacraft + Veiled Orb")
        else:
            harvest_2, _ = _detect_craft_tag_hint(second_mods)
            strategy_parts.append(f"Metacraft + {harvest_2 or 'Exalt Slam'}")
    if bench_mods:
        strategy_parts.append("Crafting Bench")
    strategy = " → ".join(strategy_parts)

    # --- STEP 1: Base & Influence Preparation ---
    fractured_mod: dict[str, Any] | None = None
    if len(req_influences) >= 2:
        inf_names = " + ".join(i.capitalize() for i in req_influences[:2])
        steps.append(
            _step(
                step_no,
                f"Preparar bases influenciadas ({inf_names}) e combinar com Awakener's Orb",
                "Awakener's Orb",
                (
                    f"Use uma base alvo {base_display} (ilvl {min_ilvl}+) com influência {req_influences[0].capitalize()} "
                    f"e uma base doadora com influência {req_influences[1].capitalize()}. "
                    f"Isole 1 mod influenciado desejado em cada base (via Orb of Alteration) e aplique Awakener's Orb "
                    f"(primeiro na doadora, depois na {base_display}) para garantir ambos no item final."
                ),
            )
        )
        step_no += 1
    elif len(req_influences) == 1:
        inf_cap = req_influences[0].capitalize()
        steps.append(
            _step(
                step_no,
                f"Obter base {base_display} {inf_cap} (ilvl {min_ilvl}+)",
                f"Base {inf_cap}",
                (
                    f"Compre ou drope um(a) {base_display} com influência {inf_cap} e Item Level {min_ilvl}+. "
                    f"Aplique qualidade máxima (20% com Whetstone/Scrap ou até 30% via Perfect Fossils antes de craftar)."
                ),
            )
        )
        step_no += 1
    else:
        # Non-influenced: check if a Fractured Base helps significantly
        natural_first = [m for m in first_mods if m.get("source") == "natural"]
        if len(first_mods) >= 2 and natural_first:
            # Pick the rarest natural mod on first_side to fracture
            side_groups = fresh_pool["available_prefixes"] if first_side == "prefix" else fresh_pool["available_suffixes"]
            side_total = fresh_pool["prefix_total_weight"] if first_side == "prefix" else fresh_pool["suffix_total_weight"]
            ranked_nat = sorted(
                ((_lookup_mod_hit_chance(side_groups, side_total, m)[1], m) for m in natural_first),
                key=lambda x: x[0],
            )
            rarest_pct, fractured_mod = ranked_nat[0]
            steps.append(
                _step(
                    step_no,
                    f"Começar com {base_display} Fraturado (ilvl {min_ilvl}+)",
                    "Base Fraturada",
                    (
                        f"Compre um(a) {base_display} (ilvl {min_ilvl}+) com {_mod_label(fractured_mod)} já fraturado "
                        f"(chance natural isolada: {rarest_pct}%). Isso trava o mod mais difícil durante todo o craft."
                    ),
                    tip="Aplique qualidade máxima antes de iniciar os rolls.",
                )
            )
            step_no += 1
            alternatives.append(
                "Sem base fraturada: você pode tentar isolar o mod mais raro via Orb of Alteration + Regal + Imprint ou spam direto de Essências/Fósseis."
            )
        else:
            steps.append(
                _step(
                    step_no,
                    f"Preparar base {base_display} (ilvl {min_ilvl}+)",
                    "Base + Qualidade",
                    (
                        f"Consiga um(a) {base_display} com Item Level {min_ilvl}+ e qualidade máxima "
                        f"(Whetstone/Armourer's Scrap ou Perfect Fossils)."
                    ),
                )
            )
            step_no += 1

    # --- STEP 2: Finish First Side (Prefixes or Suffixes) ---
    remaining_first = [m for m in first_mods if m is not fractured_mod]
    if remaining_first:
        side_groups = fresh_pool["available_prefixes"] if first_side == "prefix" else fresh_pool["available_suffixes"]
        side_total = fresh_pool["prefix_total_weight"] if first_side == "prefix" else fresh_pool["suffix_total_weight"]
        first_harvest, first_fossil = _detect_craft_tag_hint(remaining_first)

        # Estimate probability of hitting the non-guaranteed mods on first_side
        non_guaranteed = [m for m in remaining_first if m.get("source") not in {"essence"}]
        hit_chances = [
            _lookup_mod_hit_chance(side_groups, side_total, m)[1]
            for m in non_guaranteed
        ]
        valid_chances = [c for c in hit_chances if c > 0]
        combined_first_pct: float | None = None
        if valid_chances:
            prod = math.prod(c / 100.0 for c in valid_chances)
            combined_first_pct = round(prod * 100.0, 3)

        mods_desc = " + ".join(_mod_label(m) for m in remaining_first)

        if any(m in essence_mods for m in remaining_first):
            ess_m = next(m for m in remaining_first if m in essence_mods)
            others = [m for m in remaining_first if m is not ess_m]
            other_desc = " + ".join(_mod_label(m) for m in others) if others else "um bom mod complementar"
            steps.append(
                _step(
                    step_no,
                    f"Fechar {first_label} com Essence Spam",
                    "Essence Spam",
                    (
                        f"Spame a Essence correspondente a {_mod_label(ess_m)} até acertar {other_desc} "
                        f"no mesmo lado ({first_label})."
                    ),
                    chance_pct=combined_first_pct if others else 100.0,
                    expected_attempts=_expected_attempts(combined_first_pct) if (others and combined_first_pct) else 1.0,
                )
            )
            step_no += 1
        elif any(m in fossil_mods for m in remaining_first):
            steps.append(
                _step(
                    step_no,
                    f"Fechar {first_label} com Fósseis (Delve)",
                    f"Resonator + {first_fossil or 'Fósseis'}",
                    f"Use Resonators com {first_fossil or 'fósseis compatíveis com as tags'} até acertar {mods_desc}.",
                    chance_pct=combined_first_pct,
                    expected_attempts=_expected_attempts(combined_first_pct) if combined_first_pct else None,
                )
            )
            step_no += 1
        else:
            method_name = first_harvest or (f"Resonator + {first_fossil}" if first_fossil else "Essence / Harvest Reforge")
            steps.append(
                _step(
                    step_no,
                    f"Completar {first_label}: {mods_desc}",
                    method_name,
                    (
                        f"Use {method_name} até acertar {mods_desc} nos {first_label}."
                        + (
                            f" Certifique-se de deixar ao menos 1 slot aberto em {second_label} para o metacraft."
                            if second_mods
                            else ""
                        )
                    ),
                    chance_pct=combined_first_pct,
                    expected_attempts=_expected_attempts(combined_first_pct) if combined_first_pct else None,
                    tip=(
                        "Se os slots do outro lado ficarem cheios, use Orb of Annulment (ou Eldritch Annulment em elmo/armadura/luva/bota não-influenciados) para abrir espaço."
                        if second_mods
                        else None
                    ),
                )
            )
            step_no += 1

    # --- STEP 3: Lock First Side + Craft Second Side ---
    if second_mods:
        lock_craft = "Prefixes Cannot Be Changed" if first_side == "prefix" else "Suffixes Cannot Be Changed"
        second_veiled = [m for m in second_mods if m in veiled_mods]
        second_non_veiled = [m for m in second_mods if m not in veiled_mods]

        # Compute open pool on second_side after first_side is complete
        mid_pool = compute_mod_pool(
            catalog,
            item_class=resolved_class,
            base_name=base_display,
            tags=base_tags,
            item_level=effective_ilvl,
            influences=req_influences,
            prefixes=first_mods if first_side == "prefix" else [],
            suffixes=first_mods if first_side == "suffix" else [],
            allowed_sources=["natural", "influence"],
        )
        sec_groups = mid_pool["available_prefixes"] if second_side == "prefix" else mid_pool["available_suffixes"]
        sec_total = mid_pool["prefix_total_weight"] if second_side == "prefix" else mid_pool["suffix_total_weight"]

        if second_non_veiled:
            sec_harvest, sec_fossil = _detect_craft_tag_hint(second_non_veiled)
            sec_desc = " + ".join(_mod_label(m) for m in second_non_veiled)
            sec_chances = [
                _lookup_mod_hit_chance(sec_groups, sec_total, m)[1]
                for m in second_non_veiled
            ]
            sec_valid = [c for c in sec_chances if c > 0]
            sec_combined = round(math.prod(c / 100.0 for c in sec_valid) * 100.0, 3) if sec_valid else None

            steps.append(
                _step(
                    step_no,
                    f"Travar {first_label} ({lock_craft})",
                    "Metacraft (Crafting Bench — 2 Divines)",
                    (
                        f"Com os {first_label} prontos e pelo menos 1 slot aberto em {second_label}, "
                        f"aplique '{lock_craft}' na Crafting Bench."
                    ),
                    tip=(
                        "Dica de economia: se todos os 3 prefixos estiverem cheios, você pode usar a fera Wild Bristle Matron "
                        "no Menagerie para aplicar 'Suffixes Cannot Be Changed' mais barato que 2 Divines."
                        if lock_craft == "Suffixes Cannot Be Changed"
                        else None
                    ),
                )
            )
            step_no += 1

            if sec_harvest:
                steps.append(
                    _step(
                        step_no,
                        f"Rolar {second_label}: {sec_desc}",
                        sec_harvest,
                        (
                            f"Use {sec_harvest} na Horticrafting Station para manter os {first_label} travados "
                            f"e rolar {sec_desc} nos {second_label}. "
                            f"Se precisar evitar preencher todos os 6 afixos, prefira Harvest Add/Remove (mais caro, mas seguro)."
                        ),
                        chance_pct=sec_combined,
                        expected_attempts=_expected_attempts(sec_combined) if sec_combined else None,
                    )
                )
                step_no += 1
            else:
                # Bench block + Exalt slam calculation
                target_group_set = {str(m.get("group", "")) for m in second_non_veiled}
                block = _find_best_bench_block(sec_groups, target_group_set)
                first_sec = second_non_veiled[0]
                raw_w, raw_pct = _lookup_mod_hit_chance(sec_groups, sec_total, first_sec)
                boosted_pct = raw_pct
                block_tip = None
                if block and sec_total > block["weight"] and raw_w > 0:
                    boosted_pct = round((raw_w / (sec_total - block["weight"])) * 100.0, 2)
                    block_tip = (
                        f"Bench Block recomendado: crafte '{block['sample_text']}' ({block['group']}, peso {block['weight']}) "
                        f"para subir a chance de {raw_pct}% → {boosted_pct}% antes de dar Exalt."
                    )
                steps.append(
                    _step(
                        step_no,
                        f"Buscar {second_label} com Bench Block + Exalted Orb",
                        "Bench Block + Exalted Orb",
                        (
                            f"Com '{lock_craft}' ou após limpar {second_label} (Scouring), bloqueie o mod indesejado de maior peso "
                            f"na Crafting Bench e aplique Exalted Orb para tentar acertar {sec_desc}."
                        ),
                        chance_pct=boosted_pct or None,
                        expected_attempts=_expected_attempts(boosted_pct) if boosted_pct else None,
                        tip=block_tip,
                    )
                )
                step_no += 1

        if second_veiled:
            veiled_desc = " + ".join(_mod_label(m) for m in second_veiled)
            target_group_set = {str(m.get("group", "")) for m in second_mods}
            block = _find_best_bench_block(sec_groups, target_group_set)
            block_tip = (
                f"Antes de falar com a Jun (Unveil), crafte '{block['sample_text']}' na Bench para bloquear o maior grupo indesejado."
                if block
                else "Antes de dar Unveil na Jun, crafte na Bench um mod indesejado de alto peso para aumentar a chance do alvo."
            )
            steps.append(
                _step(
                    step_no,
                    f"Adicionar afixo Veiled: {veiled_desc}",
                    f"{lock_craft} + Veiled Orb",
                    (
                        f"Aplique '{lock_craft}' na Bench e use um Veiled Orb para tentar adicionar o mod veiled em {second_label}. "
                        f"Depois leve à Jun para revelar {veiled_desc}."
                    ),
                    tip=block_tip,
                )
            )
            step_no += 1

    # --- STEP 4: Final Bench Craft ---
    open_p_slots = max(0, max_p - len(target_prefixes))
    open_s_slots = max(0, max_s - len(target_suffixes))
    total_open = open_p_slots + open_s_slots

    if bench_mods:
        bench_desc = ", ".join(_mod_label(m) for m in bench_mods)
        steps.append(
            _step(
                step_no,
                f"Finalizar na Crafting Bench: {bench_desc}",
                "Crafting Bench",
                f"Com todos os outros afixos prontos e o slot aberto, aplique {bench_desc} diretamente na Crafting Bench (custo fixo e zero RNG).",
                tip="Antes de gastar Exalted Orb em qualquer slot aberto restante, sempre use Bench Block na Crafting Bench para remover o maior grupo indesejado do pool.",
            )
        )
        step_no += 1
    elif total_open >= 2:
        steps.append(
            _step(
                step_no,
                "Finalizar com Crafting Bench (ou Multimod)",
                "Crafting Bench",
                (
                    f"O item ainda tem {open_p_slots} prefixo(s) e {open_s_slots} sufixo(s) livres. "
                    "Você pode finalizar de forma segura aplicando 'Can have up to 3 Crafted Modifiers' (Multimod — 2 Divines) "
                    "+ 2 afixos garantidos na Crafting Bench, ou aplicar 1 Bench Block + Exalted Orb e finalizar o último slot na Bench."
                ),
                tip="A Crafting Bench elimina RNG nos últimos 1–2 afixos e costuma ser muito mais barata do que rolar tudo na sorte.",
            )
        )
        step_no += 1
    elif total_open == 1:
        open_side = "prefixo" if open_p_slots > 0 else "sufixo"
        steps.append(
            _step(
                step_no,
                f"Finalizar o último slot ({open_side}) na Crafting Bench",
                "Crafting Bench",
                f"Deixe este último slot de {open_side} para a Crafting Bench (ex.: Vida, Resistência, Velocidade de Ataque/Cast ou Conversão de Dano) — barato e 100% garantido.",
            )
        )
        step_no += 1

    # Always highlight Bench Craft + Harvest Resistance Swap tip for gear/accessories
    alternatives.append(
        "Dica de economia com Crafting Bench: sempre verifique se algum afixo-alvo (Resistência, Atributo, Vida, Conversão ou Attack/Cast Speed) pode ser deixado por último na Crafting Bench, e se qualquer Resistência Elemental pode ser trocada via Harvest."
    )

    # Helpful Eldritch Currency alternative for non-influenced armour slots
    if not req_influences and resolved_class in {"Helmet", "Body Armour", "Gloves", "Boots"}:
        alternatives.append(
            "Alternativa Eldritch (mais barata que Metacraft): aplique 1 Eldritch Ember/Ichor para tornar o item dominante em Searing Exarch ou Eater of Worlds e use Eldritch Chaos / Eldritch Exalted / Eldritch Annulment para rolar prefixos ou sufixos separadamente sem pagar 2 Divines."
        )

    return {
        "item_class": resolved_class,
        "base_name": base_display,
        "min_item_level": min_ilvl,
        "strategy": strategy,
        "warnings": warnings,
        "steps": steps,
        "alternatives": alternatives,
    }
