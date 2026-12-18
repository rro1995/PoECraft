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
        p1 = ring_mods["prefixes"][0]["tiers"][0]
        s1 = ring_mods["suffixes"][0]["tiers"][0]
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


if __name__ == "__main__":
    unittest.main()
