"""Compute real economy cost metrics and Monte Carlo simulations for multi-method craft plans."""

from __future__ import annotations

from fractions import Fraction
from typing import Any

from src.economy import EconomySnapshot
from src.math_engine import MonteCarloStage, simulate_pipeline_monte_carlo


def _infer_step_currency(method: str) -> tuple[str, Fraction]:
    """Map a plan step's method label to (primary_currency_name, quantity_per_attempt)."""
    low = method.lower()
    if "fractur" in low:
        return "Fracturing Orb", Fraction(1, 1)
    if "awakener" in low:
        return "Awakener's Orb", Fraction(1, 1)
    if "recombinator" in low:
        return "Chaos Orb", Fraction(8, 1)
    if "veiled" in low and "cannot be changed" in low:
        return "Veiled Exalted Orb+Metacraft", Fraction(1, 1)
    if "veiled" in low:
        return "Veiled Exalted Orb", Fraction(1, 1)
    if "1 prefix" in low or "1 suffix" in low:
        return "Divine Orb", Fraction(1, 1)
    if "2 prefix" in low or "2 suffix" in low or "multimod" in low or "3 crafted" in low:
        return "Divine Orb", Fraction(2, 1)
    if "metacraft" in low or "cannot be changed" in low:
        return "Divine Orb", Fraction(4, 1)
    if "eldritch chaos" in low:
        return "Eldritch Chaos Orb", Fraction(1, 1)
    if "hollow" in low or "fóssil" in low or "fossil" in low or "resonator" in low:
        return "Hollow Fossil", Fraction(1, 1)
    if "deafening essence of wrath" in low:
        return "Deafening Essence of Wrath", Fraction(1, 1)
    if "deafening essence of anger" in low:
        return "Deafening Essence of Anger", Fraction(1, 1)
    if "deafening essence of hatred" in low:
        return "Deafening Essence of Hatred", Fraction(1, 1)
    if "essence of desolation" in low:
        return "Essence of Desolation", Fraction(1, 1)
    if "essence of insanity" in low:
        return "Essence of Insanity", Fraction(1, 1)
    if "essence" in low:
        return "Deafening Essence of Wrath", Fraction(1, 1)
    if "alteration" in low:
        return "Orb of Alteration", Fraction(1, 1)
    if "augmentation" in low:
        return "Orb of Augmentation", Fraction(1, 1)
    if "regal" in low:
        return "Regal Orb", Fraction(1, 1)
    if "exalted" in low:
        return "Exalted Orb", Fraction(1, 1)
    if "harvest" in low:
        return "Chaos Orb", Fraction(6, 1)
    if "instilling" in low or "enkindling" in low:
        return "Instilling Orb", Fraction(1, 1)
    if "bench" in low:
        return "Chaos Orb", Fraction(4, 1)
    return "Chaos Orb", Fraction(0, 1)


def _cost_per_attempt(currency_key: str, qty: Fraction, economy: EconomySnapshot | None) -> Fraction | None:
    if economy is None:
        return None
    if qty == 0:
        return Fraction(0, 1)
    if currency_key == "Veiled Exalted Orb+Metacraft":
        div_c = economy.get_chaos("Divine Orb")
        veiled_c = economy.get_chaos("Veiled Exalted Orb") or economy.get_chaos("Veiled Orb")
        if div_c is None or veiled_c is None:
            return None
        return div_c * Fraction(4, 1) + veiled_c
    unit = economy.get_chaos(currency_key)
    if unit is None:
        return None
    return unit * qty


