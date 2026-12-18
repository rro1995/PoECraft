"""Step-by-step deterministic Path of Exile 1 crafting route planner backed by real RePoE pool weights.

Features:
- Automatic optimal ilvl calculation (avoids high-ilvl pool dilution).
- Optional maximum character Level Requirement (floor(0.8 * mod.required_level) <= max_req_level),
  automatically picking the best tier and best base for that equip level.
- Automatic influence detection from selected mods.
- Structured multi-method guides:
    * Method 1: Best cost-benefit route (e.g. Fractured Base + Exact Deafening Essence, Awakener's Orb, Alt-Aug, etc.)
    * Method 2: Recombinator (for SSF, expensive fracture bases, or 3x T1 targets)
    * Why avoid other paths ("Por que evitar outros caminhos")
- Exact PoE 1 metacraft rules (never suggests Wild Bristle Matron for Prefixes Cannot Be Changed!).
"""

from __future__ import annotations

import math
from typing import Any

from src.catalog import Catalog
from src.pool import (
    compute_mod_pool,
    extract_required_influences,
    max_ilvl_for_equip_level,
    mod_equip_level,
)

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

# Elemental weapon flat damage groups -> exact Deafening Essence names
_ELE_ESSENCE_MAP: dict[str, tuple[str, str]] = {
    "LightningDamage": ("Lightning", "Deafening Essence of Wrath"),
    "FireDamage": ("Fire", "Deafening Essence of Anger"),
    "ColdDamage": ("Cold", "Deafening Essence of Hatred"),
}


