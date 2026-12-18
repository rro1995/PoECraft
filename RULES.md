# PoECraft — Regras e Convenções do Projeto

## 1. Requisitos Técnicos
- **Motor determinístico 100% sem IA**: todo o núcleo de cálculo (`src/pool.py`, `src/planner.py`, `src/parser.py`, `src/math_engine.py`, `src/three_plans.py`, `src/plan_metrics.py`) deve continuar 100% determinístico, offline e baseado exclusivamente nas regras do Path of Exile 1 e nos dados do RePoE em `schemas/`.
- **Camada de IA estritamente opcional (`src/ai_advisor.py`)**: acionada apenas pelo botão dedicado na interface (suportando **Google AI Studio / Gemini API** e **Ollama local**), sempre alimentada exclusivamente pelo contexto real filtrado do RePoE (`item_state`, `filtered_pool`, `target_mod_ids`, `costs` e top rotas determinísticas do `planner.py`), instruída a nunca inventar regras fora desses dados.
- **Segurança de credenciais**: nunca salvar chaves de API em arquivos versionados; usar variável de ambiente `GEMINI_API_KEY` ou campo `password` opcional na sessão da interface (salvo em `localStorage` apenas se o usuário marcar).
- **Python 3.11+ (apenas biblioteca padrão)**: `urllib.request`, `json`, `os`, `fractions`, `pathlib`, etc. — zero dependências externas em `scripts/`, `src/` e `tests/`.
- **Frontend (`web/`)**: HTML5, CSS3 e JavaScript vanilla (sem bundler nem frameworks externos), consumindo a API JSON local de `src/server.py`.

## 2. Regras de Importação RePoE (`scripts/import_repoe.py`)
- Entrada local em `data/repoe/`:
  - `base_items.json`
  - `mods.json`
  - `stat_translations.json`
- **Cobertura de classes craftáveis do PoE 1**:
  - **Armas (3 prefixos / 3 sufixos)**: `One Hand Sword`, `Thrusting One Hand Sword`, `Two Hand Sword`, `One Hand Axe`, `Two Hand Axe`, `One Hand Mace`, `Two Hand Mace`, `Sceptre`, `Dagger`, `Rune Dagger`, `Claw`, `Wand`, `Bow`, `Staff`, `Warstaff`.
  - **Armaduras e Off-hands (3 / 3)**: `Helmet`, `Body Armour`, `Gloves`, `Boots`, `Shield`, `Quiver`.
  - **Acessórios (3 / 3)**: `Ring`, `Amulet`, `Belt`.
  - **Joias (2 / 2)**: `Jewel` (incluindo Cluster Jewels), `AbyssJewel`.
  - **Flasks e Tinctures (1 / 1)**: `LifeFlask`, `ManaFlask`, `HybridFlask`, `UtilityFlask`, `UtilityFlaskCritical`, `Tincture`.
- **Exclusões obrigatórias**:
  - Qualquer item cujo `release_state` seja diferente de `"released"`.
  - Qualquer mod `unique` (`generation_type == "unique"`, `domain == "unique"` ou flag equivalente).
  - Qualquer `domain` de mapa, área, monstro ou não-craftável (`area`, `atlas`, `monster`, `map_device`, `misc`, `expedition_relic`, `sanctum_relic`, `heist_npc`, `heist_objective`, `heist_trinket`, `primordial_altar`, `memory_lines`).
  - Classes não craftáveis: `Map`, `MapFragment`, `MiscMapItem`, `Currency`, `StackableCurrency`, `DivinationCard`, `Active Skill Gem`, `Support Skill Gem`, `QuestItem`, entre outras fora da lista craftável.
- **Saídas em `schemas/`**:
  - `schemas/catalog_index.json`: índice com todas as classes disponíveis e caminhos dos arquivos gerados.
  - `schemas/bases.json`: bases válidas agrupadas por `item_class`, com `tags`, `item_class`, `max_prefixes` e `max_suffixes`.
  - `schemas/mods/<slug>.json`: prefixos e sufixos agrupados em `tiers` (`T1` = maior `required_level` / roll), com `text_pattern` regex gerado a partir de `stat_translations.json` e `"placeholder": false`.

## 3. Regras do Motor (`src/`) e Interface (`web/`)
- Todo carregamento de classes, bases e mods deve ser **dinâmico** a partir de `schemas/catalog_index.json` e `schemas/bases.json` — nunca hardcodar uma única classe no motor ou na UI.
- Respeitar sempre `max_prefixes` e `max_suffixes` da `item_class` ativa (3/3, 2/2 ou 1/1), tanto no modo **Colar Ctrl+C** quanto no modo **Montar item**.
- Um item nunca pode receber dois mods do mesmo `group`.
- O cálculo de peso efetivo de um mod segue a regra do PoE 1: usa o peso da **primeira tag** em `spawn_weights` que casar com as tags da base + tags de influência ativas; se o peso for `0`, o mod não é rolável.

## 4. Testes
- Todos os testes ficam em `tests/` usando `unittest`.
- Devem passar com `python -m unittest` de forma determinística e sem acesso à rede.
