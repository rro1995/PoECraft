"""Offline unit tests for src/ai_advisor.py and POST /api/ai-guide."""

from __future__ import annotations

import io
import json
import os
import unittest
import urllib.error
from http import HTTPStatus
from pathlib import Path
from typing import Any, Self
from unittest.mock import patch

from src.ai_advisor import (
    AIAdvisorError,
    ask_gemini_studio,
    ask_ollama,
    build_crafting_prompt,
    generate_ai_guide,
)
from src.server import PoECraftApp

SCHEMAS_DIR = Path(__file__).resolve().parent.parent / "schemas"


class _FakeHTTPResponse:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        return None


class TestAIAdvisor(unittest.TestCase):
    def test_build_crafting_prompt_includes_ilvl_influences_filtered_mods_and_costs(self) -> None:
        item_state = {
            "item_class": "Gloves",
            "base_name": "Phantom Mitts",
            "item_level": 85,
            "rarity": "Rare",
            "influences": ["shaper"],
            "is_fractured": False,
            "max_prefixes": 3,
            "max_suffixes": 3,
            "prefixes": [
                {"id": "IncreasedLife8", "tier": 1, "source": "natural", "text": "+129 to maximum Life", "required_level": 54}
            ],
            "suffixes": [],
        }
        filtered_pool = {
            "item_level": 85,
            "max_prefixes": 3,
            "max_suffixes": 3,
            "prefix_total_weight": 56000,
            "suffix_total_weight": 49000,
            "available_prefixes": [
                {
                    "group": "LocalIncreasedEvasion",
                    "source": "natural",
                    "influence": None,
                    "tiers": [
                        {
                            "tier": 1,
                            "required_level": 84,
                            "weight": 1000,
                            "chance_pct": 1.79,
                            "text_template": "(101-110)% increased Evasion Rating",
                        }
                    ],
                }
            ],
            "available_suffixes": [],
        }
        routes = {
            "recommended_ilvl": 84,
            "ilvl_reason": "ilvl 84 evita mods 85-86",
            "methods": [
                {
                    "title": "Método 1: Base Shaper",
                    "badge": "Melhor custo-benefício",
                    "steps": [{"step": 1, "method": "Harvest Reforge Life", "title": "Rolar Life", "chance_pct": 1.79}],
                }
            ],
        }
        costs = {
            "prices_available": True,
            "league": "Covens",
            "divine_chaos": 240.0,
            "total_expected_cost_chaos": 1200.0,
            "total_expected_cost_divines": 5.0,
            "currency_breakdown": [{"name": "Divine Orb", "count": 5.0}],
        }

        prompt = build_crafting_prompt(
            item_state=item_state,
            target_mod_ids=["IncreasedLife8"],
            filtered_pool=filtered_pool,
            deterministic_routes=routes,
            costs=costs,
        )
        self.assertIn("Item Level: 85", prompt)
        self.assertIn("shaper", prompt)
        self.assertIn("BLOQUEADO", prompt)  # Eldritch blocked because Shaper influence
        self.assertIn("LocalIncreasedEvasion", prompt)
        self.assertIn("1200.0c", prompt)
        self.assertIn("Covens", prompt)
        self.assertIn("IncreasedLife8", prompt)

    def test_ask_gemini_studio_success_and_http_errors(self) -> None:
        fake_ok = _FakeHTTPResponse(
            {"candidates": [{"content": {"parts": [{"text": "## Guia Gemini\n- Passo 1: Base"}]}}]}
        )
        with patch("urllib.request.urlopen", return_value=fake_ok) as mock_open:
            text = ask_gemini_studio("teste prompt", api_key="fake-key", model="gemini-2.5-flash")
            self.assertIn("Guia Gemini", text)
            self.assertEqual(mock_open.call_count, 1)

        # Missing API key
        with self.assertRaises(AIAdvisorError) as ctx_empty:
            ask_gemini_studio("teste", api_key="")
        self.assertEqual(ctx_empty.exception.status_code, 400)

        # HTTP 401 unauthorized
        err_401 = urllib.error.HTTPError("https://example.com", 401, "Unauthorized", {}, io.BytesIO(b""))
        with patch("urllib.request.urlopen", side_effect=err_401), self.assertRaises(AIAdvisorError) as ctx_401:
            ask_gemini_studio("teste", api_key="bad-key")
        self.assertEqual(ctx_401.exception.status_code, 401)

        # HTTP 429 rate limit
        err_429 = urllib.error.HTTPError("https://example.com", 429, "Too Many Requests", {}, io.BytesIO(b""))
        with patch("urllib.request.urlopen", side_effect=err_429), self.assertRaises(AIAdvisorError) as ctx_429:
            ask_gemini_studio("teste", api_key="key")
        self.assertEqual(ctx_429.exception.status_code, 429)

        # Offline / URLError
        with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("no network")), self.assertRaises(
            AIAdvisorError
        ) as ctx_net:
            ask_gemini_studio("teste", api_key="key")
        self.assertEqual(ctx_net.exception.status_code, 503)

    def test_ask_ollama_success_and_connection_error(self) -> None:
        fake_ok = _FakeHTTPResponse({"response": "## Guia Ollama\n- Passo 1: Hollow Fossil"})
        with patch("urllib.request.urlopen", return_value=fake_ok) as mock_open:
            text = ask_ollama("teste prompt", model="qwen3.5:4b", base_url="http://localhost:11434")
            self.assertIn("Guia Ollama", text)
            req = mock_open.call_args[0][0]
            body = json.loads(req.data.decode("utf-8"))
            self.assertFalse(body["stream"])
            self.assertEqual(body["model"], "qwen3.5:4b")

        with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("Connection refused")), self.assertRaises(
            AIAdvisorError
        ) as ctx_conn:
            ask_ollama("teste prompt")
        self.assertEqual(ctx_conn.exception.status_code, 503)
        self.assertIn("Ollama", str(ctx_conn.exception))

    def test_generate_ai_guide_env_fallback_and_server_endpoint(self) -> None:
        fake_gemini = _FakeHTTPResponse(
            {"candidates": [{"content": {"parts": [{"text": "Resposta Gemini via ENV"}]}}]}
        )
        with patch.dict(os.environ, {"GEMINI_API_KEY": "env-test-key"}), patch(
            "urllib.request.urlopen", return_value=fake_gemini
        ):
            res = generate_ai_guide("gemini", {"prompt": "prompt pronto"})
            self.assertEqual(res["provider"], "gemini")
            self.assertEqual(res["guide"], "Resposta Gemini via ENV")

        # Invalid provider
        with self.assertRaises(AIAdvisorError) as ctx_bad:
            generate_ai_guide("unknown", {"prompt": "x"})
        self.assertEqual(ctx_bad.exception.status_code, 400)

        # POST /api/ai-guide via PoECraftApp with Ollama mocked
        app = PoECraftApp(schemas_dir=SCHEMAS_DIR, enable_economy=False)
        ring_mods = app.catalog.get_mods("Ring")
        p1 = ring_mods["prefixes"][0]["tiers"][0]
        fake_ollama = _FakeHTTPResponse({"response": "Passo 1: Base Amethyst Ring"})
        with patch("urllib.request.urlopen", return_value=fake_ollama):
            status, body = app.handle_post_api(
                "/api/ai-guide",
                {
                    "provider": "ollama",
                    "model": "qwen3.5:4b",
                    "ollama_url": "http://localhost:11434",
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
            self.assertEqual(body["provider"], "ollama")
            self.assertIn("Passo 1", body["guide"])


if __name__ == "__main__":
    unittest.main()
