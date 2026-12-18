"""Unit tests for scripts/import_repoe.py using minimal RePoE fixtures."""

from __future__ import annotations

import json
from pathlib import Path
import re
import tempfile
import unittest

from scripts.import_repoe import import_repoe


MINIMAL_BASE_ITEMS = {
    # Valid Weapon (3/3)
    "Metadata/Items/Weapons/OneHandWeapons/OneHandSwords/OneHandSword20": {
        "name": "Eternal Sword",
        "item_class": "One Hand Sword",
        "release_state": "released",
        "domain": "item",
        "drop_level": 66,
        "tags": ["sword", "one_hand_weapon", "weapon", "default"],
    },
    # Unreleased weapon -> MUST be excluded
    "Metadata/Items/Weapons/OneHandWeapons/OneHandSwords/OneHandSwordUnreleased": {
        "name": "Unreleased Prototype Sword",
        "item_class": "One Hand Sword",
        "release_state": "unreleased",
        "domain": "item",
        "drop_level": 70,
        "tags": ["sword", "one_hand_weapon", "weapon", "default"],
    },
    # Valid Jewel (2/2)
    "Metadata/Items/Jewels/JewelStr": {
        "name": "Crimson Jewel",
        "item_class": "Jewel",
        "release_state": "released",
        "domain": "item",
        "drop_level": 1,
        "tags": ["strjewel", "jewel", "default"],
    },
    # Valid Abyss Jewel (2/2)
    "Metadata/Items/Jewels/JewelAbyssMelee": {
        "name": "Murderous Eye Jewel",
        "item_class": "AbyssJewel",
        "release_state": "released",
        "domain": "abyss_jewel",
        "drop_level": 1,
        "tags": ["abyss_jewel_melee", "abyss_jewel", "default"],
    },
    # Valid Flask (1/1)
    "Metadata/Items/Flasks/FlaskUtility6": {
        "name": "Quicksilver Flask",
        "item_class": "UtilityFlask",
        "release_state": "released",
        "domain": "flask",
        "drop_level": 4,
        "tags": ["utility_flask", "flask", "default"],
    },
    # Excluded non-craftable classes
    "Metadata/Items/Maps/MapTier16": {
        "name": "Strand Map",
        "item_class": "Map",
        "release_state": "released",
        "domain": "area",
        "drop_level": 83,
        "tags": ["map", "default"],
    },
    "Metadata/Items/MapFragments/VaalFragment1": {
        "name": "Sacrifice at Dusk",
        "item_class": "MapFragment",
        "release_state": "released",
        "domain": "misc",
        "drop_level": 1,
        "tags": ["default"],
    },
    "Metadata/Items/Currency/CurrencyAddModToRare": {
        "name": "Exalted Orb",
        "item_class": "StackableCurrency",
        "release_state": "released",
        "domain": "misc",
        "drop_level": 1,
        "tags": ["currency", "default"],
    },
    "Metadata/Items/DivinationCards/Card1": {
        "name": "The Doctor",
        "item_class": "DivinationCard",
        "release_state": "released",
        "domain": "misc",
        "drop_level": 1,
        "tags": ["divination_card", "default"],
    },
    "Metadata/Items/Gems/SkillGemCyclone": {
        "name": "Cyclone",
        "item_class": "Active Skill Gem",
        "release_state": "released",
        "domain": "misc",
        "drop_level": 28,
        "tags": ["gem", "default"],
    },
    "Metadata/Items/QuestItems/QuestBook": {
        "name": "Book of Skill",
        "item_class": "QuestItem",
        "release_state": "released",
        "domain": "misc",
        "drop_level": 1,
        "tags": ["default"],
    },
}

