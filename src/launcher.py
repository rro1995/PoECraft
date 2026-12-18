#!/usr/bin/env python3
"""Standalone desktop launcher for PoECraft (compatible with PyInstaller .exe bundles)."""

from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

from src.server import PoECraftApp, create_server


def resolve_bundle_root() -> Path:
    """Return read-only asset root (PyInstaller _MEIPASS or repository root)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(str(meipass))
    return Path(__file__).resolve().parent.parent


def resolve_data_dir(bundle_root: Path) -> Path:
    """Return a writable directory for history, cache, and sessions."""
    if getattr(sys, "frozen", False):
        portable_dir = Path(sys.executable).resolve().parent / "poecraft_data"
        try:
            portable_dir.mkdir(parents=True, exist_ok=True)
            probe = portable_dir / ".write_test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return portable_dir
        except OSError:
            fallback = Path.home() / ".poecraft"
            fallback.mkdir(parents=True, exist_ok=True)
            return fallback
    data_dir = bundle_root / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


def find_available_port(host: str, preferred_port: int, span: int = 20) -> int:
    """Pick preferred_port if free, otherwise scan upward within span."""
    for port in range(preferred_port, preferred_port + span):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((host, port))
                return port
            except OSError:
                continue
    return preferred_port


def _open_browser_later(url: str, delay_seconds: float = 0.7) -> None:
    def _worker() -> None:
        time.sleep(delay_seconds)
        webbrowser.open(url)

    threading.Thread(target=_worker, daemon=True).start()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PoECraft — Executável Local (PoE 1 Patch 3.30)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true", help="Não abrir o navegador automaticamente.")
    parser.add_argument("--check", action="store_true", help="Valida assets empacotados e encerra (smoke test).")
    args = parser.parse_args(argv)

    bundle_root = resolve_bundle_root()
    data_dir = resolve_data_dir(bundle_root)
    schemas_dir = bundle_root / "schemas"
    web_dir = bundle_root / "web"
    config_file = bundle_root / "config" / "poecraft.json"
    history_path = data_dir / "ai_history.json"

    os.environ.setdefault("POECRAFT_CONFIG", str(config_file))
    os.environ.setdefault("POECRAFT_SCHEMAS_DIR", str(schemas_dir))
    os.environ.setdefault("POECRAFT_CACHE_DIR", str(data_dir / "cache"))
    os.environ.setdefault("POECRAFT_SESSIONS_DIR", str(data_dir / "sessions"))

    if args.check:
        app = PoECraftApp(
            schemas_dir=schemas_dir,
            web_dir=web_dir,
            enable_economy=False,
            history_path=history_path,
        )
        classes_count = len(app.catalog.index.get("classes") or {})
        if classes_count <= 0 or not (web_dir / "index.html").is_file():
            print("ERRO: Assets de schemas/ ou web/ ausentes no executável.", file=sys.stderr)
            return 1
        print(f"OK: PoECraft bundle válido ({classes_count} classes RePoE, web/ pronto, dados em {data_dir}).")
        return 0

    port = find_available_port(args.host, args.port)
    url = f"http://{args.host}:{port}"
    server = create_server(
        host=args.host,
        port=port,
        schemas_dir=schemas_dir,
        web_dir=web_dir,
        history_path=history_path,
    )

    print("============================================================")
    print("  PoECraft — Guia de Craft para Path of Exile 1 (3.30)")
    print("============================================================")
    print(f"  Servidor local : {url}")
    print(f"  Histórico salvo: {history_path}")
    print("  Mantenha esta janela aberta enquanto usa o PoECraft.")
    print("  Pressione Ctrl+C para encerrar.")
    print("============================================================")

    if not args.no_browser:
        _open_browser_later(url)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando PoECraft...")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
