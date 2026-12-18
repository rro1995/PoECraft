# PoECraft — Guia & Simulador de Craft para Path of Exile 1 (Patch 3.30)

Aplicação local em **Python 3.11+ (apenas biblioteca padrão)** com interface web moderna, alimentada pelo catálogo completo do **RePoE (31 classes craftáveis do Path of Exile 1)** e preços ao vivo do `poe.ninja` (cache de 15 minutos).

---

## 1. Download Rápido (Executável — Sem instalar Python)

Baixe o executável pronto na aba **[Releases](https://github.com/rro1995/PoECraft/releases)**:

- **Windows (64-bit):** baixe `PoECraft-windows-x64.exe` e dê duplo clique. O servidor sobe localmente e o navegador abre automaticamente em `http://127.0.0.1:8000`.
- **Linux (64-bit):** baixe `PoECraft-linux-x64`, dê permissão (`chmod +x PoECraft-linux-x64`) e execute `./PoECraft-linux-x64`.

> Todos os seus guias salvos no histórico e cache de preços ficam guardados na pasta `poecraft_data/` ao lado do executável.

---

## 2. Como Executar pelo Código-Fonte

Não precisa instalar bibliotecas externas (apenas Python 3.11+):

```bash
python -m src.server
```

Ou usando o launcher que abre o navegador automaticamente:

```bash
python -m src.launcher
```

Acesse `http://127.0.0.1:8000`.

---

## 3. Como Usar a Interface

1. **Colar Ctrl+C:** copie qualquer item dentro do Path of Exile 1 (`Ctrl+C`), cole na caixa superior e clique em **Analisar Item**.
2. **Montar Item:** escolha a classe, base, um **Level Req Máx** (opcional, ex.: nível 22 para itens de leveling) e clique nos afixos desejados na coluna da direita. Influências, fontes e `ilvl` ideal são detectados automaticamente.
3. **Gerar Guia com IA:** escolha o provedor (**Google AI Studio** ou **Ollama Local**) e clique em **✨ Gerar guia com IA**.
   - A IA recebe **somente** os mods reais filtrados do RePoE, pesos, restrições da base/influência, preços do `poe.ninja` e as regras exatas do **Patch 3.30**.
   - Em caso de oscilação rápida da API (**HTTP 429 ou 503**), o servidor aguarda de 1 a 3 segundos e faz até **3 tentativas automáticas** antes de exibir qualquer erro.

### Configurando Google AI Studio (Gemini API)
1. Gere uma chave em [Google AI Studio](https://aistudio.google.com/apikey).
2. Cole no campo **API Key** da interface (só fica salva no navegador se você marcar o checkbox) **ou** exporte no ambiente antes de abrir o app:
   ```bash
   # Windows (PowerShell)
   $env:GEMINI_API_KEY="sua_chave_aqui"
   python -m src.server

   # Linux / macOS
   export GEMINI_API_KEY="sua_chave_aqui"
   python -m src.server
   ```
3. Modelo padrão: `gemini-2.5-flash` (editável; se houver sobrecarga temporária, você pode trocar rapidamente para `gemini-2.5-flash-lite` ou `gemini-2.5-pro`).

### Configurando Ollama Local (100% privado e offline)
1. Instale o [Ollama](https://ollama.com/) e baixe um modelo:
   ```bash
   ollama pull qwen3.5:4b
   ollama serve
   ```
2. Na interface, mude o provedor para **Ollama Local**, confirme o modelo (`qwen3.5:4b`) e a URL (`http://localhost:11434`), e clique em **✨ Gerar guia com IA**.

---

## 4. Histórico de Guias (Rever sem gastar API)

- Todo guia gerado pela IA é salvo automaticamente no disco (`data/ai_history.json` no código-fonte ou `poecraft_data/ai_history.json` no executável).
- Na seção **📜 Histórico de Guias Salvos**, clique em qualquer item anterior para restaurar o item e o guia instantaneamente **com 0 chamadas de API**.
- Se você colar ou montar um item que já possui guia salvo, um banner verde aparece oferecendo **Abrir do Histórico (Grátis)** antes mesmo de você clicar para chamar a API de novo.

---

## 5. Para que serve o botão "Exportar"?

Ao clicar em **⬇ Exportar** (ou nos botões rápidos do guia gerado), você escolhe entre 3 formatos:

| Formato | Para que serve |
| :--- | :--- |
| **📄 Baixar Guia Legível (`.md`)** | Salva um arquivo de texto/Markdown com o item, afixos e o passo a passo completo da IA (abre no Bloco de Notas, Obsidian, VS Code ou Discord). |
| **📋 Copiar Guia (Ctrl+V)** | Copia o resumo do item e o guia completo direto para a área de transferência para colar no Discord ou em anotações. |
| **💾 Backup Técnico (`.json`)** | Salva os dados brutos estruturados (item, mods, guia da IA e metadados) para backup ou uso técnico. |

---

## 6. Regras Atualizadas do Patch 3.30 (Covens of Umbra)

O prompt da IA e o motor interno já incluem as mudanças oficiais do **Patch 3.30** para evitar receitas antigas/erradas:

### Crafting Bench (Metamods)
| Opção da Crafting Bench | Custo no Patch 3.30 |
| :--- | :--- |
| `1 Prefix/Suffix Modifier cannot be changed` *(novo)* | **1 Divine Orb** *(protege 1 mod aleatório — 100% seguro se houver só 1 mod daquele lado)* |
| `2 Prefix/Suffix Modifiers cannot be changed` *(novo)* | **2 Divine Orbs** *(protege 2 mods aleatórios — 100% seguro se houver exatamente 2 mods)* |
| `Prefixes/Suffixes Cannot Be Changed` — **Armas** | **4 Divine Orbs + 1 Sacred Orb** |
| `Prefixes/Suffixes Cannot Be Changed` — **Armaduras e Quivers** | **4 Divine Orbs + 4 Blessed Orbs** |
| `Prefixes/Suffixes Cannot Be Changed` — **Joalheria (Rings, Amulets, Belts)** | **4 Divine Orbs + 8 Exalted Orbs** |
| `Can have up to 3 Crafted Modifiers` (Multimod) | **2 Divine Orbs** |

- **Wild Bristle Matron (3.30):** não garante mais `Suffixes Cannot Be Changed` mesmo com sufixos cheios (sorteia entre os vários metamods disponíveis).
- **Cannot roll Attack / Caster Modifiers (3.30):** não protegem mais contra `Orb of Annulment`.
- **Novas opções padrão:** `Reroll 3 random Modifiers` (3 Chaos) e `Reroll a random Modifier` (8 Chaos). Receitas de metamod desbloqueiam em **Nightmare Maps**.

### Harvest (Horticrafting)
- **Trocar tipo de Resistência elemental:** agora custa **300 Lifeforce de dois tipos diferentes** (600 no total; antes era 500 de um tipo).
- **Trocar tipo de Dano elemental:** agora custa **300 Lifeforce de dois tipos diferentes + 1 Crystallised Rancour**.
- **Divination Card gamble:** **1000 Primal + 1000 Wild + 1000 Vivid Lifeforce**.
- **Sacred Flora:** encontros de Harvest agora aparecem diretamente nos mapas (sem a sub-área Sacred Grove).

---

## 7. Motor Determinístico (Standby)

Todo o motor determinístico sem IA (`src/pool.py`, `src/planner.py`, `src/three_plans.py`, `src/math_engine.py`, `src/plan_metrics.py`) está preservado em **standby**. Para usá-lo na interface, basta marcar o checkbox **`Ativar guia determinístico (standby)`** no topo do card central.

---

## 8. Atualizar Catálogo RePoE e Rodar Testes

Para reimportar os schemas a partir de um export local do RePoE em `data/repoe/`:

```bash
python scripts/import_repoe.py
```

Para rodar toda a suíte de testes e verificações:

```bash
python -m unittest -v
```

*(Opcional com `pytest`, `mypy` e `ruff`: `pytest -v && mypy src/ && ruff check src/ tests/`.)*