def _compute_steps_metrics(
    steps: list[dict[str, Any]],
    economy: EconomySnapshot | None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    steps_out: list[dict[str, Any]] = []
    total_attempts = 0.0
    total_cost_chaos = Fraction(0, 1)
    all_priced = economy is not None
    breakdown_map: dict[str, dict[str, Any]] = {}
    combined_prob = 1.0
    has_prob = False

    for step in steps:
        s = dict(step)
        chance = s.get("chance_pct")
        attempts = s.get("expected_attempts")
        if isinstance(chance, (int, float)) and chance > 0:
            has_prob = True
            combined_prob *= min(1.0, float(chance) / 100.0)
        eff_attempts = float(attempts) if isinstance(attempts, (int, float)) and attempts > 0 else 1.0
        total_attempts += eff_attempts

        currency_key, qty = _infer_step_currency(str(s.get("method", "")))
        unit_cost = _cost_per_attempt(currency_key, qty, economy)

        if unit_cost is not None:
            step_cost = unit_cost * Fraction(str(round(eff_attempts, 2)))
            total_cost_chaos += step_cost
            s["cost_per_attempt_chaos"] = round(float(unit_cost), 2)
            s["expected_cost_chaos"] = round(float(step_cost), 1)
            if economy and economy.divine_chaos > 0:
                s["expected_cost_divines"] = round(float(step_cost) / economy.divine_chaos, 2)
        elif qty > 0:
            all_priced = False

        if qty > 0:
            if currency_key == "Veiled Exalted Orb+Metacraft":
                for sub_name, sub_qty in (("Divine Orb", 4.0 * eff_attempts), ("Veiled Exalted Orb", eff_attempts)):
                    rec = breakdown_map.setdefault(sub_name, {"name": sub_name, "count": 0.0})
                    rec["count"] = round(rec["count"] + sub_qty, 1)
            else:
                low_m = str(s.get("method", "")).lower()
                display_name = (
                    "Recombinator"
                    if "recombinator" in low_m
                    else "Crafting Bench"
                    if "bench" in low_m
                    else currency_key
                )
                rec = breakdown_map.setdefault(display_name, {"name": display_name, "count": 0.0})
                rec["count"] = round(rec["count"] + float(qty) * eff_attempts, 1)

        steps_out.append(s)

    divine_chaos = economy.divine_chaos if economy else None
    total_chaos_float = round(float(total_cost_chaos), 1) if economy is not None else None
    total_divines_float = (
        round(float(total_cost_chaos) / divine_chaos, 2)
        if (economy is not None and divine_chaos and divine_chaos > 0)
        else None
    )

    metrics = {
        "prices_available": economy is not None,
        "all_steps_priced": all_priced,
        "league": economy.league if economy else None,
        "prices_fetched_at": economy.fetched_at if economy else None,
        "divine_chaos": divine_chaos,
        "total_expected_cost_chaos": total_chaos_float,
        "total_expected_cost_divines": total_divines_float,
        "total_expected_attempts": round(total_attempts, 1),
        "combined_stage_chance_pct": round(combined_prob * 100.0, 2) if has_prob else 100.0,
        "currency_breakdown": list(breakdown_map.values()),
    }
    return steps_out, metrics


def enrich_plan_with_metrics(
    plan: dict[str, Any],
    economy: EconomySnapshot | None,
) -> dict[str, Any]:
    """Attach exact Fraction-based expected costs and breakdowns to a plan and all its methods."""
    enriched = dict(plan)
    steps_out, metrics = _compute_steps_metrics(list(plan.get("steps") or []), economy)
    enriched["steps"] = steps_out
    enriched["metrics"] = metrics

    methods_out: list[dict[str, Any]] = []
    for method in plan.get("methods") or []:
        m_copy = dict(method)
        m_steps, m_metrics = _compute_steps_metrics(list(method.get("steps") or []), economy)
        m_copy["steps"] = m_steps
        m_copy["metrics"] = m_metrics
        methods_out.append(m_copy)
    if methods_out:
        enriched["methods"] = methods_out

    return enriched


def simulate_enriched_plan(
    plan: dict[str, Any],
    *,
    trials: int = 4000,
    seed: int = 33042,
    budget_divines: float | None = None,
) -> dict[str, Any]:
    """Run seeded Monte Carlo simulation directly on an enriched plan (or single method object)."""
    metrics = plan.get("metrics") or {}
    divine_chaos = float(metrics.get("divine_chaos") or 0.0)
    stages: list[MonteCarloStage] = []

    for s in plan.get("steps") or []:
        chance_pct = s.get("chance_pct")
        if isinstance(chance_pct, (int, float)) and chance_pct > 0:
            prob = Fraction(str(round(min(100.0, float(chance_pct)), 4))) / Fraction(100, 1)
        else:
            prob = Fraction(1, 1)
        cost_try = s.get("cost_per_attempt_chaos")
        cost_frac = (
            Fraction(str(round(float(cost_try), 2)))
            if isinstance(cost_try, (int, float)) and cost_try >= 0
            else Fraction(1, 1)
        )
        stages.append(
            MonteCarloStage(
                name=str(s.get("title", "Step")),
                success_prob=prob,
                cost_per_attempt_chaos=cost_frac,
            )
        )

    if not stages:
        raise ValueError("Plano sem etapas para simular.")

    budget_chaos = (budget_divines * divine_chaos) if (budget_divines is not None and divine_chaos > 0) else None
    mc = simulate_pipeline_monte_carlo(stages, trials=trials, seed=seed, budget_chaos=budget_chaos)

    return {
        "trials": mc.trials,
        "seed": mc.seed,
        "divine_chaos": divine_chaos if divine_chaos > 0 else None,
        "mean_chaos": mc.mean_chaos,
        "p50_chaos": mc.p50_chaos,
        "p90_chaos": mc.p90_chaos,
        "p95_chaos": mc.p95_chaos,
        "max_chaos": mc.max_chaos,
        "mean_divines": round(mc.mean_chaos / divine_chaos, 2) if divine_chaos > 0 else None,
        "p50_divines": round(mc.p50_chaos / divine_chaos, 2) if divine_chaos > 0 else None,
        "p90_divines": round(mc.p90_chaos / divine_chaos, 2) if divine_chaos > 0 else None,
        "p95_divines": round(mc.p95_chaos / divine_chaos, 2) if divine_chaos > 0 else None,
        "success_within_budget_pct": mc.success_within_budget_pct,
    }
