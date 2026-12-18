"""Unit tests (stdlib unittest + pytest compatible) for Fraction math, Monte Carlo, economy cache, session JSON, and 3-plan builder."""

from __future__ import annotations

import tempfile
import unittest
from fractions import Fraction
from http import HTTPStatus
from pathlib import Path

from src.catalog import Catalog
from src.config import AppConfig, DatasetMetadata, load_config
from src.economy import EconomyClient, build_manual_snapshot
from src.math_engine import (
    MonteCarloStage,
    evaluate_stopping_rules,
    exact_annul_hit_probability,
    exact_bench_block_probability,
    exact_expected_attempts,
    exact_expected_cost,
    exact_fracture_probability,
    exact_mod_probability,
    simulate_pipeline_monte_carlo,
)
from src.server import PoECraftApp
from src.session import CraftSession, PriceRecord, load_session, record_step_result, save_session
from src.three_plans import TargetModSpec, build_three_plans

SCHEMAS_DIR = Path(__file__).resolve().parent.parent / "schemas"


class TestMathAndPlans(unittest.TestCase):
    def test_exact_fraction_math_hand_calculated(self) -> None:
        p = exact_mod_probability(1000, 25000)
        self.assertEqual(p, Fraction(1, 25))
        self.assertEqual(exact_expected_attempts(p), Fraction(25, 1))
        self.assertEqual(exact_expected_cost(Fraction(20, 1), p), Fraction(500, 1))

        p_blocked = exact_bench_block_probability(1000, 25000, 5000)
        self.assertEqual(p_blocked, Fraction(1, 20))

        with self.assertRaises(ValueError):
            exact_fracture_probability(3)
        self.assertEqual(exact_fracture_probability(4), Fraction(1, 4))
        self.assertEqual(exact_annul_hit_probability(4, 1), Fraction(1, 4))

    def test_monte_carlo_reproducible_with_fixed_seed(self) -> None:
        stages = [
            MonteCarloStage("Fracture", Fraction(1, 4), Fraction(100, 1)),
            MonteCarloStage("Suffix", Fraction(1, 10), Fraction(50, 1)),
        ]
        r1 = simulate_pipeline_monte_carlo(stages, trials=1000, seed=12345, budget_chaos=1000.0)
        r2 = simulate_pipeline_monte_carlo(stages, trials=1000, seed=12345, budget_chaos=1000.0)
        self.assertEqual(r1, r2)
        self.assertLessEqual(r1.p50_chaos, r1.p90_chaos)
        self.assertLessEqual(r1.p90_chaos, r1.p95_chaos)
        self.assertLessEqual(r1.p95_chaos, r1.max_chaos)
        self.assertIsNotNone(r1.success_within_budget_pct)
        assert r1.success_within_budget_pct is not None
        self.assertGreaterEqual(r1.success_within_budget_pct, 0.0)
        self.assertLessEqual(r1.success_within_budget_pct, 100.0)

    def test_stopping_rules(self) -> None:
        res = evaluate_stopping_rules(
            spent_chaos=600.0,
            expected_final_item_value_chaos=1000.0,
            success_within_budget_pct=3.5,
            next_action_irreversible=True,
        )
        self.assertTrue(res.should_stop_and_resell)
        self.assertTrue(res.is_unviable_for_budget)
        self.assertEqual(len(res.warnings), 3)

    def test_economy_client_respects_15min_cache_without_refetch(self) -> None:
        calls: list[str] = []

        def fake_fetcher(url: str) -> dict[str, object]:
            calls.append(url)
            if "index-state" in url:
                return {"economyLeagues": [{"name": "TestLeague"}]}
            return {
                "items": [{"id": "divine", "name": "Divine Orb"}],
                "lines": [{"id": "divine", "primaryValue": 200.0}],
            }

        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig(
                league=None,
                http_timeout_seconds=5.0,
                cache_ttl_seconds=900,
                max_retries=1,
                retry_backoff_seconds=0.1,
                user_agent="TestAgent/1.0",
                cache_dir=Path(tmp) / "cache",
                sessions_dir=Path(tmp) / "sessions",
                schemas_dir=SCHEMAS_DIR,
                dataset_metadata=DatasetMetadata("test", "3.30", "2026-12-18"),
                monte_carlo_trials=500,
                monte_carlo_seed=1,
            )
            client = EconomyClient(config=cfg, fetcher=fake_fetcher)
            snap1 = client.get_snapshot()
            calls_after_first = len(calls)
            snap2 = client.get_snapshot()
            self.assertEqual(snap1.league, "TestLeague")
            self.assertEqual(snap2.divine_chaos, 200.0)
            self.assertEqual(len(calls), calls_after_first)

    def test_session_persistence_and_manual_tracking(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sess = CraftSession(
                session_id="honour-nails-01",
                league="Covens",
                item_class="Gloves",
                base_name="Phantom Mitts",
                item_level=85,
                plan_name="Plano A",
                budget_chaos=30000.0,
                expected_final_value_chaos=10000.0,
                prices_used=[PriceRecord("Divine Orb", 240.0, "test", "2026-12-18T14:00:00+00:00")],
            )
            assess1 = record_step_result(
                sess, method="Fracturing Orb", outcome="hit", cost_chaos=1500.0, notes="Hit Essence"
            )
            self.assertFalse(assess1.should_stop_and_resell)
            self.assertEqual(sess.current_stage, 2)

            assess2 = record_step_result(sess, method="Eldritch Chaos", outcome="miss", cost_chaos=4000.0)
            self.assertTrue(assess2.should_stop_and_resell)
            self.assertEqual(sess.status, "stop_recommended")

            saved_path = save_session(sess, sessions_dir=tmp)
            loaded = load_session(saved_path)
            self.assertEqual(loaded.session_id, "honour-nails-01")
            self.assertEqual(loaded.accumulated_cost_chaos, 5500.0)
            self.assertEqual(len(loaded.history), 2)

            with self.assertRaises(ValueError):
                record_step_result(sess, method="Test", outcome="invalid_outcome", cost_chaos=10.0)

    def test_build_three_plans_for_honour_nails_prohibits_hinekora_and_keeps_abyssal_socket(self) -> None:
        catalog = Catalog(schemas_dir=SCHEMAS_DIR)
        econ = build_manual_snapshot(
            "Covens",
            {
                "Divine Orb": 240.0,
                "Fracturing Orb": 1400.0,
                "Veiled Orb": 1200.0,
                "Orb of Annulment": 10.0,
                "Exalted Orb": 15.0,
                "Eldritch Chaos Orb": 75.0,
                "Eldritch Exalted Orb": 35.0,
                "Eldritch Orb of Annulment": 35.0,
                "Hollow Fossil": 85.0,
                "Primitive Chaotic Resonator": 2.0,
                "Essence of Insanity": 25.0,
            },
        )
        targets = [
            TargetModSpec(
                "IncreasedAttackSpeed",
                "suffix",
                1,
                "essence",
                "Attack/Cast Speed per Enemy (Essence)",
                mandatory=True,
                essence_name="Essence of Insanity",
            ),
            TargetModSpec(
                "AbyssJewelSocket",
                "suffix",
                1,
                "fossil",
                "Has 1 Abyssal Socket",
                mandatory=True,
                flexible_tier=False,
                fossil_name="Hollow Fossil",
            ),
            TargetModSpec(
                "LightningResistance",
                "suffix",
                1,
                "natural",
                "T1 Lightning Resistance",
                mandatory=True,
                flexible_tier=True,
                allow_harvest_ele_swap=True,
            ),
            TargetModSpec("IncreasedLife", "prefix", 1, "natural", "T1 maximum Life", mandatory=True, flexible_tier=True),
            TargetModSpec("ConvertPhysicalToFire", "prefix", 1, "veiled", "35% Phys to Fire (Veiled)", mandatory=True),
            TargetModSpec("ConvertPhysicalToLightning", "prefix", 1, "bench", "25% Phys to Lightning (Bench)", mandatory=True),
        ]
        plans = build_three_plans(
            catalog,
            econ,
            item_class="Gloves",
            base_name="Phantom Mitts",
            item_level=85,
            targets=targets,
            mode="realistic",
            budget_chaos=36000.0,
            mc_trials=600,
            mc_seed=33042,
        )
        self.assertEqual([p.plan_id for p in plans], ["A", "B", "C"])
        plan_a, _plan_b, plan_c = plans
        self.assertLess(plan_c.total_expected_cost_chaos, plan_a.total_expected_cost_chaos)
        self.assertTrue(any("Abyssal Socket" in s.name or "Abyssal Socket" in s.details for s in plan_c.stages))
        for plan in plans:
            for stage in plan.stages:
                self.assertNotIn("hinekora", stage.method.lower())
                self.assertNotIn("mirror of kalandra", stage.method.lower())

    def test_load_config_reads_external_json(self) -> None:
        cfg = load_config("config/poecraft.json")
        self.assertGreaterEqual(cfg.cache_ttl_seconds, 900)
        self.assertTrue(cfg.dataset_metadata.poe_patch.startswith("3.30"))

    def test_plan_metrics_and_simulate_endpoint(self) -> None:
        app = PoECraftApp(schemas_dir=SCHEMAS_DIR, enable_economy=False)
        ring_mods = app.catalog.get_mods("Ring")
        p1 = next(g for g in ring_mods["prefixes"] if g["source"] == "natural")["tiers"][0]
        s1 = next(g for g in ring_mods["suffixes"] if g["source"] == "natural")["tiers"][0]

        status, plan = app.handle_post_api(
            "/api/plan",
            {"item_class": "Ring", "base_name": "Amethyst Ring", "item_level": 84, "prefixes": [p1], "suffixes": [s1]},
        )
        self.assertEqual(status, HTTPStatus.OK)
        self.assertIn("metrics", plan)
        self.assertGreaterEqual(plan["metrics"]["total_expected_attempts"], 1.0)

        sim_status, sim = app.handle_post_api("/api/simulate", {"plan": plan, "trials": 500, "seed": 42})
        self.assertEqual(sim_status, HTTPStatus.OK)
        self.assertEqual(sim["trials"], 500)
        self.assertLessEqual(sim["p50_chaos"], sim["p90_chaos"])
        self.assertLessEqual(sim["p90_chaos"], sim["p95_chaos"])


if __name__ == "__main__":
    unittest.main()
