# PoECraft — Simulador e Planejador de Craft para Path of Exile 1 (3.30)

Aplicação local em **Python 3.11+ (apenas biblioteca padrão)** com interface web vanilla (`web/`) alimentada pelo catálogo completo do **RePoE (31 classes craftáveis do Path of Exile 1)** e preços ao vivo com cache de 15 minutos do `poe.ninja`.

- **Motor determinístico 100% sem IA**: `src/pool.py`, `src/parser.py`, `src/planner.py`, `src/three_plans.py`, `src/math_engine.py` e `src/plan_metrics.py`.
- **Camada de IA estritamente opcional** (`src/ai_advisor.py`): acionada apenas na aba **✨ Guia com IA (Opcional)**, suportando **Google AI Studio (Gemini API)** e **Ollama local**, sempre restrita ao contexto real filtrado do RePoE.

---

## Como executar (Sem IA — padrão)

```bash
python -m src.server
```

Abra `http://127.0.0.1:8000` no navegador.

- **Colar Ctrl+C**: cole qualquer item copiado do Path of Exile 1 e clique em **Calcular (Sem IA)**.
- **Montar Item**: escolha a classe, a base, um **Level Req Máx (opcional)** e clique nos afixos desejados (influências e `ilvl` ideal são detectados automaticamente).

---

## Como usar o Guia com IA (Opcional)

Na interface web, clique na aba **✨ Guia com IA (Opcional)** no card central e escolha o provedor:

### Opção 1: Google AI Studio (Gemini API)
1. Gere uma chave gratuita em [Google AI Studio](https://aistudio.google.com/apikey).
2. Exporte no terminal antes de subir o servidor **(recomendado — nunca salve em arquivos do repositório)**:
   ```bash
   # Linux / macOS
   export GEMINI_API_KEY="sua_chave_aqui"
   python -m src.server

   # Windows (PowerShell)
   $env:GEMINI_API_KEY="sua_chave_aqui"
   python -m src.server
   ```
   *(Ou cole a chave diretamente no campo **API Key** da interface; ela só é salva em `localStorage` se você marcar a opção.)*
3. Modelo padrão: `gemini-2.5-flash` (editável).

### Opção 2: Ollama Local (100% privado na sua máquina)
1. Instale o [Ollama](https://ollama.com/) e baixe o modelo padrão:
   ```bash
   ollama pull qwen3.5:4b
   ollama serve
   ```
2. Na aba **✨ Guia com IA (Opcional)**, selecione **Ollama Local**, confirme o modelo (`qwen3.5:4b`, editável) e a URL (`http://localhost:11434`), e clique em **Gerar guia com IA**.

---

## Atualizar dados do RePoE

Coloque `base_items.json`, `mods.json`, `stat_translations.json`, `essences.json` e `crafting_bench_options.json` em `data/repoe/` e execute:

```bash
python scripts/import_repoe.py
```

---

## Testes

```bash
python -m unittest -v
```

Ou com `pytest`, `mypy` e `ruff`:

```bash
pytest -v && mypy src/ && ruff check src/ tests/
```
