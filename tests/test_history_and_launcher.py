"""Unit tests for AI guide history store, Patch 3.30 prompt rules, and desktop launcher."""

from __future__ import annotations

import tempfile
import unittest
from http import HTTPStatus
from pathlib import Path
from typing import Any, Self
from unittest.mock import patch

from src.ai_advisor import build_crafting_prompt
from src.history import AIHistoryStore, compute_item_fingerprint
from src.launcher import main as launcher_main
from src.server import PoECraftApp

SCHEMAS_DIR = Path(__file__).resolve().parent.parent / "schemas"


class _FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return self._payload

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        return None


class TestHistoryAndLauncher(unittest.TestCase):
    def test_prompt_contains_patch_330_bench_and_harvest_rules(self) -> None:
        prompt = build_crafting_prompt(
            item_state={"item_class": "Gloves", "base_name": "Phantom Mitts", "item_level": 85},
            target_mod_ids=["IncreasedLife8"],
            filtered_pool={"item_level": 85, "max_prefixes": 3, "max_suffixes": 3},
            deterministic_routes={},
            costs=None,
        )
        self.assertIn("4 Divine Orbs + 1 Sacred Orb", prompt)
        self.assertIn("4 Divine Orbs + 4 Blessed Orbs", prompt)
        self.assertIn("4 Divine Orbs + 8 Exalted Orbs", prompt)
        self.assertIn("1 Prefix Modifier cannot be changed", prompt)
        self.assertIn("2 Prefix Modifiers cannot be changed", prompt)
        self.assertIn("300 Lifeforce de DOIS tipos diferentes", prompt)
        self.assertIn("Wild Bristle Matron", prompt)
        self.assertIn("NÃO protegem mais contra Orb of Annulment", prompt)

    def test_history_store_save_dedupe_delete_and_clear(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = AIHistoryStore(Path(tmp) / "history.json")
            item_state: dict[str, Any] = {
                "name": "Honour Nails",
                "base_name": "Phantom Mitts",
                "item_class": "Gloves",
                "item_level": 85,
                "prefixes": [{"id": "IncreasedLife8", "text": "+129 to maximum Life"}],
                "suffixes": [{"id": "DelveAbyssalSocket", "text": "Has 1 Abyssal Socket"}],
            }
            rec1 = store.save_entry(
                item_state=item_state,
                target_mod_ids=["IncreasedLife8", "DelveAbyssalSocket"],
                provider="gemini",
                model="gemini-2.5-flash",
                guide="## Guia v1",
                prompt_chars=500,
            )
            self.assertEqual(len(store.list_entries()), 1)
            fp = compute_item_fingerprint(item_state, ["DelveAbyssalSocket", "IncreasedLife8"])
            self.assertEqual(rec1["fingerprint"], fp)
            self.assertIsNotNone(store.find_by_fingerprint(fp))

            # Saving same item + provider + model updates instead of duplicating
            rec2 = store.save_entry(
                item_state=item_state,
                target_mod_ids=["DelveAbyssalSocket", "IncreasedLife8"],
                provider="gemini",
                model="gemini-2.5-flash",
                guide="## Guia v2",
                prompt_chars=520,
            )
            entries = store.list_entries()
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["guide"], "## Guia v2")

            self.assertTrue(store.delete_entry(rec2["id"]))
            self.assertEqual(store.list_entries(), [])

            store.save_entry(
                item_state=item_state,
                target_mod_ids=["IncreasedLife8"],
                provider="ollama",
                model="qwen3.5:4b",
                guide="Guia Ollama",
            )
            self.assertEqual(store.clear(), 1)
            self.assertEqual(store.list_entries(), [])

    def test_server_ai_guide_autosaves_and_exposes_history_api(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hist_file = Path(tmp) / "ai_history.json"
            app = PoECraftApp(schemas_dir=SCHEMAS_DIR, enable_economy=False, history_path=hist_file)
            ring_mods = app.catalog.get_mods("Ring")
            p1 = next(g for g in ring_mods["prefixes"] if g["source"] == "natural")["tiers"][0]
            fake_ollama = _FakeResponse(b'{"response": "## Guia Salvo Automaticamente"}')

            with patch("urllib.request.urlopen", return_value=fake_ollama):
                status, body = app.handle_post_api(
                    "/api/ai-guide",
                    {
                        "provider": "ollama",
                        "model": "qwen3.5:4b",
                        "item_state": {
                            "item_class": "Ring",
                            "base_name": "Amethyst Ring",
                            "item_level": 84,
                            "prefixes": [p1],
                            "suffixes": [],
                        },
                        "target_mod_ids": [p1["id"]],
                    },
                )
            self.assertEqual(status, HTTPStatus.OK)
            self.assertIn("history_id", body)
            self.assertIn("history_entry", body)

            h_status, h_body = app.handle_get_api("/api/history", {})
            self.assertEqual(h_status, HTTPStatus.OK)
            self.assertEqual(len(h_body["entries"]), 1)
            self.assertEqual(h_body["entries"][0]["guide"], "## Guia Salvo Automaticamente")

            d_status, d_body = app.handle_post_api("/api/history/delete", {"id": body["history_id"]})
            self.assertEqual(d_status, HTTPStatus.OK)
            self.assertTrue(d_body["ok"])
            self.assertEqual(d_body["entries"], [])

    def test_launcher_check_mode_succeeds(self) -> None:
        code = launcher_main(["--check"])
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
