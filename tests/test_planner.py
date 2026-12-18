"""Unit tests for src/planner.py and POST /api/plan."""

from __future__ import annotations

import unittest
from http import HTTPStatus
from pathlib import Path

from src.catalog import Catalog
from src.parser import parse_item_text
from src.planner import plan_craft
from src.server import PoECraftApp

SCHEMAS_DIR = Path(__file__).resolve().parent.parent / "schemas"
WEB_DIR = Path(__file__).resolve().parent.parent / "web"


class TestCraftPlanner(unittest.TestCase):
    def setUp(self) -> None:
        self.catalog = Catalog(schemas_dir=SCHEMAS_DIR)
        self.app = PoECraftApp(schemas_dir=SCHEMAS_DIR, web_dir=WEB_DIR)

    def test_plan_flask_uses_alt_aug_with_probabilities(self) -> None:
        raw = """Item Class: Utility Flasks
Rarity: Magic
Experimenter's Quicksilver Flask of the Cheetah
--------
Item Level: 85
--------
36% increased Duration
13% increased Movement Speed during Effect"""
        parsed = parse_item_text(raw, self.catalog)
        plan = plan_craft(
            self.catalog,
            item_class=parsed["item_class"],
            base_name=parsed["base_name"],
            item_level=parsed["item_level"],
            prefixes=parsed["prefixes"],
            suffixes=parsed["suffixes"],
        )
        self.assertIn("Alt-Aug", plan["strategy"])
        self.assertGreaterEqual(len(plan["steps"]), 3)
        methods = [s["method"] for s in plan["steps"]]
        self.assertIn("Orb of Alteration", methods)
        self.assertIn("Orb of Augmentation", methods)
        # Ensure real probability was calculated from RePoE weights
        alt_step = next(s for s in plan["steps"] if s["method"] == "Orb of Alteration")
        self.assertGreater(alt_step.get("chance_pct", 0), 0)

    def test_plan_jewel_with_three_mods_suggests_fractured_base(self) -> None:
        raw = """Item Class: Jewels
Rarity: Rare
Gale Shard
Crimson Jewel
--------
Item Level: 83
--------
7% increased maximum Life
8% increased Attack Speed with Swords
+11% to Global Critical Strike Multiplier"""
        parsed = parse_item_text(raw, self.catalog)
        plan = plan_craft(
            self.catalog,
            item_class=parsed["item_class"],
            base_name=parsed["base_name"],
            item_level=parsed["item_level"],
            prefixes=parsed["prefixes"],
            suffixes=parsed["suffixes"],
        )
        self.assertIn("Fraturada", plan["strategy"])
        self.assertGreaterEqual(len(plan["steps"]), 2)

    def test_plan_influenced_sword_uses_metacraft_and_min_ilvl(self) -> None:
        raw = """Item Class: One Hand Swords
Rarity: Rare
Bramble Bite
Eternal Sword
--------
Item Level: 84
--------
175% increased Physical Damage
Adds 28 to 50 Physical Damage
26% increased Attack Speed
--------
Shaper Item"""
        parsed = parse_item_text(raw, self.catalog)
        plan = plan_craft(
            self.catalog,
            item_class=parsed["item_class"],
            base_name=parsed["base_name"],
            item_level=parsed["item_level"],
            influences=parsed["influences"],
            prefixes=parsed["prefixes"],
            suffixes=parsed["suffixes"],
        )
        self.assertGreaterEqual(plan["min_item_level"], 82)
        self.assertTrue(any("Metacraft" in s["method"] for s in plan["steps"]))

    def test_plan_non_influenced_body_armour_includes_eldritch_alternative(self) -> None:
        body_mods = self.catalog.get_mods("Body Armour")
        p1 = body_mods["prefixes"][0]["tiers"][0]
        p2 = body_mods["prefixes"][1]["tiers"][0]
        s1 = body_mods["suffixes"][0]["tiers"][0]
        plan = plan_craft(
            self.catalog,
            item_class="Body Armour",
            base_name="Astral Plate",
            item_level=86,
            prefixes=[p1, p2],
            suffixes=[s1],
        )
        self.assertTrue(any("Eldritch" in alt for alt in plan["alternatives"]))

    def test_api_plan_endpoint(self) -> None:
        status, err = self.app.handle_post_api(
            "/api/plan",
            {"item_class": "Ring", "prefixes": [], "suffixes": []},
        )
        self.assertEqual(status, HTTPStatus.BAD_REQUEST)
        self.assertIn("error", err)

        ring_mods = self.catalog.get_mods("Ring")
        p1 = next(g for g in ring_mods["prefixes"] if g["source"] == "natural")["tiers"][0]
        s1 = next(g for g in ring_mods["suffixes"] if g["source"] == "natural")["tiers"][0]
        status, plan = self.app.handle_post_api(
            "/api/plan",
            {
                "item_class": "Ring",
                "base_name": "Amethyst Ring",
                "item_level": 84,
                "prefixes": [p1],
                "suffixes": [s1],
            },
        )
        self.assertEqual(status, HTTPStatus.OK)
        self.assertGreaterEqual(len(plan["steps"]), 3)

    def test_plan_jewel_two_mods_matches_alt_aug_strategy(self) -> None:
        raw = """Item Class: Jewels
Rarity: Magic
Vivid Crimson Jewel of Potency
--------
Item Level: 83
--------
7% increased maximum Life
+11% to Global Critical Strike Multiplier"""
        parsed = parse_item_text(raw, self.catalog)
        plan = plan_craft(
            self.catalog,
            item_class=parsed["item_class"],
            base_name=parsed["base_name"],
            item_level=parsed["item_level"],
            prefixes=parsed["prefixes"],
            suffixes=parsed["suffixes"],
        )
        self.assertEqual(plan["strategy"], "Alt-Aug (Alteration + Augmentation)")
        self.assertNotIn("Regal", plan["strategy"])
        self.assertNotIn("Exalt", plan["strategy"])

    def test_plan_tri_ele_bow_has_method1_recombinator_matron_warning_and_optimal_ilvl(self) -> None:
        bow_mods = self.catalog.get_mods("Bow")
        fire = next(g for g in bow_mods["prefixes"] if g["group"] == "FireDamage" and g["source"] == "natural")["tiers"][0]
        cold = next(g for g in bow_mods["prefixes"] if g["group"] == "ColdDamage" and g["source"] == "natural")["tiers"][0]
        light = next(g for g in bow_mods["prefixes"] if g["group"] == "LightningDamage" and g["source"] == "natural")["tiers"][0]

        plan = plan_craft(
            self.catalog,
            item_class="Bow",
            base_name="Spine Bow",
            prefixes=[fire, cold, light],
            suffixes=[],
        )
        # Optimal ilvl should be 82 (exact max required_level of T1 ele prefixes), not 86
        self.assertEqual(plan["recommended_ilvl"], 82)
        # Must provide Method 1 (Fracture + Essence) AND Method 2 (Recombinator)
        method_ids = [m["id"] for m in plan["methods"]]
        self.assertEqual(method_ids, ["primary", "recombinator"])
        self.assertIn("Essência Elemental", plan["methods"][0]["title"])
        # Must warn NOT to use Wild Bristle Matron when prefixes are full
        all_tips = " ".join(s.get("tip", "") for s in plan["methods"][0]["steps"])
        self.assertIn("Não use Wild Bristle Matron", all_tips)
        # Must include "Por que evitar outros caminhos"
        self.assertGreaterEqual(len(plan["avoid_methods"]), 2)

    def test_wand_max_req_level_22_picks_best_tier_for_equip_level(self) -> None:
        from src.pool import compute_mod_pool, mod_equip_level

        pool = compute_mod_pool(
            self.catalog,
            item_class="Wand",
            base_name="Quartz Wand",
            item_level=None,
            max_req_level=22,
            auto_influences=True,
        )
        # Every returned tier in pool must be equippable at character level <= 22
        for grp in pool["available_prefixes"] + pool["available_suffixes"]:
            for t in grp["tiers"]:
                self.assertLessEqual(mod_equip_level(t["required_level"]), 22)

        # Even if user passes T1 Fire Damage, planner caps it to best tier equippable at level 22
        wand_mods = self.catalog.get_mods("Wand")
        t1_fire = next(g for g in wand_mods["prefixes"] if g["group"] == "FireDamage" and g["source"] == "natural")["tiers"][0]
        plan = plan_craft(
            self.catalog,
            item_class="Wand",
            base_name="Imbued Wand",  # drop_level 59 -> should auto-suggest <= 22 base
            max_req_level=22,
            prefixes=[t1_fire],
            suffixes=[],
        )
        self.assertLessEqual(plan["item_equip_level"], 22)
        self.assertEqual(plan["max_safe_ilvl"], 28)
        self.assertLessEqual(plan["recommended_ilvl"], 28)
        self.assertNotEqual(plan["base_name"], "Imbued Wand")

    def test_auto_detects_influence_from_chosen_mod(self) -> None:
        sword_mods = self.catalog.get_mods("One Hand Sword")
        shaper_p = next(g for g in sword_mods["prefixes"] if g.get("influence") == "shaper")["tiers"][0]

        # Note: influences=[] passed explicitly -> planner must auto-detect "shaper" from the mod!
        plan = plan_craft(
            self.catalog,
            item_class="One Hand Sword",
            base_name="Eternal Sword",
            influences=[],
            prefixes=[shaper_p],
            suffixes=[],
        )
        self.assertEqual(plan["detected_influences"], ["shaper"])
        self.assertTrue(any("Fracturing Orb" in av["method"] for av in plan["avoid_methods"]))

    def test_plan_honour_nails_never_uses_essence_or_alt_for_abyssal_socket(self) -> None:
        raw = """Item Class: Gloves
Rarity: Rare
Honour Nails
Phantom Mitts
--------
Quality: +30% (augmented)
Evasion Rating: 307 (augmented)
Energy Shield: 61 (augmented)
--------
Requirements:
Level: 84
Dex: 80
Int: 80
--------
Sockets: G-R-R A
--------
Item Level: 85
--------
25% chance to Unnerve Enemies for 4 seconds on Hit
35% of Physical Damage Converted to Cold Damage
--------
Has 1 Abyssal Socket
+129 to maximum Life
+48% to Lightning Resistance
35% of Physical Damage Converted to Fire Damage
5% increased Attack and Cast Speed for each Enemy within 6 metres, up to a maximum of 30%
25% of Physical Damage Converted to Lightning Damage
Searing Exarch Item
Eater of Worlds Item
--------
Fractured Item"""
        parsed = parse_item_text(raw, self.catalog)
        # 25% Phys to Lightning must be parsed as bench, 35% Fire as veiled, +48% Lightning Res as natural
        p_sources = {m["source"] for m in parsed["prefixes"]}
        s_sources = {m["source"] for m in parsed["suffixes"]}
        self.assertEqual(p_sources, {"natural", "veiled", "bench"})
        self.assertEqual(s_sources, {"fossil", "natural", "essence"})

        plan = plan_craft(
            self.catalog,
            item_class=parsed["item_class"],
            base_name=parsed["base_name"],
            item_level=parsed["item_level"],
            influences=parsed["influences"],
            prefixes=parsed["prefixes"],
            suffixes=parsed["suffixes"],
        )
        m1_steps = plan["methods"][0]["steps"]
        m1_methods = " | ".join(s["method"] for s in m1_steps)
        self.assertIn("Essence of Desolation + Fracturing Orb", m1_methods)
        self.assertIn("Hollow Fossil", m1_methods)
        self.assertIn("Eldritch Chaos Orb", m1_methods)
        self.assertIn("Veiled Exalted Orb", m1_methods)
        self.assertIn("Crafting Bench", m1_methods)
        # Ensure Method 2 (Recombinator) warns about 2 exclusive mods and mentions Hollow Fossil
        m2 = plan["methods"][1]
        self.assertIn("Hollow Fossil", m2["steps"][0]["details"])


if __name__ == "__main__":
    unittest.main()
