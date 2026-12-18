#!/usr/bin/env python3
"""Standard-library HTTP server exposing the PoECraft API and static web UI."""

from __future__ import annotations

import argparse
import json
import mimetypes
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from src.ai_advisor import AIAdvisorError, generate_ai_guide
from src.catalog import Catalog
from src.economy import EconomyClient, EconomySnapshot, EconomyUnavailableError
from src.history import DEFAULT_HISTORY_PATH, AIHistoryStore
from src.parser import parse_item_text
from src.plan_metrics import enrich_plan_with_metrics, simulate_enriched_plan
from src.planner import plan_craft
from src.pool import compute_mod_pool


class PoECraftApp:
    """Application controller handling API routes independently of sockets."""

    def __init__(
        self,
        schemas_dir: Path | str = Path("schemas"),
        web_dir: Path | str = Path("web"),
        *,
        enable_economy: bool = True,
        history_path: Path | str | None = None,
    ) -> None:
        self.catalog = Catalog(schemas_dir=schemas_dir)
        self.web_dir = Path(web_dir)
        self._enable_economy = enable_economy
        self._economy_client = EconomyClient() if enable_economy else None
        self.history_store = AIHistoryStore(history_path or DEFAULT_HISTORY_PATH)

    def _get_economy_safe(self) -> EconomySnapshot | None:
        if not self._enable_economy or self._economy_client is None:
            return None
        try:
            return self._economy_client.get_snapshot()
        except (EconomyUnavailableError, OSError, ValueError):
            return None

    def handle_get_api(self, path: str, query: dict[str, list[str]]) -> tuple[int, dict[str, Any]]:
        if path == "/api/catalog":
            return HTTPStatus.OK, self.catalog.index

        if path == "/api/history":
            return HTTPStatus.OK, {"entries": self.history_store.list_entries()}

        if path == "/api/economy":
            snap = self._get_economy_safe()
            if snap is None:
                return HTTPStatus.OK, {"available": False, "league": None, "divine_chaos": None}
            return HTTPStatus.OK, {
                "available": True,
                "league": snap.league,
                "divine_chaos": snap.divine_chaos,
                "fetched_at": snap.fetched_at,
                "source": snap.source,
            }

        if path == "/api/bases":
            item_class_vals = query.get("item_class") or []
            item_class = item_class_vals[0] if item_class_vals else None
            if item_class:
                try:
                    resolved = self.catalog.resolve_item_class(item_class)
                    if not resolved:
                        raise KeyError(item_class)
                    return HTTPStatus.OK, self.catalog.bases_data["classes"][resolved]
                except KeyError:
                    return HTTPStatus.NOT_FOUND, {"error": f"Unknown item_class: {item_class}"}
            return HTTPStatus.OK, self.catalog.bases_data

        if path == "/api/mods":
            item_class_vals = query.get("item_class") or []
            item_class = item_class_vals[0] if item_class_vals else None
            if not item_class:
                return HTTPStatus.BAD_REQUEST, {"error": "Missing item_class query parameter."}
            try:
                return HTTPStatus.OK, self.catalog.get_mods(item_class)
            except KeyError:
                return HTTPStatus.NOT_FOUND, {"error": f"Unknown item_class: {item_class}"}

        return HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint: {path}"}

    def handle_post_api(self, path: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        if path == "/api/parse":
            text = str(payload.get("text", ""))
            sources = payload.get("sources")
            try:
                parsed = parse_item_text(text, self.catalog)
                pool = compute_mod_pool(
                    self.catalog,
                    item_class=parsed["item_class"],
                    base_name=parsed["base_name"],
                    tags=parsed["tags"],
                    item_level=parsed["item_level"],
                    influences=parsed["influences"],
                    prefixes=parsed["prefixes"],
                    suffixes=parsed["suffixes"],
                    allowed_sources=sources,
                )
                return HTTPStatus.OK, {"item": parsed, "pool": pool}
            except (ValueError, KeyError) as exc:
                return HTTPStatus.BAD_REQUEST, {"error": str(exc)}

        if path == "/api/pool":
            item_class = payload.get("item_class")
            if not item_class:
                return HTTPStatus.BAD_REQUEST, {"error": "Missing item_class."}
            try:
                raw_ilvl = payload.get("item_level")
                raw_req_lvl = payload.get("max_req_level")
                pool = compute_mod_pool(
                    self.catalog,
                    item_class=str(item_class),
                    base_name=payload.get("base_name"),
                    tags=payload.get("tags"),
                    item_level=int(raw_ilvl) if raw_ilvl not in (None, "") else None,
                    max_req_level=int(raw_req_lvl) if raw_req_lvl not in (None, "") else None,
                    influences=payload.get("influences") or [],
                    auto_influences=bool(payload.get("auto_influences", False)),
                    prefixes=payload.get("prefixes") or [],
                    suffixes=payload.get("suffixes") or [],
                    allowed_sources=payload.get("sources"),
                )
                return HTTPStatus.OK, pool
            except (ValueError, KeyError) as exc:
                return HTTPStatus.BAD_REQUEST, {"error": str(exc)}

        if path == "/api/plan":
            item_class = payload.get("item_class")
            if not item_class:
                return HTTPStatus.BAD_REQUEST, {"error": "Missing item_class."}
            try:
                raw_ilvl = payload.get("item_level")
                raw_req_lvl = payload.get("max_req_level")
                plan = plan_craft(
                    self.catalog,
                    item_class=str(item_class),
                    base_name=payload.get("base_name"),
                    tags=payload.get("tags"),
                    item_level=int(raw_ilvl) if raw_ilvl not in (None, "") else None,
                    max_req_level=int(raw_req_lvl) if raw_req_lvl not in (None, "") else None,
                    influences=payload.get("influences") or [],
                    prefixes=payload.get("prefixes") or [],
                    suffixes=payload.get("suffixes") or [],
                )
                enriched = enrich_plan_with_metrics(plan, self._get_economy_safe())
                return HTTPStatus.OK, enriched
            except (ValueError, KeyError) as exc:
                return HTTPStatus.BAD_REQUEST, {"error": str(exc)}

        if path == "/api/simulate":
            plan_payload = payload.get("plan")
            if not isinstance(plan_payload, dict):
                return HTTPStatus.BAD_REQUEST, {"error": "Missing plan object."}
            try:
                trials = max(100, min(20000, int(payload.get("trials", 4000))))
                seed = int(payload.get("seed", 33042))
                budget_div = payload.get("budget_divines")
                result = simulate_enriched_plan(
                    plan_payload,
                    trials=trials,
                    seed=seed,
                    budget_divines=float(budget_div) if budget_div is not None else None,
                )
                return HTTPStatus.OK, result
            except (ValueError, KeyError, TypeError) as exc:
                return HTTPStatus.BAD_REQUEST, {"error": str(exc)}

        if path == "/api/ai-guide":
            provider = str(payload.get("provider") or "gemini")
            item_state = payload.get("item_state")
            if not isinstance(item_state, dict) or not item_state.get("item_class"):
                return HTTPStatus.BAD_REQUEST, {"error": "Missing item_state with item_class."}
            try:
                item_class = str(item_state["item_class"])
                base_name = item_state.get("base_name")
                raw_ilvl = item_state.get("item_level")
                raw_req_lvl = item_state.get("max_req_level")
                prefixes = list(item_state.get("prefixes") or [])
                suffixes = list(item_state.get("suffixes") or [])
                influences = list(item_state.get("influences") or [])

                filtered_pool = compute_mod_pool(
                    self.catalog,
                    item_class=item_class,
                    base_name=base_name,
                    tags=item_state.get("tags"),
                    item_level=int(raw_ilvl) if raw_ilvl not in (None, "") else None,
                    max_req_level=int(raw_req_lvl) if raw_req_lvl not in (None, "") else None,
                    influences=influences,
                    prefixes=prefixes,
                    suffixes=suffixes,
                )

                deterministic_plan: dict[str, Any] = {}
                if prefixes or suffixes:
                    raw_plan = plan_craft(
                        self.catalog,
                        item_class=item_class,
                        base_name=base_name,
                        tags=item_state.get("tags"),
                        item_level=int(raw_ilvl) if raw_ilvl not in (None, "") else None,
                        max_req_level=int(raw_req_lvl) if raw_req_lvl not in (None, "") else None,
                        influences=influences,
                        prefixes=prefixes,
                        suffixes=suffixes,
                    )
                    deterministic_plan = enrich_plan_with_metrics(raw_plan, self._get_economy_safe())

                target_mod_ids = payload.get("target_mod_ids")
                if not isinstance(target_mod_ids, list) or not target_mod_ids:
                    target_mod_ids = [
                        str(m.get("id") or m.get("group") or "")
                        for m in (prefixes + suffixes)
                        if m.get("id") or m.get("group")
                    ]

                ai_result = generate_ai_guide(
                    provider,
                    {
                        "model": payload.get("model"),
                        "api_key": payload.get("api_key"),
                        "ollama_url": payload.get("ollama_url"),
                        "item_state": item_state,
                        "target_mod_ids": target_mod_ids,
                        "filtered_pool": filtered_pool,
                        "deterministic_routes": deterministic_plan,
                        "costs": deterministic_plan.get("metrics"),
                    },
                )
                saved_entry = self.history_store.save_entry(
                    item_state=item_state,
                    target_mod_ids=target_mod_ids,
                    provider=str(ai_result.get("provider") or provider),
                    model=str(ai_result.get("model") or ""),
                    guide=str(ai_result.get("guide") or ""),
                    prompt_chars=int(ai_result.get("prompt_chars") or 0),
                )
                ai_result["history_id"] = saved_entry["id"]
                ai_result["history_entry"] = saved_entry
                return HTTPStatus.OK, ai_result
            except AIAdvisorError as exc:
                return exc.status_code, {"error": str(exc)}
            except (ValueError, KeyError, TypeError) as exc:
                return HTTPStatus.BAD_REQUEST, {"error": str(exc)}

        if path == "/api/history/delete":
            if payload.get("clear_all"):
                deleted_count = self.history_store.clear()
                return HTTPStatus.OK, {"ok": True, "deleted": deleted_count, "entries": []}
            entry_id = str(payload.get("id") or "").strip()
            if not entry_id:
                return HTTPStatus.BAD_REQUEST, {"error": "Missing history entry id."}
            deleted = self.history_store.delete_entry(entry_id)
            return HTTPStatus.OK, {"ok": deleted, "entries": self.history_store.list_entries()}

        return HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint: {path}"}


def make_handler(app: PoECraftApp) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, data: dict[str, Any]) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _serve_static(self, req_path: str) -> None:
            rel = "index.html" if req_path in {"", "/"} else req_path.lstrip("/")
            target = (app.web_dir / rel).resolve()
            web_root = app.web_dir.resolve()
            if not str(target).startswith(str(web_root)) or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND, "File not found")
                return
            mime, _ = mimetypes.guess_type(str(target))
            content = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", mime or "application/octet-stream")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path.startswith("/api/"):
                status, data = app.handle_get_api(parsed.path, parse_qs(parsed.query))
                self._send_json(status, data)
                return
            self._serve_static(parsed.path)

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            if not parsed.path.startswith("/api/"):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                return
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except json.JSONDecodeError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON body"})
                return
            status, data = app.handle_post_api(parsed.path, payload)
            self._send_json(status, data)

        def log_message(self, format: str, *args: Any) -> None:
            return

    return Handler


def create_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    schemas_dir: Path | str = Path("schemas"),
    web_dir: Path | str = Path("web"),
    history_path: Path | str | None = None,
) -> ThreadingHTTPServer:
    app = PoECraftApp(schemas_dir=schemas_dir, web_dir=web_dir, history_path=history_path)
    return ThreadingHTTPServer((host, port), make_handler(app))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run PoECraft local HTTP server.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--schemas-dir", type=Path, default=Path("schemas"))
    parser.add_argument("--web-dir", type=Path, default=Path("web"))
    args = parser.parse_args(argv)

    server = create_server(
        host=args.host,
        port=args.port,
        schemas_dir=args.schemas_dir,
        web_dir=args.web_dir,
    )
    print(f"PoECraft server listening on http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
