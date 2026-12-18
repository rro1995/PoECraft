"""Optional AI crafting guide advisor supporting Google AI Studio (Gemini API) and local Ollama.

Uses Python 3.11+ standard library only (urllib.request, urllib.error, json, os).
The deterministic engine (src/pool.py, src/planner.py, etc.) remains 100% AI-free;
this module is strictly opt-in and only receives real RePoE-filtered context.
"""

from __future__ import annotations

import contextlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
DEFAULT_OLLAMA_MODEL = "qwen3.5:4b"
DEFAULT_OLLAMA_URL = "http://localhost:11434"
ELDRITCH_CLASSES = frozenset({"Helmet", "Body Armour", "Gloves", "Boots"})
RETRYABLE_HTTP_CODES = frozenset({429, 503})
DEFAULT_MAX_RETRIES = 3
DEFAULT_RETRY_DELAYS: tuple[float, ...] = (1.0, 2.0, 3.0)


class AIAdvisorError(RuntimeError):
    """Raised when an AI provider call fails or is misconfigured."""

    def __init__(self, message: str, *, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


def _format_pool_side(groups: list[dict[str, Any]], max_items: int = 25) -> list[str]:
    lines: list[str] = []
    for grp in groups[:max_items]:
        tiers = grp.get("tiers") or []
        if not tiers:
            continue
        top = tiers[0]
        src = grp.get("influence") or grp.get("source", "natural")
        lines.append(
            f"  - [{src}] {grp.get('group')} | T{top.get('tier')} (ilvl {top.get('required_level')}, "
            f"peso {top.get('weight')}, chance {top.get('chance_pct')}%): {top.get('text_template')}"
        )
    return lines


def build_crafting_prompt(
    item_state: dict[str, Any],
    target_mod_ids: list[str],
    filtered_pool: dict[str, Any],
    deterministic_routes: dict[str, Any] | list[dict[str, Any]],
    costs: dict[str, Any] | None,
) -> str:
    """Build a structured Portuguese prompt grounded exclusively in real RePoE filtered data."""
    item_class = str(item_state.get("item_class", "Unknown"))
    base_name = str(item_state.get("base_name", "Unknown"))
    item_level = item_state.get("item_level") or filtered_pool.get("item_level") or 86
    max_req_level = item_state.get("max_req_level") or filtered_pool.get("max_req_level")
    rarity = str(item_state.get("rarity", "Rare"))
    influences = list(item_state.get("influences") or filtered_pool.get("detected_influences") or [])
    eldritch_inf = list(item_state.get("eldritch_influences") or [])
    is_fractured = bool(item_state.get("is_fractured", False))
    is_corrupted = bool(item_state.get("is_corrupted", False))

    max_p = int(filtered_pool.get("max_prefixes", item_state.get("max_prefixes", 3)))
    max_s = int(filtered_pool.get("max_suffixes", item_state.get("max_suffixes", 3)))
    cur_prefixes = list(item_state.get("prefixes") or [])
    cur_suffixes = list(item_state.get("suffixes") or [])
    open_p = max(0, max_p - len(cur_prefixes))
    open_s = max(0, max_s - len(cur_suffixes))

    eldritch_blocked_reasons: list[str] = []
    if item_class not in ELDRITCH_CLASSES:
        eldritch_blocked_reasons.append(f"classe {item_class} não aceita Eldritch Currency")
    if influences:
        eldritch_blocked_reasons.append(f"item possui influência Conqueror/Shaper/Elder ({', '.join(influences)})")
    eldritch_status = (
        f"BLOQUEADO ({'; '.join(eldritch_blocked_reasons)})"
        if eldritch_blocked_reasons
        else "PERMITIDO (Searing Exarch / Eater of Worlds disponíveis)"
    )
    fracture_status = (
        "BLOQUEADO (item influenciado não aceita Fracturing Orb)"
        if influences
        else ("JÁ FRATURADO" if is_fractured else "PERMITIDO (requer Rare com 4+ mods explícitos)")
    )

    lines: list[str] = [
        "Você é um especialista técnico em crafting de Path of Exile 1 (patch 3.30 — Covens of Umbra).",
        "REGRAS OBRIGATÓRIAS (NÃO VIOLE):",
        "1. Responda SEMPRE em português (pt-BR), de forma clara, objetiva e passo a passo.",
        "2. USE APENAS os modificadores, pesos, restrições e custos fornecidos abaixo — NUNCA invente mods, pesos, essências ou mecânicas fora destes dados.",
        "3. Respeite estritamente fontes exclusivas: mods 'fossil' (ex.: Has 1 Abyssal Socket = Hollow Fossil) NUNCA saem em Essência, Alteration ou Harvest; mods 'essence' exclusivos NUNCA saem em Alteration ou Fossil; no máximo 1 mod Veiled por item.",
        "4. Nunca sugira Hinekora's Lock nem Mirror of Kalandra.",
        "5. Sempre indique o melhor ilvl, riscos reais de RNG, uso de Crafting Bench (Bench Block / locks parciais 3.30 / Multimod / finalização) e Harvest quando aplicável.",
        "",
        "=== REGRAS ATUALIZADAS DO PATCH 3.30 (COVENS OF UMBRA — NÃO USE CUSTOS ANTIGOS!) ===",
        "- Crafting Bench — Locks totais ('Prefixes Cannot Be Changed' / 'Suffixes Cannot Be Changed') NÃO custam mais 2 Divines no 3.30:",
        "  * Armas (Weapons): 4 Divine Orbs + 1 Sacred Orb.",
        "  * Armaduras e Quivers (Armour & Quivers): 4 Divine Orbs + 4 Blessed Orbs.",
        "  * Joalheria (Rings, Amulets, Belts): 4 Divine Orbs + 8 Exalted Orbs.",
        "- Crafting Bench — Novos locks parciais adicionados no 3.30 (use quando o lado tem só 1 ou 2 mods!):",
        "  * '1 Prefix Modifier cannot be changed' / '1 Suffix Modifier cannot be changed': 1 Divine Orb (protege 1 mod aleatório daquele lado — 100% seguro se só há 1 mod!).",
        "  * '2 Prefix Modifiers cannot be changed' / '2 Suffix Modifiers cannot be changed': 2 Divine Orbs (protege 2 mods aleatórios — 100% seguro se há exatamente 2 mods!).",
        "- 'Can have up to 3 Crafted Modifiers' (Multimod): 2 Divine Orbs. Receitas de metamod agora são desbloqueadas em Nightmare Maps.",
        "- Wild Bristle Matron no 3.30: NÃO garante mais 'Suffixes Cannot Be Changed' mesmo com sufixos cheios (pois há múltiplos metamods de prefixo com os locks de 1/2 mods).",
        "- 'Cannot roll Attack Modifiers' / 'Cannot roll Caster Modifiers' no 3.30: NÃO protegem mais contra Orb of Annulment!",
        "- Novas opções padrão da Bench no 3.30: 'Reroll 3 random Modifiers' (3 Chaos) e 'Reroll a random Modifier' (8 Chaos).",
        "- Harvest (Horticrafting) no 3.30:",
        "  * Trocar tipo de Resistência elemental (Fire/Cold/Lightning): agora custa 300 Lifeforce de DOIS tipos diferentes (600 total; antes era 500 de um único tipo).",
        "  * Trocar tipo de Dano elemental: agora custa 300 Lifeforce de DOIS tipos diferentes + 1 Crystallised Rancour.",
        "  * Divination Card gamble: 1000 Primal + 1000 Wild + 1000 Vivid Lifeforce (antes 1500 Vivid).",
        "  * Harvest agora spawna diretamente nos mapas via Sacred Flora (sem sub-área Sacred Grove), e reforges especiais usam Crystallised Rancour / Sacred Crystallised Lifeforce.",
        "",
        "=== ESTADO ATUAL DO ITEM ===",
        f"- Classe: {item_class} (limites: {max_p}P / {max_s}S)",
        f"- Base: {base_name}",
        f"- Item Level: {item_level}" + (f" | Level Req Máx: {max_req_level}" if max_req_level else ""),
        f"- Raridade: {rarity} | Corrompido: {'Sim' if is_corrupted else 'Não'}",
        f"- Influências: {', '.join(influences) if influences else 'Nenhuma'}",
        f"- Implícitos Eldritch atuais: {', '.join(eldritch_inf) if eldritch_inf else 'Nenhum'}",
        f"- Status Eldritch Currency: {eldritch_status}",
        f"- Status Fracturing Orb: {fracture_status}",
        f"- Slots livres: {open_p} prefixo(s) / {open_s} sufixo(s)",
    ]

    if cur_prefixes or cur_suffixes:
        lines.append("- Mods atuais/selecionados no item:")
        for m in cur_prefixes:
            lines.append(
                f"  * [Prefixo | {m.get('source', 'natural')}] T{m.get('tier', '?')} {m.get('text') or m.get('text_template') or m.get('id')} "
                f"(id={m.get('id')}, ilvl={m.get('required_level', '?')}, essence={m.get('essence_name')})"
            )
        for m in cur_suffixes:
            lines.append(
                f"  * [Sufixo | {m.get('source', 'natural')}] T{m.get('tier', '?')} {m.get('text') or m.get('text_template') or m.get('id')} "
                f"(id={m.get('id')}, ilvl={m.get('required_level', '?')}, essence={m.get('essence_name')})"
            )

    lines.append("")
    lines.append("=== MODS-ALVO (target_mod_ids) ===")
    if target_mod_ids:
        lines.append(", ".join(str(mid) for mid in target_mod_ids))
    else:
        lines.append("(Mesmos mods selecionados/detectados acima)")

    lines.append("")
    lines.append("=== POOL REAL FILTRADO (RePoE 3.30) ===")
    lines.append(f"Peso total prefixos: {filtered_pool.get('prefix_total_weight', 0)} | Peso total sufixos: {filtered_pool.get('suffix_total_weight', 0)}")
    pref_lines = _format_pool_side(list(filtered_pool.get("available_prefixes") or []))
    if pref_lines:
        lines.append("Prefixos possíveis:")
        lines.extend(pref_lines)
    suff_lines = _format_pool_side(list(filtered_pool.get("available_suffixes") or []))
    if suff_lines:
        lines.append("Sufixos possíveis:")
        lines.extend(suff_lines)

    lines.append("")
    lines.append("=== ROTAS DETERMINÍSTICAS CALCULADAS (src/planner.py) ===")
    methods_list = (
        deterministic_routes.get("methods", [])
        if isinstance(deterministic_routes, dict)
        else list(deterministic_routes)
    )
    if isinstance(deterministic_routes, dict):
        if deterministic_routes.get("recommended_ilvl"):
            lines.append(
                f"- ilvl ideal calculado: {deterministic_routes.get('recommended_ilvl')} "
                f"(motivo: {deterministic_routes.get('ilvl_reason', '')})"
            )
        for av in deterministic_routes.get("avoid_methods") or []:
            lines.append(f"- Evitar: {av.get('method')} — {av.get('reason')}")
    for meth in methods_list[:3]:
        lines.append(f"Rota: {meth.get('title')} ({meth.get('badge', '')})")
        for st in meth.get("steps") or []:
            extra = []
            if st.get("chance_pct") is not None:
                extra.append(f"chance={st['chance_pct']}%")
            if st.get("expected_attempts") is not None:
                extra.append(f"tentativas~{st['expected_attempts']}")
            if st.get("expected_cost_chaos") is not None:
                extra.append(f"custo~{st['expected_cost_chaos']}c")
            extra_str = f" ({', '.join(extra)})" if extra else ""
            lines.append(f"  {st.get('step')}. [{st.get('method')}] {st.get('title')}{extra_str}")

    lines.append("")
    lines.append("=== CUSTOS DE ECONOMIA (poe.ninja) ===")
    if costs and costs.get("prices_available"):
        lines.append(
            f"- Liga: {costs.get('league')} | 1 Divine = {costs.get('divine_chaos')}c "
            f"| Custo esperado rota principal: {costs.get('total_expected_cost_chaos')}c "
            f"(~{costs.get('total_expected_cost_divines')} Divines)"
        )
        for item in costs.get("currency_breakdown") or []:
            lines.append(f"  * {item.get('count')}x {item.get('name')}")
    else:
        lines.append("- Preços ao vivo indisponíveis/offline: NÃO invente preços em Chaos/Divines; foque em probabilidades, tentativas médias e ordem ótima.")

    lines.append("")
    lines.append("=== TAREFA ===")
    lines.append(
        "Com base EXCLUSIVAMENTE nos dados acima, gere um guia prático e direto em Markdown com:\n"
        "1. Diagnóstico rápido da base, ilvl ideal e restrições ativas.\n"
        "2. Método 1 (melhor custo-benefício) passo a passo com cuidados de RNG e Crafting Bench.\n"
        "3. Método 2 (alternativa / Recombinator ou Low Budget) quando fizer sentido.\n"
        "4. Armadilhas a evitar para este item específico."
    )
    return "\n".join(lines)


def _extract_http_error_detail(exc: urllib.error.HTTPError) -> str:
    """Safely extract a concise error message from an HTTPError JSON/text payload."""
    try:
        raw_bytes = exc.read()
    except (OSError, ValueError):
        return ""
    if not raw_bytes:
        return ""
    text = raw_bytes.decode("utf-8", errors="replace").strip()
    if not text:
        return ""
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            err = parsed.get("error")
            if isinstance(err, dict) and err.get("message"):
                return str(err["message"]).strip()[:240]
            if isinstance(err, str) and err.strip():
                return err.strip()[:240]
            if parsed.get("message"):
                return str(parsed["message"]).strip()[:240]
    except json.JSONDecodeError:
        pass
    return text[:240]


def _compute_retry_delay(
    exc: urllib.error.HTTPError,
    attempt: int,
    retry_delays: tuple[float, ...],
) -> float:
    base_delay = retry_delays[min(attempt, len(retry_delays) - 1)] if retry_delays else 1.0
    if base_delay <= 0:
        return 0.0
    headers = getattr(exc, "headers", None)
    retry_after = headers.get("Retry-After") if headers else None
    if retry_after:
        try:
            parsed = float(str(retry_after).strip())
            return max(1.0, min(3.0, parsed))
        except ValueError:
            pass
    return max(1.0, min(3.0, float(base_delay)))


def _urlopen_json_with_retry(
    req: urllib.request.Request,
    *,
    timeout: float,
    max_retries: int = DEFAULT_MAX_RETRIES,
    retry_delays: tuple[float, ...] = DEFAULT_RETRY_DELAYS,
) -> dict[str, Any]:
    """Execute a JSON HTTP request, retrying up to max_retries times on HTTP 429 or 503."""
    retries = max(0, int(max_retries))
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8")
                parsed: dict[str, Any] = json.loads(raw)
                return parsed
        except urllib.error.HTTPError as exc:
            if exc.code in RETRYABLE_HTTP_CODES and attempt < retries:
                delay = _compute_retry_delay(exc, attempt, retry_delays)
                with contextlib.suppress(OSError, ValueError):
                    exc.close()
                if delay > 0:
                    time.sleep(delay)
                continue
            raise
    raise RuntimeError("Unreachable retry loop termination")


def ask_gemini_studio(
    prompt: str,
    api_key: str,
    model: str = DEFAULT_GEMINI_MODEL,
    *,
    timeout: float = 45.0,
    max_retries: int = DEFAULT_MAX_RETRIES,
    retry_delays: tuple[float, ...] = DEFAULT_RETRY_DELAYS,
) -> str:
    """Call Google AI Studio (Gemini REST API) via urllib.request (stdlib only) with 429/503 retries."""
    cleaned_key = (api_key or "").strip()
    if not cleaned_key:
        raise AIAdvisorError(
            "API Key do Google AI Studio não informada. Configure a variável de ambiente GEMINI_API_KEY "
            "ou preencha o campo API Key na interface.",
            status_code=400,
        )
    cleaned_model = (model or DEFAULT_GEMINI_MODEL).strip()
    safe_model = urllib.parse.quote(cleaned_model, safe="-._")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{safe_model}:generateContent"

    body = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2},
        },
        ensure_ascii=False,
    ).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "x-goog-api-key": cleaned_key,
        },
        method="POST",
    )

    try:
        data = _urlopen_json_with_retry(
            req,
            timeout=timeout,
            max_retries=max_retries,
            retry_delays=retry_delays,
        )
    except urllib.error.HTTPError as exc:
        detail = _extract_http_error_detail(exc)
        detail_suffix = f" Detalhe: {detail}" if detail else ""
        total_attempts = max(0, int(max_retries)) + 1
        if exc.code in {401, 403}:
            raise AIAdvisorError(
                f"Erro 401/403 no Google AI Studio: API Key inválida ou sem permissão.{detail_suffix}",
                status_code=401,
            ) from exc
        if exc.code == 429:
            raise AIAdvisorError(
                f"Erro 429 no Google AI Studio após {total_attempts} tentativas: limite de requisições/cota excedido. "
                f"Aguarde alguns segundos e tente novamente.{detail_suffix}",
                status_code=429,
            ) from exc
        if exc.code == 503:
            raise AIAdvisorError(
                f"Erro 503 no Google AI Studio após {total_attempts} tentativas: o modelo '{cleaned_model}' está "
                f"temporariamente sobrecarregado/indisponível. Tente novamente em instantes, troque para "
                f"'gemini-2.5-flash-lite' ou use Ollama local.{detail_suffix}",
                status_code=503,
            ) from exc
        if exc.code == 404:
            raise AIAdvisorError(
                f"Erro 404 no Google AI Studio: modelo '{cleaned_model}' não encontrado.{detail_suffix}",
                status_code=404,
            ) from exc
        raise AIAdvisorError(
            f"Erro HTTP {exc.code} ao consultar Google AI Studio.{detail_suffix}",
            status_code=502,
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise AIAdvisorError(
            f"Sem conexão com o Google AI Studio (verifique sua internet ou timeout): {exc}",
            status_code=503,
        ) from exc
    except json.JSONDecodeError as exc:
        raise AIAdvisorError("Resposta inválida (JSON malformado) do Google AI Studio.", status_code=502) from exc

    candidates = data.get("candidates") or []
    if not candidates:
        raise AIAdvisorError("Google AI Studio retornou resposta vazia (sem candidatos).", status_code=502)
    parts = (candidates[0].get("content") or {}).get("parts") or []
    text = "\n".join(str(p.get("text", "")) for p in parts if p.get("text")).strip()
    if not text:
        raise AIAdvisorError("Google AI Studio retornou texto vazio.", status_code=502)
    return text


def ask_ollama(
    prompt: str,
    model: str = DEFAULT_OLLAMA_MODEL,
    base_url: str = DEFAULT_OLLAMA_URL,
    *,
    timeout: float = 90.0,
    max_retries: int = DEFAULT_MAX_RETRIES,
    retry_delays: tuple[float, ...] = DEFAULT_RETRY_DELAYS,
) -> str:
    """Call local Ollama /api/generate with stream=false via urllib.request (stdlib only)."""
    cleaned_model = (model or DEFAULT_OLLAMA_MODEL).strip()
    cleaned_base = (base_url or DEFAULT_OLLAMA_URL).strip().rstrip("/")
    url = f"{cleaned_base}/api/generate"

    body = json.dumps(
        {
            "model": cleaned_model,
            "prompt": prompt,
            "stream": False,
        },
        ensure_ascii=False,
    ).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )

    try:
        data = _urlopen_json_with_retry(
            req,
            timeout=timeout,
            max_retries=max_retries,
            retry_delays=retry_delays,
        )
    except urllib.error.HTTPError as exc:
        detail = _extract_http_error_detail(exc)
        detail_suffix = f" Detalhe: {detail}" if detail else ""
        if exc.code == 404:
            raise AIAdvisorError(
                f"Ollama respondeu 404: modelo '{cleaned_model}' não encontrado. "
                f"Baixe-o antes com: ollama pull {cleaned_model}{detail_suffix}",
                status_code=404,
            ) from exc
        if exc.code == 503:
            raise AIAdvisorError(
                f"Ollama temporariamente indisponível (HTTP 503) em {cleaned_base} após tentativas automáticas.{detail_suffix}",
                status_code=503,
            ) from exc
        raise AIAdvisorError(f"Erro HTTP {exc.code} no Ollama ({cleaned_base}).{detail_suffix}", status_code=502) from exc
    except (urllib.error.URLError, ConnectionRefusedError, TimeoutError, OSError) as exc:
        raise AIAdvisorError(
            f"Não foi possível conectar ao Ollama em {cleaned_base}. "
            f"Verifique se o Ollama está rodando localmente (`ollama serve`). Detalhe: {exc}",
            status_code=503,
        ) from exc
    except json.JSONDecodeError as exc:
        raise AIAdvisorError("Resposta inválida (JSON malformado) do Ollama.", status_code=502) from exc

    text = str(data.get("response", "")).strip()
    if not text:
        raise AIAdvisorError("Ollama retornou uma resposta vazia.", status_code=502)
    return text


