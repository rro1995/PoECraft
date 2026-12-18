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
            req = mock_open.call_args[0][0]
            self.assertEqual(req.get_header("X-goog-api-key"), "fake-key")
            self.assertNotIn("fake-key", req.full_url)

        # Missing API key
        with self.assertRaises(AIAdvisorError) as ctx_empty:
            ask_gemini_studio("teste", api_key="")
        self.assertEqual(ctx_empty.exception.status_code, 400)

        # HTTP 401 unauthorized (must NOT retry)
        err_401 = urllib.error.HTTPError("https://example.com", 401, "Unauthorized", {}, io.BytesIO(b""))
        with (
            patch("urllib.request.urlopen", side_effect=err_401) as mock_open_401,
            patch("src.ai_advisor.time.sleep") as mock_sleep_401,
            self.assertRaises(AIAdvisorError) as ctx_401,
        ):
            ask_gemini_studio("teste", api_key="bad-key")
        self.assertEqual(ctx_401.exception.status_code, 401)
        self.assertEqual(mock_open_401.call_count, 1)
        self.assertEqual(mock_sleep_401.call_count, 0)

        # HTTP 429 rate limit exhausted after 3 retries (4 attempts total)
        def _make_429(*_args: Any, **_kwargs: Any) -> Any:
            raise urllib.error.HTTPError(
                "https://example.com",
                429,
                "Too Many Requests",
                {},
                io.BytesIO(b'{"error":{"message":"Quota exceeded"}}'),
            )

        with (
            patch("urllib.request.urlopen", side_effect=_make_429) as mock_open_429,
            patch("src.ai_advisor.time.sleep") as mock_sleep_429,
            self.assertRaises(AIAdvisorError) as ctx_429,
        ):
            ask_gemini_studio("teste", api_key="key")
        self.assertEqual(ctx_429.exception.status_code, 429)
        self.assertEqual(mock_open_429.call_count, 4)
        self.assertEqual([c.args[0] for c in mock_sleep_429.call_args_list], [1.0, 2.0, 3.0])
        self.assertIn("Quota exceeded", str(ctx_429.exception))

        # Offline / URLError
        with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("no network")), self.assertRaises(
            AIAdvisorError
        ) as ctx_net:
            ask_gemini_studio("teste", api_key="key")
        self.assertEqual(ctx_net.exception.status_code, 503)

    def test_ask_gemini_retries_on_503_and_429(self) -> None:
        # Recovers after two transient 503 errors
        err_503_a = urllib.error.HTTPError(
            "https://example.com",
            503,
            "Service Unavailable",
            {},
            io.BytesIO(b'{"error":{"message":"Model overloaded"}}'),
        )
        err_503_b = urllib.error.HTTPError(
            "https://example.com",
            503,
            "Service Unavailable",
            {},
            io.BytesIO(b'{"error":{"message":"High demand"}}'),
        )
        fake_ok = _FakeHTTPResponse(
            {"candidates": [{"content": {"parts": [{"text": "Recuperado após 503"}]}}]}
        )

        with (
            patch("urllib.request.urlopen", side_effect=[err_503_a, err_503_b, fake_ok]) as mock_open,
            patch("src.ai_advisor.time.sleep") as mock_sleep,
        ):
            text = ask_gemini_studio("teste prompt", api_key="key")
            self.assertEqual(text, "Recuperado após 503")
            self.assertEqual(mock_open.call_count, 3)
            self.assertEqual([c.args[0] for c in mock_sleep.call_args_list], [1.0, 2.0])

        # Persistent 503 fails cleanly after 3 retries (4 attempts) with status_code 503 + detail
        def _make_503(*_args: Any, **_kwargs: Any) -> Any:
            raise urllib.error.HTTPError(
                "https://example.com",
                503,
                "Service Unavailable",
                {},
                io.BytesIO(b'{"error":{"message":"This model is currently experiencing high demand."}}'),
            )

        with (
            patch("urllib.request.urlopen", side_effect=_make_503) as mock_open_fail,
            patch("src.ai_advisor.time.sleep") as mock_sleep_fail,
            self.assertRaises(AIAdvisorError) as ctx_503,
        ):
            ask_gemini_studio("teste prompt", api_key="key")
        self.assertEqual(ctx_503.exception.status_code, 503)
        self.assertEqual(mock_open_fail.call_count, 4)
        self.assertEqual([c.args[0] for c in mock_sleep_fail.call_args_list], [1.0, 2.0, 3.0])
        self.assertIn("high demand", str(ctx_503.exception))
        self.assertIn("gemini-2.5-flash-lite", str(ctx_503.exception))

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
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            app = PoECraftApp(
                schemas_dir=SCHEMAS_DIR,
                enable_economy=False,
                history_path=Path(tmp) / "ai_history.json",
            )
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
