(() => {
  const CATEGORY_LABELS = {
    weapon: "Armas (3P / 3S)",
    armour: "Armaduras & Off-hands (3P / 3S)",
    accessory: "Acessórios (3P / 3S)",
    jewel: "Joias (2P / 2S)",
    flask: "Flasks & Tinctures (1P / 1S)",
  };

  const SAMPLES = {
    sword: `Item Class: One Hand Swords
Rarity: Rare
Bramble Bite
Eternal Sword
--------
Item Level: 84
--------
175% increased Physical Damage
Adds 28 to 50 Physical Damage
26% increased Attack Speed
--------
Shaper Item`,
    jewel: `Item Class: Jewels
Rarity: Rare
Gale Shard
Crimson Jewel
--------
Item Level: 83
--------
7% increased maximum Life
+11% to Global Critical Strike Multiplier`,
    flask: `Item Class: Utility Flasks
Rarity: Magic
Experimenter's Quicksilver Flask of the Cheetah
--------
Item Level: 85
--------
36% increased Duration
13% increased Movement Speed during Effect`,
  };

  const state = {
    catalog: null,
    basesByClass: {},
    selectedClass: null,
    selectedBase: null,
    ilvl: 86,
    influences: [],
    sources: ["natural", "influence"],
    selectedPrefixes: [],
    selectedSuffixes: [],
    builderSearch: "",
    pasteSearch: "",
    lastBuilderPool: null,
    lastPastePool: null,
  };

  const $ = (id) => document.getElementById(id);

  async function apiGet(url) {
    const res = await fetch(url);
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  async function apiPost(url, body) {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  function switchMode(mode) {
    document.querySelectorAll(".tab").forEach((btn) => {
      const active = btn.dataset.mode === mode;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", String(active));
    });
    $("mode-paste").classList.toggle("hidden", mode !== "paste");
    $("mode-builder").classList.toggle("hidden", mode !== "builder");
  }

  function filterGroupsByQuery(groups, query) {
    const q = (query || "").trim().toLowerCase();
    if (!q) return groups;
    const tokens = q.split(/\s+/).filter(Boolean);
    const filtered = [];

    groups.forEach((grp) => {
      const grpMeta = `${grp.group} ${grp.source} ${grp.influence || ""}`.toLowerCase();
      const matchingTiers = grp.tiers.filter((tier) => {
        const haystack = `${grpMeta} t${tier.tier} ilvl ${tier.required_level} ${tier.text_template || ""}`.toLowerCase();
        return tokens.every((tok) => haystack.includes(tok));
      });
      if (matchingTiers.length) {
        filtered.push({ ...grp, tiers: matchingTiers });
      }
    });
    return filtered;
  }

  function renderPool(container, pool, interactive, searchQuery = "") {
    if (!pool) return;
    container.innerHTML = "";
    const sides = [
      {
        title: `Prefixos abertos (${pool.open_prefixes}/${pool.max_prefixes})`,
        cls: "prefix-title",
        groups: filterGroupsByQuery(pool.available_prefixes, searchQuery),
        affix: "prefix",
        canAdd: pool.open_prefixes > 0,
      },
      {
        title: `Sufixos abertos (${pool.open_suffixes}/${pool.max_suffixes})`,
        cls: "suffix-title",
        groups: filterGroupsByQuery(pool.available_suffixes, searchQuery),
        affix: "suffix",
        canAdd: pool.open_suffixes > 0,
      },
    ];

    sides.forEach((side) => {
      const col = document.createElement("div");
      const h4 = document.createElement("h4");
      h4.className = side.cls;
      h4.textContent = side.title;
      col.appendChild(h4);

      if (!side.groups.length) {
        const empty = document.createElement("p");
        empty.className = "mod-meta";
        if (!side.canAdd) {
          empty.textContent = "Limite máximo atingido para esta classe.";
        } else if ((searchQuery || "").trim()) {
          empty.textContent = "Nenhum afixo encontrado para essa pesquisa.";
        } else {
          empty.textContent = "Nenhum mod elegível com os filtros atuais.";
        }
        col.appendChild(empty);
      } else {
        side.groups.forEach((grp) => {
          const box = document.createElement("div");
          box.className = "pool-group";

          const header = document.createElement("div");
          header.className = "pool-group-header";
          const sourceLabel = grp.influence ? `${grp.source}:${grp.influence}` : grp.source;
          header.innerHTML = `<span>${grp.group} (${sourceLabel})</span><span>${grp.chance_pct}%</span>`;
          box.appendChild(header);

          grp.tiers.forEach((tier) => {
            if (interactive) {
              const btn = document.createElement("button");
              btn.className = "btn-tier";
              btn.disabled = !side.canAdd;
              btn.innerHTML = `<span>T${tier.tier} (ilvl ${tier.required_level}) — ${tier.text_template}</span><span>${tier.chance_pct}%</span>`;
              btn.addEventListener("click", () => addBuilderMod(side.affix, grp, tier));
              box.appendChild(btn);
            } else {
              const row = document.createElement("div");
              row.className = "mod-meta";
              row.textContent = `T${tier.tier} (ilvl ${tier.required_level}) — ${tier.text_template} [${tier.chance_pct}%]`;
              box.appendChild(row);
            }
          });
          col.appendChild(box);
        });
      }
      container.appendChild(col);
    });
  }

  function renderCraftPlan(cardEl, strategyEl, bodyEl, plan) {
    strategyEl.textContent = plan.strategy;
    bodyEl.innerHTML = "";

    const meta = document.createElement("p");
    meta.className = "mod-meta";
    meta.innerHTML = `Base: <strong>${plan.base_name}</strong> (${plan.item_class}) · Item Level mínimo necessário: <strong>ilvl ${plan.min_item_level}+</strong>`;
    bodyEl.appendChild(meta);

    if (plan.warnings && plan.warnings.length) {
      const warn = document.createElement("div");
      warn.className = "warning-box";
      warn.textContent = plan.warnings.join(" — ");
      bodyEl.appendChild(warn);
    }

    const stepsWrap = document.createElement("div");
    stepsWrap.className = "plan-steps";

    (plan.steps || []).forEach((s) => {
      const box = document.createElement("div");
      box.className = "plan-step";

      const head = document.createElement("div");
      head.className = "plan-step-header";
      head.innerHTML = `<span class="plan-step-title">Passo ${s.step}: ${s.title}</span><span class="method-pill">${s.method}</span>`;
      box.appendChild(head);

      const details = document.createElement("p");
      details.className = "plan-step-details";
      details.textContent = s.details;
      box.appendChild(details);

      if (s.chance_pct != null || s.expected_attempts != null) {
        const stats = document.createElement("div");
        stats.className = "plan-step-stats";
        const parts = [];
        if (s.chance_pct != null) parts.push(`Chance estimada: ${s.chance_pct}%`);
        if (s.expected_attempts != null) parts.push(`Média: ~${s.expected_attempts} tentativas`);
        stats.textContent = parts.join(" · ");
        box.appendChild(stats);
      }

      if (s.tip) {
        const tip = document.createElement("div");
        tip.className = "plan-step-tip";
        tip.textContent = `Dica: ${s.tip}`;
        box.appendChild(tip);
      }

      stepsWrap.appendChild(box);
    });

    bodyEl.appendChild(stepsWrap);

    if (plan.alternatives && plan.alternatives.length) {
      const alt = document.createElement("div");
      alt.className = "plan-alternatives";
      alt.innerHTML = `<strong>Rotas alternativas:</strong>`;
      const ul = document.createElement("ul");
      plan.alternatives.forEach((txt) => {
        const li = document.createElement("li");
        li.textContent = txt;
        ul.appendChild(li);
      });
      alt.appendChild(ul);
      bodyEl.appendChild(alt);
    }

    cardEl.classList.remove("hidden");
  }

  // --- MODO PASTE ---
  async function handleParse() {
    const text = $("paste-input").value.trim();
    const errBox = $("paste-error");
    const resultBox = $("paste-result");
    const planCard = $("paste-plan-card");
    errBox.classList.add("hidden");
    planCard.classList.add("hidden");

    if (!text) {
      errBox.textContent = "Cole o texto de um item antes de analisar.";
      errBox.classList.remove("hidden");
      resultBox.classList.add("hidden");
      return;
    }

    try {
      const data = await apiPost("/api/parse", { text });
      const { item, pool } = data;
      state.lastPastePool = pool;

      $("paste-item-summary").innerHTML = `
        <p><strong>${item.name || item.base_name}</strong> (${item.base_name})</p>
        <p class="mod-meta">
          Classe: <strong>${item.item_class}</strong> |
          Raridade: ${item.rarity} |
          ilvl: ${item.item_level} |
          Influências: ${item.influences.length ? item.influences.join(", ") : "Nenhuma"}
        </p>
      `;

      $("paste-prefix-count").textContent = `${item.prefixes.length}/${item.max_prefixes}`;
      $("paste-suffix-count").textContent = `${item.suffixes.length}/${item.max_suffixes}`;

      const renderList = (ul, mods) => {
        ul.innerHTML = "";
        if (!mods.length) {
          ul.innerHTML = `<li class="mod-meta">Nenhum</li>`;
          return;
        }
        mods.forEach((m) => {
          const li = document.createElement("li");
          li.className = "mod-item";
          li.innerHTML = `<div>${m.text}<span class="mod-meta">T${m.tier} · ${m.source}</span></div>`;
          ul.appendChild(li);
        });
      };

      renderList($("paste-prefixes"), item.prefixes);
      renderList($("paste-suffixes"), item.suffixes);

      const warnContainer = $("paste-warnings");
      warnContainer.innerHTML = "";
      const notes = [...(item.warnings || [])];
      if (item.unmatched_lines && item.unmatched_lines.length) {
        notes.push(`Linhas não reconhecidas: ${item.unmatched_lines.join(" | ")}`);
      }
      if (notes.length) {
        const div = document.createElement("div");
        div.className = "warning-box";
        div.textContent = notes.join(" — ");
        warnContainer.appendChild(div);
      }

      renderPool($("paste-pool-view"), pool, false, state.pasteSearch);
      resultBox.classList.remove("hidden");

      if (item.prefixes.length || item.suffixes.length) {
        const plan = await apiPost("/api/plan", {
          item_class: item.item_class,
          base_name: item.base_name,
          tags: item.tags,
          item_level: item.item_level,
          influences: item.influences,
          prefixes: item.prefixes,
          suffixes: item.suffixes,
        });
        renderCraftPlan(planCard, $("paste-plan-strategy"), $("paste-plan-body"), plan);
      }
    } catch (err) {
      errBox.textContent = err.message;
      errBox.classList.remove("hidden");
      resultBox.classList.add("hidden");
    }
  }

  // --- MODO BUILDER ---
  function getCurrentClassMeta() {
    return state.catalog?.classes?.[state.selectedClass] || null;
  }

  function renderSelectedMods() {
    const meta = getCurrentClassMeta();
    const maxP = meta ? meta.max_prefixes : 3;
    const maxS = meta ? meta.max_suffixes : 3;

    $("builder-limits-badge").textContent = `Limites: ${maxP}P / ${maxS}S`;
    $("builder-prefix-count").textContent = `${state.selectedPrefixes.length}/${maxP}`;
    $("builder-suffix-count").textContent = `${state.selectedSuffixes.length}/${maxS}`;

    const draw = (ul, list) => {
      ul.innerHTML = "";
      if (!list.length) {
        ul.innerHTML = `<li class="mod-meta">Nenhum selecionado</li>`;
        return;
      }
      list.forEach((mod, idx) => {
        const li = document.createElement("li");
        li.className = "mod-item";
        const info = document.createElement("div");
        info.innerHTML = `${mod.text_template}<span class="mod-meta">T${mod.tier} · ilvl ${mod.required_level} · ${mod.source}</span>`;
        const btn = document.createElement("button");
        btn.className = "btn-remove";
        btn.textContent = "Remover";
        btn.addEventListener("click", () => {
          list.splice(idx, 1);
          renderSelectedMods();
          refreshBuilderPool();
        });
        li.appendChild(info);
        li.appendChild(btn);
        ul.appendChild(li);
      });
    };

    draw($("builder-selected-prefixes"), state.selectedPrefixes);
    draw($("builder-selected-suffixes"), state.selectedSuffixes);
  }

  async function handlePlanBuilder() {
    const errBox = $("builder-plan-error");
    const planCard = $("builder-plan-card");
    errBox.classList.add("hidden");

    try {
      const plan = await apiPost("/api/plan", {
        item_class: state.selectedClass,
        base_name: state.selectedBase,
        item_level: state.ilvl,
        influences: state.influences,
        prefixes: state.selectedPrefixes,
        suffixes: state.selectedSuffixes,
      });
      renderCraftPlan(planCard, $("builder-plan-strategy"), $("builder-plan-body"), plan);
      planCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch (err) {
      errBox.textContent = err.message;
      errBox.classList.remove("hidden");
      planCard.classList.add("hidden");
    }
  }

  function addBuilderMod(affix, grp, tier) {
    const meta = getCurrentClassMeta();
    if (!meta) return;
    if (affix === "prefix") {
      if (state.selectedPrefixes.length >= meta.max_prefixes) return;
      state.selectedPrefixes.push({ ...tier, group: grp.group });
    } else {
      if (state.selectedSuffixes.length >= meta.max_suffixes) return;
      state.selectedSuffixes.push({ ...tier, group: grp.group });
    }
    renderSelectedMods();
    refreshBuilderPool();
  }

  async function refreshBuilderPool() {
    if (!state.selectedClass) return;
    const pool = await apiPost("/api/pool", {
      item_class: state.selectedClass,
      base_name: state.selectedBase,
      item_level: state.ilvl,
      influences: state.influences,
      prefixes: state.selectedPrefixes,
      suffixes: state.selectedSuffixes,
      sources: state.sources,
    });
    state.lastBuilderPool = pool;
    renderPool($("builder-pool-view"), pool, true, state.builderSearch);
  }

  async function loadBasesForClass(itemClass) {
    if (!state.basesByClass[itemClass]) {
      const data = await apiGet(`/api/bases?item_class=${encodeURIComponent(itemClass)}`);
      state.basesByClass[itemClass] = data.bases || [];
    }
    const bases = state.basesByClass[itemClass];
    const baseSelect = $("builder-base");
    baseSelect.innerHTML = "";
    bases.forEach((b) => {
      const opt = document.createElement("option");
      opt.value = b.name;
      opt.textContent = `${b.name} (drop lvl ${b.drop_level})`;
      baseSelect.appendChild(opt);
    });
    state.selectedBase = bases[0]?.name || null;

    const meta = getCurrentClassMeta();
    const supportsInf = Boolean(meta?.supports_influences);
    const infContainer = $("influences-container");
    infContainer.classList.toggle("disabled", !supportsInf);
    infContainer.querySelectorAll('input[name="influence"]').forEach((cb) => {
      cb.disabled = !supportsInf;
      if (!supportsInf) cb.checked = false;
    });
    if (!supportsInf) state.influences = [];
  }

  async function initBuilder() {
    state.catalog = await apiGet("/api/catalog");
    const classSelect = $("builder-class");
    classSelect.innerHTML = "";

    const byCategory = {};
    Object.values(state.catalog.classes || {}).forEach((meta) => {
      const cat = meta.category || "other";
      if (!byCategory[cat]) byCategory[cat] = [];
      byCategory[cat].push(meta);
    });

    Object.keys(byCategory).forEach((cat) => {
      const group = document.createElement("optgroup");
      group.label = CATEGORY_LABELS[cat] || cat;
      byCategory[cat]
        .sort((a, b) => a.item_class.localeCompare(b.item_class))
        .forEach((meta) => {
          const opt = document.createElement("option");
          opt.value = meta.item_class;
          opt.textContent = `${meta.item_class} (${meta.max_prefixes}P/${meta.max_suffixes}S)`;
          group.appendChild(opt);
        });
      classSelect.appendChild(group);
    });

    const firstClass = Object.keys(state.catalog.classes || {})[0];
    if (firstClass) {
      state.selectedClass = firstClass;
      classSelect.value = firstClass;
      await loadBasesForClass(firstClass);
      renderSelectedMods();
      await refreshBuilderPool();
    }
  }

  function bindEvents() {
    document.querySelectorAll(".tab").forEach((btn) => {
      btn.addEventListener("click", () => switchMode(btn.dataset.mode));
    });

    document.querySelectorAll("[data-sample]").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("paste-input").value = SAMPLES[btn.dataset.sample] || "";
        handleParse();
      });
    });

    $("btn-parse").addEventListener("click", handleParse);
    $("btn-clear-paste").addEventListener("click", () => {
      $("paste-input").value = "";
      $("paste-search").value = "";
      state.pasteSearch = "";
      state.lastPastePool = null;
      $("paste-result").classList.add("hidden");
      $("paste-error").classList.add("hidden");
      $("paste-plan-card").classList.add("hidden");
    });

    $("paste-search").addEventListener("input", (e) => {
      state.pasteSearch = e.target.value;
      if (state.lastPastePool) {
        renderPool($("paste-pool-view"), state.lastPastePool, false, state.pasteSearch);
      }
    });

    $("builder-search").addEventListener("input", (e) => {
      state.builderSearch = e.target.value;
      if (state.lastBuilderPool) {
        renderPool($("builder-pool-view"), state.lastBuilderPool, true, state.builderSearch);
      }
    });

    $("btn-plan-builder").addEventListener("click", handlePlanBuilder);

    $("builder-class").addEventListener("change", async (e) => {
      state.selectedClass = e.target.value;
      state.selectedPrefixes = [];
      state.selectedSuffixes = [];
      $("builder-plan-card").classList.add("hidden");
      $("builder-plan-error").classList.add("hidden");
      await loadBasesForClass(state.selectedClass);
      renderSelectedMods();
      await refreshBuilderPool();
    });

    $("builder-base").addEventListener("change", async (e) => {
      state.selectedBase = e.target.value;
      await refreshBuilderPool();
    });

    $("builder-ilvl").addEventListener("input", async (e) => {
      state.ilvl = Math.max(1, Math.min(100, Number(e.target.value) || 1));
      await refreshBuilderPool();
    });

    document.querySelectorAll('input[name="influence"]').forEach((cb) => {
      cb.addEventListener("change", async () => {
        state.influences = Array.from(
          document.querySelectorAll('input[name="influence"]:checked')
        ).map((el) => el.value);
        await refreshBuilderPool();
      });
    });

    document.querySelectorAll('input[name="source"]').forEach((cb) => {
      cb.addEventListener("change", async () => {
        state.sources = Array.from(
          document.querySelectorAll('input[name="source"]:checked')
        ).map((el) => el.value);
        await refreshBuilderPool();
      });
    });

    $("btn-reset-builder").addEventListener("click", async () => {
      state.selectedPrefixes = [];
      state.selectedSuffixes = [];
      $("builder-plan-card").classList.add("hidden");
      $("builder-plan-error").classList.add("hidden");
      renderSelectedMods();
      await refreshBuilderPool();
    });
  }

  document.addEventListener("DOMContentLoaded", async () => {
    bindEvents();
    try {
      await initBuilder();
    } catch (err) {
      console.error("Erro ao inicializar catálogo:", err);
    }
  });
})();
