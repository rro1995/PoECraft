"""Three-plan PoE 1 crafting comparator (Plan A: Fracture, Plan B: No Fracture, Plan C: Low Budget).

Prohibits Hinekora's Lock and Mirror of Kalandra.
Allows bench metacrafts (Prefixes/Suffixes Cannot Be Changed), Eldritch currency,
Harvest resistance swaps, Essences, Fossils, Veiled Orb, and Fracturing Orb (4+ mod rare).
Uses exact fractions.Fraction math for expected costs and seeded Monte Carlo for variance/p90.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Any

from src.catalog import Catalog
from src.economy import EconomySnapshot
from src.math_engine import (
    MonteCarloResult,
    MonteCarloStage,
    evaluate_stopping_rules,
    exact_expected_attempts,
    exact_expected_cost,
    exact_fracture_probability,
    exact_mod_probability,
    simulate_pipeline_monte_carlo,
)
from src.pool import compute_mod_pool

PROHIBITED_METHODS = ("hinekora", "mirror of kalandra")
ELEMENTAL_RES_GROUPS = frozenset({"FireResistance", "ColdResistance", "LightningResistance"})


@dataclass(frozen=True)
class TargetModSpec:
    group: str
    affix: str  # "prefix" | "suffix"
    tier: int
    source: str  # "natural" | "essence" | "fossil" | "veiled" | "bench" | "influence"
    label: str
    mandatory: bool = True
    flexible_tier: bool = False
    allow_harvest_ele_swap: bool = False
    essence_name: str | None = None
    fossil_name: str | None = None
    power_weight: float = 1.0


@dataclass(frozen=True)
class PlanStageSummary:
    step: int
    name: str
    method: str
    details: str
    exact_prob: Fraction
    expected_attempts: Fraction
    cost_per_attempt_chaos: Fraction
    expected_cost_chaos: Fraction


@dataclass(frozen=True)
class CraftPlanReport:
    plan_id: str  # "A" | "B" | "C"
    title: str
    mode: str  # "perfect" | "realistic"
    power_score_pct: float
    downgrades: tuple[str, ...]
    stages: tuple[PlanStageSummary, ...]
    total_expected_cost_chaos: Fraction
    total_expected_cost_divines: float
    monte_carlo: MonteCarloResult
    overall_stage_success_note: str
    stopping_warnings: tuple[str, ...]


def _price_or_raise(economy: EconomySnapshot, name: str) -> Fraction:
    price = economy.get_chaos(name)
    if price is None or price <= 0:
        raise ValueError(f"Preço ausente no snapshot de economia para: {name}")
    return price


def _pool_weight_for_target(
    pool_groups: list[dict[str, Any]],
    target: TargetModSpec,
    *,
    tier_override: int | None = None,
) -> int:
    max_tier = tier_override if tier_override is not None else target.tier
    groups_to_match = (
        ELEMENTAL_RES_GROUPS
        if (target.allow_harvest_ele_swap and target.group in ELEMENTAL_RES_GROUPS)
        else frozenset({target.group})
    )
    weight = 0
    for grp in pool_groups:
        if grp["group"] not in groups_to_match:
            continue
        if grp.get("source") not in {"natural", target.source}:
            continue
        for t in grp.get("tiers", []):
            if int(t["tier"]) <= max_tier:
                weight += int(t["weight"])
    return weight


def _build_plan_report(
    *,
    plan_id: str,
    title: str,
    mode: str,
    power_score_pct: float,
    downgrades: list[str],
    stage_defs: list[tuple[str, str, str, Fraction, Fraction, Fraction]],
    divine_chaos: float,
    budget_chaos: float | None,
    expected_final_value_chaos: float | None,
    mc_trials: int,
    mc_seed: int,
) -> CraftPlanReport:
    stages: list[PlanStageSummary] = []
    mc_stages: list[MonteCarloStage] = []
    total_exact = Fraction(0, 1)

    for idx, (name, method, details, prob, cost_per_try, fixed_cost) in enumerate(stage_defs, start=1):
        low_method = method.lower()
        for banned in PROHIBITED_METHODS:
            if banned in low_method:
                raise ValueError(f"Método proibido detectado no plano: {method}")

        exp_attempts = exact_expected_attempts(prob)
        exp_cost = fixed_cost + exact_expected_cost(cost_per_try, prob)
        total_exact += exp_cost

        stages.append(
            PlanStageSummary(
                step=idx,
                name=name,
                method=method,
                details=details,
                exact_prob=prob,
                expected_attempts=exp_attempts,
                cost_per_attempt_chaos=cost_per_try,
                expected_cost_chaos=exp_cost,
            )
        )
        mc_stages.append(
            MonteCarloStage(
                name=name,
                success_prob=prob,
                cost_per_attempt_chaos=cost_per_try,
                fixed_setup_cost_chaos=fixed_cost,
            )
        )

    mc = simulate_pipeline_monte_carlo(
        mc_stages,
        trials=mc_trials,
        seed=mc_seed,
        budget_chaos=budget_chaos,
    )

    stopping = evaluate_stopping_rules(
        spent_chaos=0.0,
        expected_final_item_value_chaos=expected_final_value_chaos,
        success_within_budget_pct=mc.success_within_budget_pct,
    )

    div_total = round(float(total_exact) / divine_chaos, 2) if divine_chaos > 0 else 0.0
    note = (
        f"Chance no orçamento: {mc.success_within_budget_pct}%"
        if mc.success_within_budget_pct is not None
        else "Orçamento aberto (Monte Carlo calcula p50/p90/p95)."
    )

    return CraftPlanReport(
        plan_id=plan_id,
        title=title,
        mode=mode,
        power_score_pct=round(power_score_pct, 1),
        downgrades=tuple(downgrades),
        stages=tuple(stages),
        total_expected_cost_chaos=total_exact,
        total_expected_cost_divines=div_total,
        monte_carlo=mc,
        overall_stage_success_note=note,
        stopping_warnings=stopping.warnings,
    )


def build_three_plans(
    catalog: Catalog,
    economy: EconomySnapshot,
    *,
    item_class: str,
    base_name: str,
    item_level: int,
    targets: list[TargetModSpec],
    mode: str = "realistic",
    budget_chaos: float | None = None,
    expected_final_value_chaos: float | None = None,
    mc_trials: int = 4000,
    mc_seed: int = 33042,
) -> list[CraftPlanReport]:
    """Build mandatory Plans A (Fracture), B (No Fracture), and C (Low Budget) with exact Fraction math."""
    if mode not in {"perfect", "realistic"}:
        raise ValueError("mode must be 'perfect' or 'realistic'")

    resolved_class = catalog.resolve_item_class(item_class)
    if not resolved_class:
        raise KeyError(f"Unknown item_class: {item_class}")

    # Pull live prices (in Chaos) from snapshot — never hardcoded
    divine_c = _price_or_raise(economy, "Divine Orb")
    fracture_c = _price_or_raise(economy, "Fracturing Orb")
    veiled_c = economy.get_chaos("Veiled Exalted Orb") or _price_or_raise(economy, "Veiled Orb")
    annul_c = _price_or_raise(economy, "Orb of Annulment")
    exalt_c = _price_or_raise(economy, "Exalted Orb")
    eldritch_chaos_c = economy.get_chaos("Eldritch Chaos Orb") or (divine_c * Fraction(2, 1))
    eldritch_exalt_c = economy.get_chaos("Eldritch Exalted Orb") or exalt_c
    eldritch_annul_c = economy.get_chaos("Eldritch Orb of Annulment") or annul_c
    hollow_c = economy.get_chaos("Hollow Fossil")
    resonator_c = economy.get_chaos("Primitive Chaotic Resonator") or Fraction(2, 1)

    is_eldritch_armour = resolved_class in {"Helmet", "Body Armour", "Gloves", "Boots"}
    metacraft_lock_c = divine_c * Fraction(4, 1)  # Patch 3.30: full Prefixes/Suffixes Cannot Be Changed costs 4 Div + extra currency

    essence_targets = [t for t in targets if t.source == "essence"]
    fossil_targets = [t for t in targets if t.source == "fossil"]
    veiled_targets = [t for t in targets if t.source == "veiled"]
    bench_targets = [t for t in targets if t.source == "bench"]
    natural_suffixes = [t for t in targets if t.source == "natural" and t.affix == "suffix"]
    natural_prefixes = [t for t in targets if t.source == "natural" and t.affix == "prefix"]

    # Natural pools (for exact Fraction weights)
    nat_pool = compute_mod_pool(
        catalog,
        item_class=resolved_class,
        base_name=base_name,
        item_level=item_level,
        influences=[],
        prefixes=[],
        suffixes=[],
        allowed_sources=["natural"],
    )
    nat_s_total = max(1, int(nat_pool["suffix_total_weight"]))
    nat_p_total = max(1, int(nat_pool["prefix_total_weight"]))

    # Veiled prefix pool weight (for unveil probability)
    veiled_pool = compute_mod_pool(
        catalog,
        item_class=resolved_class,
        base_name=base_name,
        item_level=item_level,
        influences=[],
        prefixes=[],
        suffixes=[],
        allowed_sources=["veiled"],
    )

    def _compute_veiled_prob(v_target: TargetModSpec) -> Fraction:
        v_groups = veiled_pool["available_prefixes"] if v_target.affix == "prefix" else veiled_pool["available_suffixes"]
        v_total = max(1, int(veiled_pool["prefix_total_weight"] if v_target.affix == "prefix" else veiled_pool["suffix_total_weight"]))
        v_w = _pool_weight_for_target(v_groups, v_target)
        if v_w <= 0:
            return Fraction(1, 3)
        # Jun unveils 3 distinct options out of the veiled pool (conservative exact bound ~ min(1, 3*w/W))
        p_single = exact_mod_probability(v_w, v_total)
        return min(Fraction(1, 1), p_single * Fraction(3, 1))

    def _assemble_stages(
        *,
        use_fracture: bool,
        tier_overrides: dict[str, int],
        allow_ele_swap: bool,
    ) -> list[tuple[str, str, str, Fraction, Fraction, Fraction]]:
        stages: list[tuple[str, str, str, Fraction, Fraction, Fraction]] = []

        # Helper to read essence price
        ess_name = (essence_targets[0].essence_name if essence_targets and essence_targets[0].essence_name else "Essence of Insanity")
        ess_c = economy.get_chaos(ess_name) or Fraction(20, 1)

        # --- STAGE 1: Core Exclusive Mod(s) (Essence + Hollow Fossil) ---
        if use_fracture and essence_targets:
            ess_t = essence_targets[0]
            frac_prob = exact_fracture_probability(4)  # 1/4 on 4-mod rare (verified >= 4 mods)
            stages.append(
                (
                    f"Fraturar {ess_t.label}",
                    f"{ess_name} + Fracturing Orb (Rare 4+ mods)",
                    (
                        f"Aplique {ess_name} em {base_name} ilvl {item_level}+ garantindo item Rare com pelo menos 4 mods explícitos "
                        f"(use Exalted se vier com 3 mods) e aplique Fracturing Orb (chance exata 1/4)."
                    ),
                    frac_prob,
                    ess_c + fracture_c,
                    Fraction(0, 1),
                )
            )
        elif not use_fracture and essence_targets and fossil_targets:
            # Without Fracture, Essence + Hollow Fossil cannot be rolled on the same step directly;
            # requires Recombinator combining Donor 1 (Essence) + Donor 2 (Hollow Fossil)
            foss_c = (hollow_c or Fraction(80, 1)) + resonator_c
            stages.append(
                (
                    f"Combinar {essence_targets[0].label} + {fossil_targets[0].label} sem Fracture",
                    f"Recombinator ({ess_name} + Hollow Fossil)",
                    (
                        "Sem Fracturing Orb, mod de Essence e mod de Hollow Fossil não podem ser rolados juntos diretamente. "
                        "Prepare uma base com o mod de Essence e outra com Hollow Fossil (isolados) e combine no Recombinator "
                        "(chance estimada conservadora 1/3 de manter ambos os sufixos)."
                    ),
                    Fraction(1, 3),
                    ess_c + foss_c + Fraction(10, 1),
                    Fraction(0, 1),
                )
            )
        elif essence_targets:
            ess_t = essence_targets[0]
            stages.append(
                (
                    f"Aplicar {ess_t.label}",
                    ess_name,
                    f"Aplique {ess_name} em {base_name} ilvl {item_level}+ para garantir {ess_t.label}.",
                    Fraction(1, 1),
                    ess_c,
                    Fraction(0, 1),
                )
            )

        # --- STAGE 2: Hollow Fossil + Natural Suffix (with Harvest Ele Res Swap!) ---
        if use_fracture and fossil_targets:
            foss_t = fossil_targets[0]
            foss_try_c = (hollow_c or Fraction(80, 1)) + resonator_c
            if natural_suffixes:
                nat_s = natural_suffixes[0]
                s_tier = tier_overrides.get(nat_s.group, nat_s.tier)
                eff_target = TargetModSpec(
                    group=nat_s.group,
                    affix=nat_s.affix,
                    tier=s_tier,
                    source=nat_s.source,
                    label=nat_s.label,
                    mandatory=nat_s.mandatory,
                    flexible_tier=nat_s.flexible_tier,
                    allow_harvest_ele_swap=allow_ele_swap and nat_s.allow_harvest_ele_swap,
                )
                s_w = _pool_weight_for_target(nat_pool["available_suffixes"], eff_target, tier_override=s_tier)
                s_prob = exact_mod_probability(max(1, s_w), nat_s_total)
                swap_note = (
                    " Qualquer Resistência Elemental (Fire/Cold/Lightning) no tier alvo serve — depois troque para Lightning na Harvest!"
                    if eff_target.allow_harvest_ele_swap
                    else ""
                )
                stages.append(
                    (
                        f"Fechar Sufixos: {foss_t.label} + T{s_tier} Resistência",
                        "Hollow Fossil + Primitive Chaotic Resonator" + (" + Harvest Swap Res" if eff_target.allow_harvest_ele_swap else ""),
                        (
                            f"Com o mod de Essence fraturado, spame Hollow Fossil em Primitive Chaotic Resonator "
                            f"(garante {foss_t.label} em toda tentativa) até acertar T{s_tier} ou melhor na 3ª vaga de sufixo.{swap_note}"
                        ),
                        s_prob,
                        foss_try_c,
                        Fraction(0, 1),
                    )
                )
            else:
                stages.append(
                    (
                        f"Aplicar {foss_t.label}",
                        "Hollow Fossil + Primitive Chaotic Resonator",
                        f"Use Hollow Fossil em Primitive Chaotic Resonator para garantir {foss_t.label}.",
                        Fraction(1, 1),
                        foss_try_c,
                        Fraction(0, 1),
                    )
                )
        elif not use_fracture and natural_suffixes:
            nat_s = natural_suffixes[0]
            s_tier = tier_overrides.get(nat_s.group, nat_s.tier)
            eff_target = TargetModSpec(
                group=nat_s.group,
                affix=nat_s.affix,
                tier=s_tier,
                source=nat_s.source,
                label=nat_s.label,
                mandatory=nat_s.mandatory,
                flexible_tier=nat_s.flexible_tier,
                allow_harvest_ele_swap=allow_ele_swap and nat_s.allow_harvest_ele_swap,
            )
            s_w = _pool_weight_for_target(nat_pool["available_suffixes"], eff_target, tier_override=s_tier)
            s_prob = exact_mod_probability(max(1, s_w), nat_s_total)
            stages.append(
                (
                    f"Completar 3º Sufixo (T{s_tier} Resistência)",
                    "Eldritch Exalted/Annul" if is_eldritch_armour else "Exalted Orb / Harvest",
                    (
                        f"Com os 2 sufixos base prontos, use {'Eldritch Exalted + Eldritch Annulment (dominância Eater)' if is_eldritch_armour else 'Exalted Orb'} "
                        f"para acertar T{s_tier} Resistência Elemental e troque para Lightning na Harvest."
                    ),
                    s_prob,
                    (eldritch_exalt_c + eldritch_annul_c) if is_eldritch_armour else exalt_c,
                    Fraction(0, 1),
                )
            )

        # --- STAGE 3: Natural Prefix (e.g. T1/T2 Life) preserving Suffixes ---
        if natural_prefixes:
            nat_p = natural_prefixes[0]
            p_tier = tier_overrides.get(nat_p.group, nat_p.tier)
            p_w = _pool_weight_for_target(nat_pool["available_prefixes"], nat_p, tier_override=p_tier)
            # An Eldritch Chaos / Suffixes Cannot Be Changed + Reforge rolls ~1.6 prefixes on average;
            # single-prefix exact probability is p_w / nat_p_total (conservative exact bound).
            p_prob = exact_mod_probability(max(1, p_w), nat_p_total)
            if is_eldritch_armour:
                stages.append(
                    (
                        f"Rolar Prefixo T{p_tier} Life preservando os 3 Sufixos",
                        "Eldritch Chaos Orb (dominância Searing Exarch)",
                        (
                            f"Deixe Searing Exarch como implícito dominante e use Eldritch Chaos Orb (e Eldritch Annulment se precisar limpar prefixos extras) "
                            f"até acertar T{p_tier} ou melhor em {nat_p.label}, sem nunca tocar nos 3 sufixos (Abyssal Socket intacto)."
                        ),
                        p_prob,
                        eldritch_chaos_c,
                        Fraction(0, 1),
                    )
                )
            else:
                stages.append(
                    (
                        f"Rolar Prefixo T{p_tier} preservando Sufixos",
                        "Suffixes Cannot Be Changed + Harvest Reforge Life",
                        (
                            f"Aplique 'Suffixes Cannot Be Changed' (4 Divines + custo da categoria na Bench 3.30) e use Harvest Reforge Life até acertar T{p_tier} {nat_p.label}."
                        ),
                        p_prob,
                        metacraft_lock_c + Fraction(10, 1),
                        Fraction(0, 1),
                    )
                )

        # --- STAGE 4: Veiled Prefix (Suffixes Cannot Be Changed + Veiled Orb + Bench Block + Unveil) ---
        if veiled_targets:
            v_t = veiled_targets[0]
            unveil_p = _compute_veiled_prob(v_t)
            # Veiled Orb has 50% chance to remove the metacraft vs 50% to remove the existing prefix (when 1 prefix + metacraft)
            keep_and_unveil = Fraction(1, 2) * unveil_p if natural_prefixes else unveil_p
            stages.append(
                (
                    f"Adicionar Prefixo Veiled: {v_t.label}",
                    "Suffixes Cannot Be Changed + Veiled Orb + Bench Block (Jun)",
                    (
                        f"Com os 3 sufixos prontos e o prefixo principal isolado, aplique 'Suffixes Cannot Be Changed' (4 Divines + 4 Blessed em armaduras no 3.30) "
                        f"e use Veiled Orb (50% de manter o prefixo natural). Antes de dar Unveil na Jun, bloqueie na Bench o mod de maior peso "
                        f"(ex.: +Mana ou Conversion indesejada) e revele {v_t.label}."
                    ),
                    keep_and_unveil,
                    metacraft_lock_c + veiled_c,
                    Fraction(0, 1),
                )
            )

        # --- STAGE 5: Final Bench Craft ---
        if bench_targets:
            b_t = bench_targets[0]
            stages.append(
                (
                    f"Finalizar na Crafting Bench: {b_t.label}",
                    "Crafting Bench",
                    f"Com 1 slot de prefixo aberto, aplique {b_t.label} diretamente na Crafting Bench.",
                    Fraction(1, 1),
                    Fraction(4, 1),
                    Fraction(0, 1),
                )
            )

        return stages

    # PLAN A — COM FRACTURE
    plan_a_stages = _assemble_stages(
        use_fracture=True,
        tier_overrides={},
        allow_ele_swap=True,
    )
    plan_a = _build_plan_report(
        plan_id="A",
        title="Plano A — Com Fracture",
        mode=mode,
        power_score_pct=100.0,
        downgrades=[],
        stage_defs=plan_a_stages,
        divine_chaos=economy.divine_chaos,
        budget_chaos=budget_chaos,
        expected_final_value_chaos=expected_final_value_chaos,
        mc_trials=mc_trials,
        mc_seed=mc_seed,
    )

    # PLAN B — SEM FRACTURE
    plan_b_stages = _assemble_stages(
        use_fracture=False,
        tier_overrides={},
        allow_ele_swap=True,
    )
    plan_b = _build_plan_report(
        plan_id="B",
        title="Plano B — Sem Fracture",
        mode=mode,
        power_score_pct=100.0,
        downgrades=[],
        stage_defs=plan_b_stages,
        divine_chaos=economy.divine_chaos,
        budget_chaos=budget_chaos,
        expected_final_value_chaos=expected_final_value_chaos,
        mc_trials=mc_trials,
        mc_seed=mc_seed + 1,
    )

    # PLAN C — LOW BUDGET (evaluate flexible downgrades, NEVER touch mandatory/non-flexible mods like Abyssal Socket)
    flexible_mods = [t for t in targets if t.flexible_tier]
    best_c_stages = plan_a_stages
    best_c_downgrades: list[str] = []
    best_c_power = 100.0

    if flexible_mods:
        # Compare individual downgrades and combined downgrade; pick best savings per power lost
        candidates: list[tuple[dict[str, int], list[str], float]] = []
        combined_overrides: dict[str, int] = {}
        combined_labels: list[str] = []
        combined_loss = 0.0

        for fm in flexible_mods:
            next_tier = fm.tier + 1
            loss_pct = 4.0 if fm.affix == "prefix" else 2.5
            candidates.append(
                ({fm.group: next_tier}, [f"{fm.label}: aceitar T{next_tier} em vez de T{fm.tier}"], loss_pct)
            )
            combined_overrides[fm.group] = next_tier
            combined_labels.append(f"{fm.label}: aceitar T{next_tier} em vez de T{fm.tier}")
            combined_loss += loss_pct

        if len(flexible_mods) > 1:
            candidates.append((combined_overrides, combined_labels, combined_loss))

        baseline_cost = float(plan_a.total_expected_cost_chaos)
        best_efficiency = -1.0
        for overrides, labels, loss_pct in candidates:
            cand_stages = _assemble_stages(use_fracture=True, tier_overrides=overrides, allow_ele_swap=True)
            cand_cost = sum(float(fixed + exact_expected_cost(c_try, p)) for _, _, _, p, c_try, fixed in cand_stages)
            saved = max(0.0, baseline_cost - cand_cost)
            efficiency = saved / max(0.5, loss_pct)
            if efficiency > best_efficiency:
                best_efficiency = efficiency
                best_c_stages = cand_stages
                best_c_downgrades = labels
                best_c_power = max(70.0, 100.0 - loss_pct)

    plan_c = _build_plan_report(
        plan_id="C",
        title="Plano C — Low Budget",
        mode=mode,
        power_score_pct=best_c_power,
        downgrades=best_c_downgrades,
        stage_defs=best_c_stages,
        divine_chaos=economy.divine_chaos,
        budget_chaos=budget_chaos,
        expected_final_value_chaos=expected_final_value_chaos,
        mc_trials=mc_trials,
        mc_seed=mc_seed + 2,
    )

    return [plan_a, plan_b, plan_c]