def _detect_craft_tag_hint(mods: list[dict[str, Any]]) -> tuple[str | None, str | None]:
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
    max_req_level: int | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Enrich target mods with catalog metadata and optionally cap tiers to max_req_level."""
    mod_cat = catalog.get_mods(item_class)
    side_key = "prefixes" if affix == "prefix" else "suffixes"
    by_id: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    by_group_tier: dict[tuple[str, int], tuple[dict[str, Any], dict[str, Any]]] = {}
    groups_by_name: dict[str, list[dict[str, Any]]] = {}

    for grp in mod_cat.get(side_key, []):
        groups_by_name.setdefault(str(grp["group"]), []).append(grp)
        for tier in grp.get("tiers", []):
            by_id[str(tier["id"])] = (grp, tier)
            by_group_tier[(str(grp["group"]), int(tier["tier"]))] = (grp, tier)

    normalized: list[dict[str, Any]] = []
    adjustments: list[str] = []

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
            # If max_req_level is set and this tier exceeds equip level, pick the best tier within max_req_level
            if (
                max_req_level is not None
                and max_req_level > 0
                and mod_equip_level(int(tier["required_level"])) > max_req_level
            ):
                    eligible = [
                        t
                        for t in grp.get("tiers", [])
                        if mod_equip_level(int(t["required_level"])) <= max_req_level
                    ]
                    if eligible:
                        best_fit = eligible[0]
                        adjustments.append(
                            f"{grp['group']}: ajustado de T{tier['tier']} (req lvl {mod_equip_level(int(tier['required_level']))}) "
                            f"para o melhor tier utilizável no nível {max_req_level} → T{best_fit['tier']} "
                            f"({best_fit['text_template']}, ilvl {best_fit['required_level']}, req lvl {mod_equip_level(int(best_fit['required_level']))})."
                        )
                        tier = best_fit

            mod["id"] = tier["id"]
            mod["group"] = grp["group"]
            mod["tier"] = tier["tier"]
            mod["required_level"] = int(tier["required_level"])
            mod["equip_level"] = mod_equip_level(int(tier["required_level"]))
            mod["source"] = tier.get("source", "natural")
            mod["influence"] = tier.get("influence")
            mod["essence_name"] = tier.get("essence_name")
            mod["text_template"] = tier.get("text_template", "")
        else:
            req_lvl = int(mod.get("required_level", 1) or 1)
            mod.setdefault("required_level", req_lvl)
            mod["equip_level"] = mod_equip_level(req_lvl)
            mod.setdefault("source", "natural")
            mod.setdefault("influence", None)
            mod.setdefault("text_template", mod.get("text", mod.get("group", "")))

        normalized.append(mod)
    return normalized, adjustments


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


def _build_recombinator_method(
    *,
    base_display: str,
    resolved_class: str,
    recommended_ilvl: int,
    max_safe_ilvl: int | None,
    first_side: str,
    first_mods: list[dict[str, Any]],
    second_mods: list[dict[str, Any]],
    bench_mods: list[dict[str, Any]],
    req_influences: list[str],
    max_p: int,
    max_s: int,
) -> dict[str, Any]:
    """Build complete step-by-step Method 2: Recombinator route."""
    first_label = "Prefixos" if first_side == "prefix" else "Sufixos"
    second_label = "Sufixos" if first_side == "prefix" else "Prefixos"
    short_side = "P" if first_side == "prefix" else "S"
    lock_craft = "Prefixes Cannot Be Changed" if first_side == "prefix" else "Suffixes Cannot Be Changed"
    ilvl_str = (
        f"ilvl {recommended_ilvl}–{max_safe_ilvl}"
        if (max_safe_ilvl is not None and max_safe_ilvl >= recommended_ilvl)
        else f"ilvl {recommended_ilvl}+"
    )
    inf_note = (
        f" Como o item possui influência ({', '.join(i.capitalize() for i in req_influences)}), "
        "use bases doadoras com a mesma influência para preservá-la na recombinação."
        if req_influences
        else ""
    )

    rec_steps: list[dict[str, Any]] = []
    sn = 1

    mods_list_str = ", ".join(_mod_label(m) for m in first_mods)
    rec_steps.append(
        _step(
            sn,
            f"Isolar os {first_label} desejados (1{short_side} por base)",
            "Orb of Alteration",
            (
                f"Em várias bases iguais ({base_display} {ilvl_str}), use Orb of Alteration para obter itens mágicos "
                f"com apenas 1 dos {first_label.lower()} desejados ({mods_list_str}), preferencialmente sem afixos extras "
                f"(ou limpe com Orb of Annulment só quando necessário).{inf_note}"
            ),
            tip="Use bases no ilvl ideal calculado para não diluir o pool de Alteration com mods mais altos desnecessários.",
        )
    )
    sn += 1

    if len(first_mods) >= 2:
        m0 = _mod_label(first_mods[0])
        m1 = _mod_label(first_mods[1])
        pair_desc = f"{m0} + {m1}"
        if len(first_mods) >= 3:
            m2 = _mod_label(first_mods[2])
            pair_desc = f"duas bases 2{short_side} com 1 mod em comum (ex.: [{m0} + {m1}] e [{m0} + {m2}])"
        rec_steps.append(
            _step(
                sn,
                f"Montar pares 2{short_side} no Recombinator",
                "Recombinator",
                f"Recombine bases 1{short_side} + 1{short_side} até gerar {pair_desc}.",
                chance_pct=33.0,
                expected_attempts=3.0,
            )
        )
        sn += 1

    if len(first_mods) >= 3:
        rec_steps.append(
            _step(
                sn,
                f"Fechar os 3 {first_label} (2{short_side} + 2{short_side} → 3{short_side})",
                "Recombinator",
                (
                    f"Recombine as duas bases 2{short_side} (com 1 mod em comum entre elas) para puxar os 3 {first_label.lower()} "
                    "juntos no mesmo item. A vantagem do Recombinator é que o esforço para 3x T1 é praticamente o mesmo de T2/T3."
                ),
                chance_pct=30.0,
                expected_attempts=3.3,
            )
        )
        sn += 1

    # Clean opposite side / finish
    if max_p == 3 and max_s == 3:
        matron_warn = (
            "Não use Wild Bristle Matron aqui: com prefixos cheios, a besta sorteia aleatoriamente entre os 4 metamods de sufixo em vez de garantir Prefixes Cannot Be Changed."
            if lock_craft == "Prefixes Cannot Be Changed"
            else "Com os 3 sufixos cheios, você pode usar a fera Wild Bristle Matron no Menagerie para aplicar Suffixes Cannot Be Changed mais barato que 2 Divines."
        )
        if not second_mods:
            rec_steps.append(
                _step(
                    sn,
                    f"Limpar os {second_label} para ficar 0/{max_s if second_label == 'Sufixos' else max_p}",
                    f"{lock_craft} + Orb of Scouring",
                    (
                        f"Se o resultado vier com {second_label.lower()} indesejados e ao menos 1 slot aberto em {second_label.lower()}, "
                        f"crafte '{lock_craft}' na Crafting Bench (2 Divines) e aplique Orb of Scouring. "
                        f"Se os 3 {second_label.lower()} vierem cheios, use Orb of Annulment antes para tentar abrir 1 vaga."
                    ),
                    tip=matron_warn,
                )
            )
            sn += 1
        else:
            sec_desc = " + ".join(_mod_label(m) for m in second_mods)
            rec_steps.append(
                _step(
                    sn,
                    f"Finalizar {second_label}: {sec_desc}",
                    f"{lock_craft} + Harvest / Bench Craft",
                    (
                        f"Com os {first_label.lower()} prontos, trave-os com '{lock_craft}' (2 Divines na Bench) "
                        f"e role {sec_desc} via Harvest Reforge, Veiled Orb ou Bench Block + Exalted Orb."
                    ),
                    tip=matron_warn,
                )
            )
            sn += 1

        if bench_mods:
            b_desc = ", ".join(_mod_label(m) for m in bench_mods)
            rec_steps.append(
                _step(
                    sn,
                    f"Finalizar na Crafting Bench: {b_desc}",
                    "Crafting Bench",
                    f"Aplique {b_desc} no último slot aberto na Crafting Bench.",
                )
            )
        elif (len(first_mods) < (max_p if first_side == "prefix" else max_s)) or (
            len(second_mods) < (max_s if first_side == "prefix" else max_p)
        ):
            rec_steps.append(
                _step(
                    sn,
                    "Finalizar slots abertos na Crafting Bench (ou Multimod)",
                    "Crafting Bench",
                    "Aproveite os slots livres na Crafting Bench (ou 'Can have up to 3 Crafted Modifiers' se houver 2+ slots livres) para fechar o item sem RNG.",
                )
            )
    else:
        # 2P/2S Jewels
        if second_mods:
            sec_desc = " + ".join(_mod_label(m) for m in second_mods)
            rec_steps.append(
                _step(
                    sn,
                    f"Combinar com {second_label} ({sec_desc})",
                    "Recombinator",
                    f"Prepare outra base com {sec_desc} e recombine para juntar os 3–4 mods na mesma {resolved_class}.",
                    chance_pct=25.0,
                    expected_attempts=4.0,
                )
            )

    return {
        "id": "recombinator",
        "title": "Método 2: Recombinator",
        "badge": "Melhor para SSF, sem fratura ou 3x T1",
        "summary": (
            "Ideal se a base fraturada estiver cara demais, se você joga em SSF ou se mira 3x T1 "
            "(onde o esforço no Recombinator é praticamente o mesmo de fazer T2/T3)."
        ),
        "strategy": f"Recombinator (1{short_side}+1{short_side} → 2{short_side}+2{short_side} → 3{short_side})",
        "steps": rec_steps,
    }


def plan_craft(
    catalog: Catalog,
    *,
    item_class: str,
    base_name: str | None = None,
    tags: list[str] | None = None,
    item_level: int | None = None,
    max_req_level: int | None = None,
    influences: list[str] | None = None,
    prefixes: list[dict[str, Any]] | None = None,
    suffixes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Generate structured Path of Exile 1 crafting methods (Method 1 + Method 2 Recombinator + Avoid list)."""
    resolved_class = catalog.resolve_item_class(item_class)
    if not resolved_class:
        raise KeyError(f"Unknown item_class: {item_class}")

    meta = catalog.get_class_meta(resolved_class)
    max_p = int(meta["max_prefixes"])
    max_s = int(meta["max_suffixes"])

    target_prefixes, adj_p = _normalize_target_mods(
        catalog, resolved_class, list(prefixes or []), "prefix", max_req_level=max_req_level
    )
    target_suffixes, adj_s = _normalize_target_mods(
        catalog, resolved_class, list(suffixes or []), "suffix", max_req_level=max_req_level
    )
    all_targets = target_prefixes + target_suffixes

    if not all_targets:
        raise ValueError(
            "Selecione ou cole pelo menos 1 afixo (prefixo ou sufixo) para gerar o passo a passo de craft."
        )

    # Resolve base info (and auto-suggest lower base if max_req_level is set and chosen base exceeds it)
    class_bases = catalog.get_bases(resolved_class)
    resolved_base = None
    if base_name:
        found_base = catalog.find_base(base_name, item_class=resolved_class)
        if found_base:
            resolved_base = found_base[1]
    if resolved_base is None:
        resolved_base = class_bases[0] if class_bases else {"name": base_name or resolved_class, "tags": ["default"], "drop_level": 1}

    warnings: list[str] = list(adj_p) + list(adj_s)

    if (
        max_req_level is not None
        and max_req_level > 0
        and int(resolved_base.get("drop_level", 1)) > max_req_level
    ):
            equippable_bases = [b for b in class_bases if int(b.get("drop_level", 1)) <= max_req_level]
            if equippable_bases:
                best_base = equippable_bases[-1]
                warnings.append(
                    f"A base {resolved_base['name']} exige nível {resolved_base['drop_level']} (acima de {max_req_level}). "
                    f"Substituída automaticamente pela melhor base utilizável no nível {max_req_level}: {best_base['name']} (req lvl {best_base['drop_level']})."
                )
                resolved_base = best_base

    base_tags = list(tags) if tags is not None else list(resolved_base.get("tags", ["default"]))
    base_display = str(resolved_base["name"])
    base_drop_level = int(resolved_base.get("drop_level", 1))

    # Automatically detect all required influences from target mods + explicit influences
    req_influences: list[str] = []
    for inf in list(influences or []) + extract_required_influences(all_targets):
        low = inf.lower().strip()
        if low and low not in req_influences:
            req_influences.append(low)

    if len(req_influences) > 2:
        warnings.append(
            f"Foram selecionados mods de {len(req_influences)} influências ({', '.join(req_influences)}). "
            "No PoE 1, um item pode ter no máximo 2 influências."
        )

    # Compute optimal ilvl and actual resulting equip level
    max_mod_ilvl = max(int(m.get("required_level", 1) or 1) for m in all_targets)
    recommended_ilvl = max(base_drop_level, max_mod_ilvl)
    item_equip_level = max(
        base_drop_level,
        max(mod_equip_level(int(m.get("required_level", 1) or 1)) for m in all_targets),
    )
    max_safe_ilvl: int | None = (
        max_ilvl_for_equip_level(max_req_level) if (max_req_level is not None and max_req_level > 0) else None
    )

    if item_level is not None and item_level < recommended_ilvl:
        warnings.append(
            f"O Item Level informado ({item_level}) é menor que o mínimo necessário ({recommended_ilvl}) para esses tiers. "
            f"Use uma base ilvl {recommended_ilvl}+."
        )
    if len(target_prefixes) > max_p:
        warnings.append(f"Você selecionou {len(target_prefixes)} prefixos, acima do limite {max_p} de {resolved_class}.")
    if len(target_suffixes) > max_s:
        warnings.append(f"Você selecionou {len(target_suffixes)} sufixos, acima do limite {max_s} de {resolved_class}.")

    # Evaluate pool at the OPTIMAL ilvl (recommended_ilvl) vs ilvl 86 to highlight ilvl efficiency
    fresh_pool = compute_mod_pool(
        catalog,
        item_class=resolved_class,
        base_name=base_display,
        tags=base_tags,
        item_level=recommended_ilvl,
        max_req_level=max_req_level,
        influences=req_influences,
        prefixes=[],
        suffixes=[],
        allowed_sources=["natural", "influence"],
    )

    ilvl_reason = f"ilvl {recommended_ilvl} é o menor nível que libera todos os tiers escolhidos"
    if max_safe_ilvl is not None:
        ilvl_reason = (
            f"ilvl {recommended_ilvl}–{max_safe_ilvl} garante os melhores tiers mantendo o Level Requirement ≤ {max_req_level} "
            f"(item final exige nível {item_equip_level})"
        )
    elif recommended_ilvl < 86:
        pool_86 = compute_mod_pool(
            catalog,
            item_class=resolved_class,
            base_name=base_display,
            tags=base_tags,
            item_level=86,
            influences=req_influences,
            prefixes=[],
            suffixes=[],
            allowed_sources=["natural", "influence"],
        )
        saved_w = (pool_86["prefix_total_weight"] + pool_86["suffix_total_weight"]) - (
            fresh_pool["prefix_total_weight"] + fresh_pool["suffix_total_weight"]
        )
        if saved_w > 0:
            ilvl_reason = (
                f"ilvl {recommended_ilvl} evita {saved_w:,} de peso indesejado de mods ilvl {recommended_ilvl + 1}–86 no pool, "
                "aumentando sua chance real por tentativa"
            )

    steps: list[dict[str, Any]] = []
    alternatives: list[str] = []
    avoid_methods: list[dict[str, str]] = []
    methods: list[dict[str, Any]] = []
    step_no = 1

    # =========================================================================
    # ROUTE 1: FLASKS & TINCTURES (1P / 1S) -> Alt-Aug Spam
    # =========================================================================
    if max_p == 1 and max_s == 1:
        strategy = "Alt-Aug Spam (Alteration + Augmentation)"
        steps.append(
            _step(
                step_no,
                f"Preparar a base ({base_display} ilvl {recommended_ilvl})",
                "Base + Qualidade",
                (
                    f"Consiga um(a) {base_display} com ilvl {recommended_ilvl}+. "
                    + (
                        "Aplique Glassblower's Baubles até 20% de qualidade enquanto estiver Normal (branco), "
                        "e transforme em Magic com Orb of Transmutation."
                        if resolved_class != "Tincture"
                        else "Transforme a Tincture em Magic com Orb of Transmutation."
                    )
                ),
                tip=ilvl_reason,
            )
        )
        step_no += 1

        p_mod = target_prefixes[0] if target_prefixes else None
        s_mod = target_suffixes[0] if target_suffixes else None

        _p_w, p_pct = (
            _lookup_mod_hit_chance(fresh_pool["available_prefixes"], fresh_pool["prefix_total_weight"], p_mod)
            if p_mod
            else (0, 0.0)
        )
        _s_w, s_pct = (
            _lookup_mod_hit_chance(fresh_pool["available_suffixes"], fresh_pool["suffix_total_weight"], s_mod)
            if s_mod
            else (0, 0.0)
        )

        if p_mod and s_mod:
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
                        "Se vier sozinho (sem o outro afixo), avance para o Orb of Augmentation; "
                        "se vier com o segundo afixo errado, continue rolando Alterations."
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
                    f"Use Orb of Alteration (e Orb of Augmentation quando o slot do alvo vier aberto) até acertar {_mod_label(only_mod)}.",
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

        avoid_methods.append(
            {
                "method": "Chaos Orb / Essências / Fósseis",
                "reason": "Flasks e Tinctures só podem ser Magic (1P/1S), então não aceitam Chaos/Essence/Fossil; Alteration + Augmentation é o único caminho direto.",
            }
        )
        methods.append(
            {
                "id": "primary",
                "title": f"Método 1: {strategy}",
                "badge": "Melhor custo-benefício",
                "summary": "Método direto e barato para itens 1P/1S.",
                "strategy": strategy,
                "steps": steps,
            }
        )
        return {
            "item_class": resolved_class,
            "base_name": base_display,
            "min_item_level": recommended_ilvl,
            "recommended_ilvl": recommended_ilvl,
            "max_safe_ilvl": max_safe_ilvl,
            "item_equip_level": item_equip_level,
            "ilvl_reason": ilvl_reason,
            "detected_influences": req_influences,
            "strategy": strategy,
            "warnings": warnings,
            "steps": steps,
            "methods": methods,
            "avoid_methods": avoid_methods,
            "alternatives": alternatives,
        }

    # =========================================================================
    # ROUTE 2: JEWELS & ABYSS JEWELS (2P / 2S)
    # =========================================================================
    if max_p == 2 and max_s == 2:
        harvest_hint, fossil_hint = _detect_craft_tag_hint(all_targets)
        use_fracture = len(all_targets) >= 3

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
                    f"Comprar {base_display} ilvl {recommended_ilvl}+ com mod Fraturado",
                    "Base Fraturada",
                    (
                        f"Comece comprando um(a) {base_display} (ilvl {recommended_ilvl}+) com o afixo mais difícil já fraturado: "
                        f"{_mod_label(rarest_mod)} (chance natural isolada: {rarest_pct}%)."
                    ),
                    tip=ilvl_reason,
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
                    f"Use {method_mid} (ou Alteration + Regal se estiver buscando 1 prefixo + 1 sufixo) na base fraturada até acertar {rem_text}.",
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
                    f"Preparar base {base_display} (ilvl {recommended_ilvl})",
                    "Base Magic",
                    f"Consiga um(a) {base_display} ilvl {recommended_ilvl}+ e deixe Magic com Orb of Transmutation.",
                    tip=ilvl_reason,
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

        methods.append(
            {
                "id": "primary",
                "title": f"Método 1: {strategy}",
                "badge": "Melhor custo-benefício",
                "summary": "Rota otimizada para joias 2P/2S usando o menor custo esperado por tentativa.",
                "strategy": strategy,
                "steps": steps,
            }
        )
        if len(all_targets) >= 2:
            methods.append(
                _build_recombinator_method(
                    base_display=base_display,
                    resolved_class=resolved_class,
                    recommended_ilvl=recommended_ilvl,
                    max_safe_ilvl=max_safe_ilvl,
                    first_side="prefix" if len(target_prefixes) >= len(target_suffixes) else "suffix",
                    first_mods=target_prefixes if len(target_prefixes) >= len(target_suffixes) else target_suffixes,
                    second_mods=target_suffixes if len(target_prefixes) >= len(target_suffixes) else target_prefixes,
                    bench_mods=[],
                    req_influences=[],
                    max_p=max_p,
                    max_s=max_s,
                )
            )
        avoid_methods.append(
            {
                "method": "Chaos Spam puro",
                "reason": "Joias têm pool muito amplo; rolar 3–4 mods específicos com Chaos Orb sem base fraturada ou Harvest/Recombinator tem custo esperado altíssimo.",
            }
        )

        return {
            "item_class": resolved_class,
            "base_name": base_display,
            "min_item_level": recommended_ilvl,
            "recommended_ilvl": recommended_ilvl,
            "max_safe_ilvl": max_safe_ilvl,
            "item_equip_level": item_equip_level,
            "ilvl_reason": ilvl_reason,
            "detected_influences": req_influences,
            "strategy": strategy,
            "warnings": warnings,
            "steps": steps,
            "methods": methods,
            "avoid_methods": avoid_methods,
            "alternatives": alternatives,
        }

    # =========================================================================
    # ROUTE 3: GEAR, WEAPONS & ACCESSORIES (3P / 3S)
    # =========================================================================
    bench_mods = [m for m in all_targets if m.get("source") == "bench" or m.get("crafted")]
    veiled_mods = [m for m in all_targets if m.get("source") == "veiled" and m not in bench_mods]
    essence_mods = [m for m in all_targets if m.get("source") == "essence" and m not in bench_mods]
    fossil_mods = [m for m in all_targets if m.get("source") == "fossil" and m not in bench_mods]

    non_bench_p = [m for m in target_prefixes if m not in bench_mods]
    non_bench_s = [m for m in target_suffixes if m not in bench_mods]

    # Detect Tri-Ele / Multi-Ele Weapon prefix craft (Fire + Cold + Lightning flat damage)
    ele_prefixes = [m for m in non_bench_p if str(m.get("group", "")) in _ELE_ESSENCE_MAP]
    is_tri_ele_weapon = (
        meta.get("category") == "weapon"
        and len(ele_prefixes) >= 2
        and not req_influences
    )

    # Decide which side (prefixes vs suffixes) to craft FIRST
    if is_tri_ele_weapon:
        first_side = "prefix"
    elif essence_mods:
        first_side = essence_mods[0]["affix"]
    elif fossil_mods:
        first_side = fossil_mods[0]["affix"]
    elif len(req_influences) >= 2:
        first_side = "prefix" if len(non_bench_p) >= len(non_bench_s) else "suffix"
    elif non_bench_p and not non_bench_s:
        first_side = "prefix"
    elif non_bench_s and not non_bench_p:
        first_side = "suffix"
    else:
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
    lock_craft = "Prefixes Cannot Be Changed" if first_side == "prefix" else "Suffixes Cannot Be Changed"
    matron_tip = (
        "Não use Wild Bristle Matron aqui: com prefixos cheios, a besta sorteia aleatoriamente entre os 4 metamods de sufixo em vez de garantir Prefixes Cannot Be Changed."
        if lock_craft == "Prefixes Cannot Be Changed"
        else "Dica de economia: com os 3 sufixos cheios, você pode usar a fera Wild Bristle Matron no Menagerie para garantir 'Suffixes Cannot Be Changed' mais barato que 2 Divines."
    )

    # Determine Method 1 strategy label
    strategy_parts: list[str] = []
    if is_tri_ele_weapon:
        strategy_parts.append("Base Fraturada + Essência Elemental")
    elif len(req_influences) >= 2:
        strategy_parts.append("Awakener's Orb")
    elif essence_mods:
        strategy_parts.append("Base Fraturada + Essência" if not req_influences and len(first_mods) >= 2 else "Essence Spam")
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
            strategy_parts.append(f"Metacraft + {harvest_2 or 'Bench Block + Exalt'}")
    elif len(first_mods) == 3 and not second_mods:
        strategy_parts.append(f"Limpeza ({lock_craft} + Scour)")
    if bench_mods:
        strategy_parts.append("Crafting Bench")
    strategy = " → ".join(strategy_parts)

    # --- STEP 1: Base & Influence Preparation ---
    fractured_mod: dict[str, Any] | None = None
    ilvl_label = (
        f"ilvl {recommended_ilvl}–{max_safe_ilvl}"
        if (max_safe_ilvl is not None and max_safe_ilvl >= recommended_ilvl)
        else f"ilvl {recommended_ilvl}"
    )

    if is_tri_ele_weapon:
        fractured_mod = ele_prefixes[0]
        ele_name_1 = _ELE_ESSENCE_MAP[str(fractured_mod["group"])][0]
        steps.append(
            _step(
                step_no,
                f"Conseguir base {base_display} ({ilvl_label}) com 1 elemento fraturado",
                "Base Fraturada",
                (
                    f"Compre um(a) {base_display} ({ilvl_label}) já com 1 dos danos elementais fraturado "
                    f"(ex.: {_mod_label(fractured_mod)} — {ele_name_1}). Se o alvo for T2, vale conferir o preço de T1 fraturado, "
                    "que muitas vezes custa quase o mesmo e escala bem melhor o DPS final."
                ),
                tip=ilvl_reason,
            )
        )
        step_no += 1
    elif len(req_influences) >= 2:
        inf_names = " + ".join(i.capitalize() for i in req_influences[:2])
        steps.append(
            _step(
                step_no,
                f"Combinar bases influenciadas ({inf_names}) com Awakener's Orb",
                "Awakener's Orb",
                (
                    f"Use uma base alvo {base_display} ({ilvl_label}) com influência {req_influences[0].capitalize()} "
                    f"e uma base doadora com influência {req_influences[1].capitalize()}. "
                    f"Isole 1 mod influenciado desejado em cada base (via Orb of Alteration) e aplique Awakener's Orb "
                    f"(primeiro na doadora, depois na {base_display}) para garantir ambos."
                ),
                tip=ilvl_reason,
            )
        )
        step_no += 1
    elif len(req_influences) == 1:
        inf_cap = req_influences[0].capitalize()
        steps.append(
            _step(
                step_no,
                f"Obter base {base_display} {inf_cap} ({ilvl_label})",
                f"Base {inf_cap}",
                (
                    f"Compre ou drope um(a) {base_display} com influência {inf_cap} e {ilvl_label} "
                    "(detectada automaticamente pelos mods selecionados). Aplique qualidade máxima antes de craftar."
                ),
                tip=ilvl_reason,
            )
        )
        step_no += 1
    else:
        natural_first = [m for m in first_mods if m.get("source") == "natural"]
        if len(first_mods) >= 2 and natural_first:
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
                    f"Começar com {base_display} Fraturado ({ilvl_label})",
                    "Base Fraturada",
                    (
                        f"Compre um(a) {base_display} ({ilvl_label}) com {_mod_label(fractured_mod)} já fraturado "
                        f"(chance natural isolada: {rarest_pct}%). Isso trava o mod mais difícil durante todo o craft."
                    ),
                    tip=ilvl_reason,
                )
            )
            step_no += 1
        else:
            steps.append(
                _step(
                    step_no,
                    f"Preparar base {base_display} ({ilvl_label})",
                    "Base + Qualidade",
                    f"Consiga um(a) {base_display} com {ilvl_label} e qualidade máxima (Whetstone/Armourer's Scrap).",
                    tip=ilvl_reason,
                )
            )
            step_no += 1

    # --- STEP 2: Finish First Side ---
    remaining_first = [m for m in first_mods if m is not fractured_mod]
    if is_tri_ele_weapon and remaining_first:
        ess_target = remaining_first[0]
        ess_ele, ess_item_name = _ELE_ESSENCE_MAP.get(str(ess_target["group"]), ("Elemental", "Deafening Essence"))
        third_mods = remaining_first[1:]
        if third_mods:
            third_m = third_mods[0]
            _, third_pct = _lookup_mod_hit_chance(
                fresh_pool["available_prefixes"], fresh_pool["prefix_total_weight"], third_m
            )
            steps.append(
                _step(
                    step_no,
                    f"Aplicar {ess_item_name} ({ess_ele}) até acertar {_mod_label(third_m)}",
                    ess_item_name,
                    (
                        f"Use {ess_item_name} (ou Wrath = Lightning, Anger = Fire, Hatred = Cold — escolhendo um dos elementos que faltam) "
                        f"para travar o 2º prefixo em toda rolagem e role até acertar {_mod_label(third_m)} na 3ª vaga de prefixo."
                    ),
                    chance_pct=third_pct or None,
                    expected_attempts=_expected_attempts(third_pct) if third_pct else None,
                    tip="Com 1 prefixo fraturado + 1 prefixo da Essência travado, você só precisa rolar o 3º elemento!",
                )
            )
        else:
            steps.append(
                _step(
                    step_no,
                    f"Aplicar {ess_item_name} ({ess_ele})",
                    ess_item_name,
                    f"Use {ess_item_name} para travar o 2º elemento ({_mod_label(ess_target)}) junto ao elemento fraturado.",
                    chance_pct=100.0,
                    expected_attempts=1.0,
                )
            )
        step_no += 1
    elif remaining_first:
        side_groups = fresh_pool["available_prefixes"] if first_side == "prefix" else fresh_pool["available_suffixes"]
        side_total = fresh_pool["prefix_total_weight"] if first_side == "prefix" else fresh_pool["suffix_total_weight"]
        first_harvest, first_fossil = _detect_craft_tag_hint(remaining_first)

        non_guaranteed = [m for m in remaining_first if m.get("source") not in {"essence"}]
        hit_chances = [_lookup_mod_hit_chance(side_groups, side_total, m)[1] for m in non_guaranteed]
        valid_chances = [c for c in hit_chances if c > 0]
        combined_first_pct = round(math.prod(c / 100.0 for c in valid_chances) * 100.0, 3) if valid_chances else None
        mods_desc = " + ".join(_mod_label(m) for m in remaining_first)

        if any(m in essence_mods for m in remaining_first):
            ess_m = next(m for m in remaining_first if m in essence_mods)
            ess_label = str(ess_m.get("essence_name") or "Essence Spam")
            others = [m for m in remaining_first if m is not ess_m]
            other_desc = " + ".join(_mod_label(m) for m in others) if others else "bons afixos complementares"
            steps.append(
                _step(
                    step_no,
                    f"Fechar {first_label} com {ess_label}",
                    ess_label,
                    f"Spame {ess_label} (garante {_mod_label(ess_m)} em toda tentativa) até acertar {other_desc} nos {first_label.lower()}.",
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
                    f"Resonator + {first_fossil or 'Hollow Fossil'}",
                    f"Use Resonators com {first_fossil or 'fósseis compatíveis'} até acertar {mods_desc}.",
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
                        f"Use {method_name} até acertar {mods_desc} nos {first_label.lower()}."
                        + (
                            f" Deixe ao menos 1 slot aberto em {second_label.lower()} para o metacraft."
                            if second_mods
                            else ""
                        )
                    ),
                    chance_pct=combined_first_pct,
                    expected_attempts=_expected_attempts(combined_first_pct) if combined_first_pct else None,
                    tip=(
                        f"Se os 3 {second_label.lower()} vierem cheios, use Orb of Annulment antes para tentar abrir 1 slot (se apagar um mod não-fraturado de {first_label.lower()}, volte a esta etapa)."
                        if second_mods or len(first_mods) == 3
                        else None
                    ),
                )
            )
            step_no += 1

    # --- STEP 3: Clean or Craft Second Side ---
    if not second_mods and len(first_mods) >= 2:
        steps.append(
            _step(
                step_no,
                f"Limpar os {second_label} para ficar 0/{max_s if second_label == 'Sufixos' else max_p}",
                f"{lock_craft} + Orb of Scouring",
                (
                    f"• Com pelo menos 1 {second_label[:-1].lower()} aberto: crafte '{lock_craft}' na Crafting Bench (2 Divines) "
                    f"e use Orb of Scouring. Os {first_label.lower()} ficam intactos e os {second_label.lower()} zeram.\n"
                    f"• Com os 3 {second_label.lower()} cheios: use um Orb of Annulment antes. Se acertar um {second_label[:-1].lower()}, "
                    "siga o passo acima; se apagar um dos mods não fraturados, volte para a etapa anterior."
                ),
                tip=matron_tip,
            )
        )
        step_no += 1
    elif second_mods:
        second_veiled = [m for m in second_mods if m in veiled_mods]
        second_non_veiled = [m for m in second_mods if m not in veiled_mods]

        mid_pool = compute_mod_pool(
            catalog,
            item_class=resolved_class,
            base_name=base_display,
            tags=base_tags,
            item_level=recommended_ilvl,
            max_req_level=max_req_level,
            influences=req_influences,
            prefixes=first_mods if first_side == "prefix" else [],
            suffixes=first_mods if first_side == "suffix" else [],
            allowed_sources=["natural", "influence"],
        )
        sec_groups = mid_pool["available_prefixes"] if second_side == "prefix" else mid_pool["available_suffixes"]
        sec_total = mid_pool["prefix_total_weight"] if second_side == "prefix" else mid_pool["suffix_total_weight"]

        if second_non_veiled:
            sec_harvest, _sec_fossil = _detect_craft_tag_hint(second_non_veiled)
            sec_desc = " + ".join(_mod_label(m) for m in second_non_veiled)
            sec_chances = [_lookup_mod_hit_chance(sec_groups, sec_total, m)[1] for m in second_non_veiled]
            sec_valid = [c for c in sec_chances if c > 0]
            sec_combined = round(math.prod(c / 100.0 for c in sec_valid) * 100.0, 3) if sec_valid else None

            steps.append(
                _step(
                    step_no,
                    f"Travar {first_label} ({lock_craft})",
                    "Metacraft (Crafting Bench — 2 Divines)",
                    (
                        f"Com os {first_label.lower()} prontos e pelo menos 1 slot aberto em {second_label.lower()}, "
                        f"aplique '{lock_craft}' na Crafting Bench (2 Divines). "
                        f"Se os 3 {second_label.lower()} estiverem cheios, use Orb of Annulment antes para tentar abrir 1 vaga."
                    ),
                    tip=matron_tip,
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
                            f"Use {sec_harvest} na Horticrafting Station para manter os {first_label.lower()} travados "
                            f"e rolar {sec_desc} nos {second_label.lower()}."
                        ),
                        chance_pct=sec_combined,
                        expected_attempts=_expected_attempts(sec_combined) if sec_combined else None,
                    )
                )
                step_no += 1
            else:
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
                        f"Bloqueie o mod indesejado de maior peso na Crafting Bench e aplique Exalted Orb para buscar {sec_desc}.",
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
                        f"Aplique '{lock_craft}' na Bench e use um Veiled Exalted Orb para tentar adicionar o mod veiled em {second_label.lower()}. "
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
                tip="Antes de gastar Exalted Orb em qualquer slot aberto restante, sempre use Bench Block na Crafting Bench.",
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
                    "Finalize de forma segura aplicando 'Can have up to 3 Crafted Modifiers' (Multimod — 2 Divines) "
                    "+ 2 afixos garantidos na Crafting Bench, ou aplique Bench Block + Exalted Orb e feche o último slot na Bench."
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
                f"Deixe este último slot de {open_side} para a Crafting Bench (ex.: Vida, Resistência, Attack/Cast Speed ou Conversão) — barato e 100% garantido.",
            )
        )
        step_no += 1

    # Build Method 1 & Method 2 (Recombinator)
    methods.append(
        {
            "id": "primary",
            "title": f"Método 1: {strategy}",
            "badge": "Melhor custo-benefício",
            "summary": (
                "É o método mais direto, previsível e barato quando você pode travar 1 afixo na base (ou usar Essência/Awakener) e finalizar com Crafting Bench."
            ),
            "strategy": strategy,
            "steps": steps,
        }
    )

    if len(first_mods) >= 2 or len(all_targets) >= 2:
        methods.append(
            _build_recombinator_method(
                base_display=base_display,
                resolved_class=resolved_class,
                recommended_ilvl=recommended_ilvl,
                max_safe_ilvl=max_safe_ilvl,
                first_side=first_side,
                first_mods=first_mods,
                second_mods=second_mods,
                bench_mods=bench_mods,
                req_influences=req_influences,
                max_p=max_p,
                max_s=max_s,
            )
        )

    # Build "Por que evitar outros caminhos"
    if len(first_mods) >= 3 and not req_influences:
        avoid_methods.append(
            {
                "method": "Essência pura (sem fratura) ou Fósseis",
                "reason": "Sem um afixo travado por fratura, acertar dois outros mods específicos simultaneamente tem probabilidade muito baixa e o custo esperado sobe rápido.",
            }
        )
    if is_tri_ele_weapon or meta.get("category") == "weapon":
        avoid_methods.append(
            {
                "method": "Rog (Expedition)",
                "reason": "Funciona bem no início da liga para gerar armas baratas, mas depende do RNG das janelas de craft e não serve para mirar uma base específica com controle de custos.",
            }
        )
    if req_influences:
        avoid_methods.append(
            {
                "method": "Fracturing Orb",
                "reason": "No Path of Exile 1 não é possível aplicar Fracturing Orb em itens com influência (Shaper/Elder/Conquerors).",
            }
        )
    if max_req_level is not None and max_req_level > 0:
        avoid_methods.append(
            {
                "method": "Bases com ilvl alto (84–86)",
                "reason": f"Usar base com ilvl acima de {max_safe_ilvl} inclui mods de nível alto no pool que elevam o Level Requirement do item acima de {max_req_level}.",
            }
        )
    if not avoid_methods:
        avoid_methods.append(
            {
                "method": "Chaos Spam puro",
                "reason": "Rolar o item inteiro no Chaos Orb sem Essência, Harvest ou Fratura dilui todas as chances contra o pool completo e desperdiça currency.",
            }
        )

    alternatives.append(
        "Dica de economia com Crafting Bench: sempre verifique se algum afixo-alvo (Resistência, Atributo, Vida, Conversão ou Attack/Cast Speed) pode ficar por último na Crafting Bench, e lembre que qualquer Resistência Elemental pode ser trocada na Harvest."
    )
    if not req_influences and resolved_class in {"Helmet", "Body Armour", "Gloves", "Boots"}:
        alternatives.append(
            "Alternativa Eldritch (mais barata que Metacraft): aplique 1 Eldritch Ember/Ichor para tornar o item dominante em Searing Exarch ou Eater of Worlds e use Eldritch Chaos / Eldritch Exalted / Eldritch Annulment para rolar prefixos ou sufixos separadamente sem pagar 2 Divines."
        )

    return {
        "item_class": resolved_class,
        "base_name": base_display,
        "min_item_level": recommended_ilvl,
        "recommended_ilvl": recommended_ilvl,
        "max_safe_ilvl": max_safe_ilvl,
        "item_equip_level": item_equip_level,
        "ilvl_reason": ilvl_reason,
        "detected_influences": req_influences,
        "strategy": strategy,
        "warnings": warnings,
        "steps": steps,
        "methods": methods,
        "avoid_methods": avoid_methods,
        "alternatives": alternatives,
    }