MINIMAL_MODS = {
    # Weapon natural prefixes (two tiers -> T1 must be ilvl 83 Merciless)
    "LocalIncreasedPhysicalDamagePercent7": {
        "name": "Tyrannical",
        "generation_type": "prefix",
        "domain": "item",
        "groups": ["LocalIncreasedPhysicalDamagePercent"],
        "required_level": 73,
        "is_essence_only": False,
        "spawn_weights": [{"tag": "weapon", "weight": 50}, {"tag": "default", "weight": 0}],
        "stats": [{"id": "local_physical_damage_+%", "min": 155, "max": 169}],
    },
    "LocalIncreasedPhysicalDamagePercent8": {
        "name": "Merciless",
        "generation_type": "prefix",
        "domain": "item",
        "groups": ["LocalIncreasedPhysicalDamagePercent"],
        "required_level": 83,
        "is_essence_only": False,
        "spawn_weights": [{"tag": "weapon", "weight": 25}, {"tag": "default", "weight": 0}],
        "stats": [{"id": "local_physical_damage_+%", "min": 170, "max": 179}],
    },
    # Weapon Shaper influence prefix
    "PhysicalDamageAddedAsColdUber2": {
        "name": "The Shaper's",
        "generation_type": "prefix",
        "domain": "item",
        "groups": ["PhysicalDamageAddedAsCold"],
        "required_level": 80,
        "is_essence_only": False,
        "spawn_weights": [{"tag": "sword_shaper", "weight": 250}, {"tag": "default", "weight": 0}],
        "stats": [{"id": "physical_damage_%_to_add_as_cold", "min": 16, "max": 20}],
    },
    # Weapon Essence prefix
    "EssenceAddedPhysicalDamage1H": {
        "name": "of Contempt",
        "generation_type": "prefix",
        "domain": "item",
        "groups": ["LocalAddedPhysicalDamage"],
        "required_level": 1,
        "is_essence_only": True,
        "spawn_weights": [{"tag": "one_hand_weapon", "weight": 0}, {"tag": "default", "weight": 0}],
        "stats": [
            {"id": "local_minimum_added_physical_damage", "min": 26, "max": 36},
            {"id": "local_maximum_added_physical_damage", "min": 48, "max": 60},
        ],
    },
    # Weapon Bench / Delve / Veiled suffixes
    "DelveWeaponAttackSpeed": {
        "name": "of the Underground",
        "generation_type": "suffix",
        "domain": "delve",
        "groups": ["IncreasedAttackSpeed"],
        "required_level": 60,
        "is_essence_only": False,
        "spawn_weights": [{"tag": "sword", "weight": 500}, {"tag": "default", "weight": 0}],
        "stats": [{"id": "local_attack_speed_+%", "min": 14, "max": 16}],
    },
    "VeiledWeaponAttackSpeed": {
        "name": "of the Order",
        "generation_type": "suffix",
        "domain": "veiled",
        "groups": ["IncreasedAttackSpeed"],
        "required_level": 60,
        "is_essence_only": False,
        "spawn_weights": [{"tag": "weapon", "weight": 500}, {"tag": "default", "weight": 0}],
        "stats": [{"id": "local_attack_speed_+%", "min": 17, "max": 20}],
    },
    "CraftedWeaponAttackSpeed": {
        "name": "Crafted",
        "generation_type": "suffix",
        "domain": "crafted",
        "groups": ["IncreasedAttackSpeed"],
        "required_level": 1,
        "is_essence_only": False,
        "spawn_weights": [{"tag": "weapon", "weight": 100}, {"tag": "default", "weight": 0}],
        "stats": [{"id": "local_attack_speed_+%", "min": 12, "max": 15}],
    },
    # Jewel prefix & suffix
    "JewelIncreasedLife": {
        "name": "Vivid",
        "generation_type": "prefix",
        "domain": "item",
        "groups": ["JewelPercentLife"],
        "required_level": 1,
        "is_essence_only": False,
        "spawn_weights": [{"tag": "jewel", "weight": 350}, {"tag": "default", "weight": 0}],
        "stats": [{"id": "maximum_life_+%", "min": 5, "max": 7}],
    },
    "JewelCriticalMultiplier": {
        "name": "of Potency",
        "generation_type": "suffix",
        "domain": "item",
        "groups": ["JewelGlobalCritMulti"],
        "required_level": 1,
        "is_essence_only": False,
        "spawn_weights": [{"tag": "jewel", "weight": 250}, {"tag": "default", "weight": 0}],
        "stats": [{"id": "base_critical_strike_multiplier_+", "min": 9, "max": 12}],
    },
    # Abyss Jewel prefix
    "AbyssJewelLife": {
        "name": "Vigorous",
        "generation_type": "prefix",
        "domain": "abyss_jewel",
        "groups": ["IncreasedLife"],
        "required_level": 68,
        "is_essence_only": False,
        "spawn_weights": [{"tag": "abyss_jewel", "weight": 500}, {"tag": "default", "weight": 0}],
        "stats": [{"id": "base_maximum_life", "min": 36, "max": 40}],
    },
    # Flask prefix & suffix
    "FlaskIncreasedDuration2": {
        "name": "Experimenter's",
        "generation_type": "prefix",
        "domain": "flask",
        "groups": ["FlaskDuration"],
        "required_level": 20,
        "is_essence_only": False,
        "spawn_weights": [{"tag": "utility_flask", "weight": 1000}, {"tag": "default", "weight": 0}],
        "stats": [{"id": "flask_duration_+%", "min": 31, "max": 40}],
    },
    "FlaskMovementSpeed5": {
        "name": "of the Cheetah",
        "generation_type": "suffix",
        "domain": "flask",
        "groups": ["FlaskBuffMovementSpeed"],
        "required_level": 85,
        "is_essence_only": False,
        "spawn_weights": [{"tag": "utility_flask", "weight": 1000}, {"tag": "default", "weight": 0}],
        "stats": [{"id": "flask_movement_velocity_+%_during_flask_effect", "min": 12, "max": 14}],
    },
    # EXCLUDED: Unique mod
    "UniqueSwordDamage": {
        "name": "Unique",
        "generation_type": "unique",
        "domain": "item",
        "groups": ["UniqueDamage"],
        "required_level": 1,
        "is_essence_only": False,
        "spawn_weights": [{"tag": "weapon", "weight": 1000}],
        "stats": [{"id": "local_physical_damage_+%", "min": 250, "max": 300}],
    },
    # EXCLUDED: Map / Area / Monster domain mods
    "MapMonsterDamage": {
        "name": "Savage",
        "generation_type": "prefix",
        "domain": "area",
        "groups": ["MapMonsterDamage"],
        "required_level": 1,
        "is_essence_only": False,
        "spawn_weights": [{"tag": "default", "weight": 1000}],
        "stats": [{"id": "local_physical_damage_+%", "min": 25, "max": 30}],
    },
    "MonsterExtraLife": {
        "name": "Healthy",
        "generation_type": "prefix",
        "domain": "monster",
        "groups": ["MonsterLife"],
        "required_level": 1,
        "is_essence_only": False,
        "spawn_weights": [{"tag": "default", "weight": 1000}],
        "stats": [{"id": "maximum_life_+%", "min": 40, "max": 50}],
    },
}

