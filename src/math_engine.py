"""Pure mathematical functions for PoE 1 crafting probabilities, exact Fraction costs, and seeded Monte Carlo."""

from __future__ import annotations

import random
from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class MonteCarloStage:
    name: str
    success_prob: Fraction
    cost_per_attempt_chaos: Fraction
    fixed_setup_cost_chaos: Fraction = Fraction(0, 1)


@dataclass(frozen=True)
class MonteCarloResult:
    trials: int
    seed: int
    mean_chaos: float
    p50_chaos: float
    p90_chaos: float
    p95_chaos: float
    max_chaos: float
    success_within_budget_pct: float | None


@dataclass(frozen=True)
class StoppingRuleAssessment:
    should_stop_and_resell: bool
    is_unviable_for_budget: bool
    warnings: tuple[str, ...]


def exact_mod_probability(target_weight: int, total_weight: int) -> Fraction:
    """Exact probability of rolling a target mod weight from a pool of total_weight."""
    if target_weight < 0 or total_weight <= 0:
        raise ValueError(f"Invalid weights: target={target_weight}, total={total_weight}")
    if target_weight > total_weight:
        raise ValueError(f"target_weight ({target_weight}) cannot exceed total_weight ({total_weight})")
    return Fraction(target_weight, total_weight)


def exact_bench_block_probability(target_weight: int, total_weight: int, blocked_weight: int) -> Fraction:
    """Exact probability after removing blocked_weight from the pool via Crafting Bench."""
    if blocked_weight < 0 or blocked_weight >= total_weight:
        raise ValueError(f"Invalid blocked_weight={blocked_weight} for total_weight={total_weight}")
    return exact_mod_probability(target_weight, total_weight - blocked_weight)


def exact_expected_attempts(prob: Fraction) -> Fraction:
    """Exact expected number of geometric trials (1 / p) until first success."""
    if prob <= 0 or prob > 1:
        raise ValueError(f"Probability must be in (0, 1], got {prob}")
    return Fraction(1, 1) / prob


def exact_expected_cost(cost_per_attempt: Fraction, prob: Fraction) -> Fraction:
    """Exact expected cost = cost_per_attempt / prob."""
    if cost_per_attempt < 0:
        raise ValueError(f"cost_per_attempt must be >= 0, got {cost_per_attempt}")
    return cost_per_attempt * exact_expected_attempts(prob)


def exact_fracture_probability(num_explicit_mods: int) -> Fraction:
    """Fracturing Orb requires a Rare item with at least 4 explicit mods (chance = 1 / N)."""
    if num_explicit_mods < 4:
        raise ValueError("Fracturing Orb só pode ser aplicado em item Rare com pelo menos 4 mods explícitos.")
    return Fraction(1, num_explicit_mods)


def exact_annul_hit_probability(num_explicit_mods: int, unwanted_mods: int = 1) -> Fraction:
    """Orb of Annulment removes a uniformly random explicit mod (chance = unwanted / N)."""
    if num_explicit_mods <= 0 or unwanted_mods <= 0 or unwanted_mods > num_explicit_mods:
        raise ValueError(f"Invalid annulment counts: mods={num_explicit_mods}, unwanted={unwanted_mods}")
    return Fraction(unwanted_mods, num_explicit_mods)


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    idx = min(len(sorted_values) - 1, max(0, int((pct / 100.0) * (len(sorted_values) - 1))))
    return sorted_values[idx]


def simulate_pipeline_monte_carlo(
    stages: list[MonteCarloStage],
    *,
    trials: int = 4000,
    seed: int = 33042,
    budget_chaos: float | None = None,
) -> MonteCarloResult:
    """Run reproducible seeded Monte Carlo simulation of a multi-stage crafting pipeline."""
    if trials <= 0:
        raise ValueError("trials must be > 0")
    if not stages:
        raise ValueError("stages must not be empty")

    rng = random.Random(seed)
    totals: list[float] = []
    within_budget = 0

    for _ in range(trials):
        total_cost = 0.0
        for stage in stages:
            total_cost += float(stage.fixed_setup_cost_chaos)
            p = float(stage.success_prob)
            if p <= 0.0:
                raise ValueError(f"Stage '{stage.name}' has non-positive probability.")
            if p >= 1.0:
                attempts = 1
            else:
                # Geometric distribution via inverse CDF: ceil(log(1 - U) / log(1 - p))
                # Using direct loop for moderate p or inverse CDF for very small p
                if p >= 0.05:
                    attempts = 1
                    while rng.random() >= p:
                        attempts += 1
                else:
                    import math

                    u = max(1e-12, 1.0 - rng.random())
                    attempts = max(1, math.ceil(math.log(u) / math.log(1.0 - p)))
            total_cost += attempts * float(stage.cost_per_attempt_chaos)

        totals.append(total_cost)
        if budget_chaos is not None and total_cost <= budget_chaos:
            within_budget += 1

    totals.sort()
    mean_val = sum(totals) / len(totals)
    within_pct = round((within_budget / trials) * 100.0, 2) if budget_chaos is not None else None

    return MonteCarloResult(
        trials=trials,
        seed=seed,
        mean_chaos=round(mean_val, 1),
        p50_chaos=round(_percentile(totals, 50.0), 1),
        p90_chaos=round(_percentile(totals, 90.0), 1),
        p95_chaos=round(_percentile(totals, 95.0), 1),
        max_chaos=round(totals[-1], 1),
        success_within_budget_pct=within_pct,
    )


def evaluate_stopping_rules(
    *,
    spent_chaos: float,
    expected_final_item_value_chaos: float | None,
    success_within_budget_pct: float | None,
    next_action_irreversible: bool = False,
) -> StoppingRuleAssessment:
    """Apply Phase 9 stopping rules."""
    warnings: list[str] = []
    should_stop = False
    unviable = False

    if (
        expected_final_item_value_chaos is not None
        and expected_final_item_value_chaos > 0
        and spent_chaos > 0.5 * expected_final_item_value_chaos
    ):
        should_stop = True
        warnings.append(
            f"REGRA DE PARADA: gasto acumulado ({spent_chaos:.1f}c) ultrapassou 50% do valor final esperado "
            f"({expected_final_item_value_chaos:.1f}c). Pare e revenda o item parcial."
        )

    if success_within_budget_pct is not None and success_within_budget_pct < 5.0:
        unviable = True
        warnings.append(
            f"CRAFT INVIÁVEL NO ORÇAMENTO: chance estimada de concluir dentro do orçamento é {success_within_budget_pct:.2f}% "
            "(< 5%). Recomenda-se comprar o item pronto ou rebaixar o alvo (Plano C)."
        )

    if next_action_irreversible:
        warnings.append(
            "AÇÃO IRREVERSÍVEL (ex.: Vaal / Double Corruption / Fracturing Orb): confirme se o pior caso é aceitável antes de prosseguir."
        )

    return StoppingRuleAssessment(
        should_stop_and_resell=should_stop,
        is_unviable_for_budget=unviable,
        warnings=tuple(warnings),
    )
