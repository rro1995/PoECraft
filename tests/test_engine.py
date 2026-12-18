"""Unit tests for dynamic Catalog, Parser, Pool, and Server API."""

from __future__ import annotations

import unittest
from http import HTTPStatus
from pathlib import Path

from src.catalog import Catalog
from src.parser import parse_item_text
from src.pool import compute_mod_pool
from src.server import PoECraftApp

SCHEMAS_DIR = Path(__file__).resolve().parent.parent / "schemas"
WEB_DIR = Path(__file__).resolve().parent.parent / "web"


class TestPoECraftEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.catalog = Catalog(schemas_dir=SCHEMAS_DIR)
        self.app = PoECraftApp(schemas_dir=SCHEMAS_DIR, web_dir=WEB_DIR)

    def test_dynamic_catalog_loads_all_classes(self) -> None:
        classes = {c["item_class"] for c in self.catalog.list_classes()}
        self.assertTrue({"One Hand Sword", "Ring", "Jewel", "AbyssJewel", "UtilityFlask"}.issubset(classes))
        self.assertEqual(self.catalog.get_class_limits("One Hand Sword"), (3, 3))
        self.assertEqual(self.catalog.get_class_limits("Jewel"), (2, 2))
        self.assertEqual(self.catalog.get_class_limits("UtilityFlask"), (1, 1))

    def test_parse_weapon_ctrl_c_with_influence(self) -> None:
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
        self.assertEqual(parsed["item_class"], "One Hand Sword")
        self.assertEqual(parsed["base_name"], "Eternal Sword")
        self.assertEqual(parsed["max_prefixes"], 3)
        self.assertEqual(parsed["max_suffixes"], 3)
        self.assertEqual(parsed["influences"], ["shaper"])
        self.assertEqual(len(parsed["prefixes"]), 2)
        self.assertEqual(len(parsed["suffixes"]), 1)
        self.assertEqual(parsed["open_prefixes"], 1)
        self.assertEqual(parsed["open_suffixes"], 2)
        self.assertEqual(parsed["unmatched_lines"], [])

    def test_parse_jewel_and_respect_2_2_limits(self) -> None:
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
        self.assertEqual(parsed["item_class"], "Jewel")
        self.assertEqual(parsed["max_prefixes"], 2)
        self.assertEqual(parsed["max_suffixes"], 2)
        self.assertEqual(len(parsed["prefixes"]), 2)
        self.assertEqual(parsed["open_prefixes"], 0)
        self.assertEqual(parsed["open_suffixes"], 1)

        pool = compute_mod_pool(
            self.catalog,
            item_class=parsed["item_class"],
            base_name=parsed["base_name"],
            item_level=parsed["item_level"],
            prefixes=parsed["prefixes"],
            suffixes=parsed["suffixes"],
        )
        # Prefix slots are 2/2 full -> no available prefixes
        self.assertEqual(pool["open_prefixes"], 0)
        self.assertEqual(pool["available_prefixes"], [])
        self.assertEqual(pool["open_suffixes"], 1)
        self.assertGreater(len(pool["available_suffixes"]), 0)

    def test_parse_flask_and_respect_1_1_limits(self) -> None:
        raw = """Item Class: Utility Flasks
Rarity: Magic
Experimenter's Quicksilver Flask of the Cheetah
--------
Item Level: 85
--------
36% increased Duration
13% increased Movement Speed during Effect"""
        parsed = parse_item_text(raw, self.catalog)
        self.assertEqual(parsed["item_class"], "UtilityFlask")
        self.assertEqual(parsed["base_name"], "Quicksilver Flask")
        self.assertEqual(parsed["max_prefixes"], 1)
        self.assertEqual(parsed["max_suffixes"], 1)
        self.assertEqual(parsed["open_prefixes"], 0)
        self.assertEqual(parsed["open_suffixes"], 0)

        pool = compute_mod_pool(
            self.catalog,
            item_class="UtilityFlask",
            base_name="Quicksilver Flask",
            item_level=85,
            prefixes=parsed["prefixes"],
            suffixes=parsed["suffixes"],
        )
        self.assertEqual(pool["available_prefixes"], [])
        self.assertEqual(pool["available_suffixes"], [])

    def test_pool_unlocks_shaper_mods_only_when_influenced(self) -> None:
        no_inf = compute_mod_pool(
            self.catalog,
            item_class="One Hand Sword",
            base_name="Eternal Sword",
            item_level=86,
            influences=[],
            allowed_sources=["natural", "influence"],
        )
        with_shaper = compute_mod_pool(
            self.catalog,
            item_class="One Hand Sword",
            base_name="Eternal Sword",
            item_level=86,
            influences=["shaper"],
            allowed_sources=["natural", "influence"],
        )
        no_inf_groups = {g["group"] for g in no_inf["available_prefixes"]}
        shaper_groups = {g["group"] for g in with_shaper["available_prefixes"]}
        self.assertNotIn("PhysicalAddedAsCold", no_inf_groups)
        self.assertIn("PhysicalAddedAsCold", shaper_groups)

    def test_server_api_endpoints(self) -> None:
        status, cat = self.app.handle_get_api("/api/catalog", {})
        self.assertEqual(status, HTTPStatus.OK)
        self.assertIn("One Hand Sword", cat["classes"])

        status, bases = self.app.handle_get_api("/api/bases", {"item_class": ["UtilityFlask"]})
        self.assertEqual(status, HTTPStatus.OK)
        self.assertEqual(bases["max_prefixes"], 1)

        status, pool = self.app.handle_post_api(
            "/api/pool",
            {
                "item_class": "Jewel",
                "base_name": "Crimson Jewel",
                "item_level": 80,
                "prefixes": [],
                "suffixes": [],
            },
        )
        self.assertEqual(status, HTTPStatus.OK)
        self.assertEqual(pool["max_prefixes"], 2)
        self.assertEqual(pool["max_suffixes"], 2)
        self.assertGreater(len(pool["available_prefixes"]), 0)

    def test_parse_honour_nails_gloves_with_eldritch_implicits_and_fractured(self) -> None:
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
Fractured Item
--------
Note: ~b/o 50 mirror"""
        parsed = parse_item_text(raw, self.catalog)
        self.assertEqual(parsed["item_class"], "Gloves")
        self.assertEqual(parsed["base_name"], "Phantom Mitts")
        self.assertEqual(len(parsed["implicits"]), 2)
        self.assertEqual(len(parsed["prefixes"]), 3)
        self.assertEqual(len(parsed["suffixes"]), 3)
        self.assertEqual(parsed["unmatched_lines"], [])
        self.assertEqual(parsed["warnings"], [])
        self.assertTrue(parsed["is_fractured"])
        self.assertEqual(set(parsed["eldritch_influences"]), {"searing_exarch", "eater_of_worlds"})


if __name__ == "__main__":
    unittest.main()