MINIMAL_STAT_TRANSLATIONS = [
    {
        "ids": ["local_physical_damage_+%"],
        "English": [
            {
                "condition": [{"min": 1}],
                "format": ["#%"],
                "index_handlers": [[]],
                "string": "{0} increased Physical Damage",
            }
        ],
    },
    {
        "ids": ["local_minimum_added_physical_damage", "local_maximum_added_physical_damage"],
        "English": [
            {
                "condition": [{}, {}],
                "format": ["#", "#"],
                "index_handlers": [[], []],
                "string": "Adds {0} to {1} Physical Damage",
            }
        ],
    },
    {
        "ids": ["physical_damage_%_to_add_as_cold"],
        "English": [
            {
                "condition": [{"min": 1}],
                "format": ["#%"],
                "index_handlers": [[]],
                "string": "Gain {0} of Physical Damage as Extra Cold Damage",
            }
        ],
    },
    {
        "ids": ["local_attack_speed_+%"],
        "English": [
            {
                "condition": [{"min": 1}],
                "format": ["#%"],
                "index_handlers": [[]],
                "string": "{0} increased Attack Speed",
            }
        ],
    },
    {
        "ids": ["maximum_life_+%"],
        "English": [
            {
                "condition": [{"min": 1}],
                "format": ["#%"],
                "index_handlers": [[]],
                "string": "{0} increased maximum Life",
            }
        ],
    },
    {
        "ids": ["base_maximum_life"],
        "English": [
            {
                "condition": [{"min": 1}],
                "format": ["+#"],
                "index_handlers": [[]],
                "string": "{0} to maximum Life",
            }
        ],
    },
    {
        "ids": ["base_critical_strike_multiplier_+"],
        "English": [
            {
                "condition": [{"min": 1}],
                "format": ["+#%"],
                "index_handlers": [[]],
                "string": "{0} to Global Critical Strike Multiplier",
            }
        ],
    },
    {
        "ids": ["flask_duration_+%"],
        "English": [
            {
                "condition": [{"min": 1}],
                "format": ["#%"],
                "index_handlers": [[]],
                "string": "{0} increased Duration",
            }
        ],
    },
    {
        "ids": ["flask_movement_velocity_+%_during_flask_effect"],
        "English": [
            {
                "condition": [{"min": 1}],
                "format": ["#%"],
                "index_handlers": [[]],
                "string": "{0} increased Movement Speed during Effect",
            }
        ],
    },
]