def generate_ai_guide(provider: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Unified dispatcher for optional AI crafting guide generation ('gemini' or 'ollama')."""
    norm_provider = (provider or "").strip().lower()
    if norm_provider not in {"gemini", "ollama"}:
        raise AIAdvisorError(
            f"Provedor de IA inválido: {provider!r}. Use 'gemini' ou 'ollama'.",
            status_code=400,
        )

    prompt = str(payload.get("prompt") or "")
    if not prompt:
        prompt = build_crafting_prompt(
            item_state=dict(payload.get("item_state") or {}),
            target_mod_ids=list(payload.get("target_mod_ids") or []),
            filtered_pool=dict(payload.get("filtered_pool") or {}),
            deterministic_routes=payload.get("deterministic_routes") or {},
            costs=payload.get("costs"),
        )

    if norm_provider == "gemini":
        model = str(payload.get("model") or DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
        api_key = str(payload.get("api_key") or "").strip() or os.environ.get("GEMINI_API_KEY", "").strip()
        guide_text = ask_gemini_studio(prompt, api_key=api_key, model=model)
        return {
            "provider": "gemini",
            "model": model,
            "guide": guide_text,
            "prompt_chars": len(prompt),
        }

    model = str(payload.get("model") or DEFAULT_OLLAMA_MODEL).strip() or DEFAULT_OLLAMA_MODEL
    ollama_url = str(payload.get("ollama_url") or DEFAULT_OLLAMA_URL).strip() or DEFAULT_OLLAMA_URL
    guide_text = ask_ollama(prompt, model=model, base_url=ollama_url)
    return {
        "provider": "ollama",
        "model": model,
        "ollama_url": ollama_url,
        "guide": guide_text,
        "prompt_chars": len(prompt),
    }