class TestImportRePoE(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.input_dir = self.root / "repoe"
        self.output_dir = self.root / "schemas"
        self.input_dir.mkdir(parents=True, exist_ok=True)

        (self.input_dir / "base_items.json").write_text(
            json.dumps(MINIMAL_BASE_ITEMS), encoding="utf-8"
        )
        (self.input_dir / "mods.json").write_text(
            json.dumps(MINIMAL_MODS), encoding="utf-8"
        )
        (self.input_dir / "stat_translations.json").write_text(
            json.dumps(MINIMAL_STAT_TRANSLATIONS), encoding="utf-8"
        )

        self.index = import_repoe(self.input_dir, self.output_dir)
        self.bases = json.loads((self.output_dir / "bases.json").read_text(encoding="utf-8"))

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_catalog_index_and_limits_for_weapon_jewel_flask(self) -> None:
        self.assertFalse(self.index["placeholder"])
        self.assertFalse(self.bases["placeholder"])
        classes = self.index["classes"]

        self.assertIn("One Hand Sword", classes)
        self.assertEqual(classes["One Hand Sword"]["max_prefixes"], 3)
        self.assertEqual(classes["One Hand Sword"]["max_suffixes"], 3)

        self.assertIn("Jewel", classes)
        self.assertEqual(classes["Jewel"]["max_prefixes"], 2)
        self.assertEqual(classes["Jewel"]["max_suffixes"], 2)

        self.assertIn("AbyssJewel", classes)
        self.assertEqual(classes["AbyssJewel"]["max_prefixes"], 2)
        self.assertEqual(classes["AbyssJewel"]["max_suffixes"], 2)

        self.assertIn("UtilityFlask", classes)
        self.assertEqual(classes["UtilityFlask"]["max_prefixes"], 1)
        self.assertEqual(classes["UtilityFlask"]["max_suffixes"], 1)

    def test_excludes_maps_uniques_unreleased_and_non_craftable(self) -> None:
        classes = self.index["classes"]
        for excluded in (
            "Map",
            "MapFragment",
            "StackableCurrency",
            "DivinationCard",
            "Active Skill Gem",
            "QuestItem",
        ):
            self.assertNotIn(excluded, classes)
            self.assertNotIn(excluded, self.bases["classes"])

        # Unreleased sword must not be in bases.json
        sword_names = [b["name"] for b in self.bases["classes"]["One Hand Sword"]["bases"]]
        self.assertEqual(sword_names, ["Eternal Sword"])

        # Unique, area (map), and monster mods must never appear in any mod catalog
        for mod_file in (self.output_dir / "mods").glob("*.json"):
            data = json.loads(mod_file.read_text(encoding="utf-8"))
            self.assertFalse(data["placeholder"])
            all_ids = {
                tier["id"]
                for side in ("prefixes", "suffixes")
                for grp in data[side]
                for tier in grp["tiers"]
            }
            self.assertNotIn("UniqueSwordDamage", all_ids)
            self.assertNotIn("MapMonsterDamage", all_ids)
            self.assertNotIn("MonsterExtraLife", all_ids)

    def test_weapon_tiers_sources_and_regex_patterns(self) -> None:
        sword_mods = json.loads(
            (self.output_dir / "mods" / "one_hand_sword.json").read_text(encoding="utf-8")
        )
        self.assertFalse(sword_mods["placeholder"])

        # Check T1 = highest required_level / roll (Merciless ilvl 83 > Tyrannical ilvl 73)
        phys_groups = [
            g
            for g in sword_mods["prefixes"]
            if g["group"] == "LocalIncreasedPhysicalDamagePercent" and g["source"] == "natural"
        ]
        self.assertEqual(len(phys_groups), 1)
        tiers = phys_groups[0]["tiers"]
        self.assertEqual(len(tiers), 2)
        self.assertEqual(tiers[0]["tier"], 1)
        self.assertEqual(tiers[0]["id"], "LocalIncreasedPhysicalDamagePercent8")
        self.assertEqual(tiers[1]["tier"], 2)
        self.assertEqual(tiers[1]["id"], "LocalIncreasedPhysicalDamagePercent7")
        self.assertFalse(tiers[0]["placeholder"])

        # Verify generated text_pattern regex matches real PoE mod text
        self.assertIsNotNone(re.match(tiers[0]["text_pattern"], "175% increased Physical Damage"))

        # Verify influence, essence, fossil (delve), veiled, and bench sources are imported
        prefix_sources = {g["source"] for g in sword_mods["prefixes"]}
        suffix_sources = {g["source"] for g in sword_mods["suffixes"]}
        self.assertTrue({"natural", "influence", "essence"}.issubset(prefix_sources))
        self.assertTrue({"fossil", "veiled", "bench"}.issubset(suffix_sources))

        # Verify multi-stat regex (Adds X to Y Physical Damage)
        essence_grp = next(g for g in sword_mods["prefixes"] if g["source"] == "essence")
        self.assertIsNotNone(
            re.match(essence_grp["tiers"][0]["text_pattern"], "Adds 30 to 55 Physical Damage")
        )

    def test_jewel_and_flask_mods_generated(self) -> None:
        jewel_mods = json.loads(
            (self.output_dir / "mods" / "jewel.json").read_text(encoding="utf-8")
        )
        self.assertEqual(jewel_mods["max_prefixes"], 2)
        self.assertEqual(jewel_mods["max_suffixes"], 2)
        self.assertEqual(len(jewel_mods["prefixes"]), 1)
        self.assertEqual(len(jewel_mods["suffixes"]), 1)

        flask_mods = json.loads(
            (self.output_dir / "mods" / "utility_flask.json").read_text(encoding="utf-8")
        )
        self.assertEqual(flask_mods["max_prefixes"], 1)
        self.assertEqual(flask_mods["max_suffixes"], 1)
        self.assertEqual(len(flask_mods["prefixes"]), 1)
        self.assertEqual(len(flask_mods["suffixes"]), 1)
        self.assertIsNotNone(
            re.match(
                flask_mods["suffixes"][0]["tiers"][0]["text_pattern"],
                "14% increased Movement Speed during Effect",
            )
        )


if __name__ == "__main__":
    unittest.main()
