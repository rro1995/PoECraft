(() => {
  const CATEGORY_LABELS = {
    weapon: "Armas (3P / 3S)",
    armour: "Armaduras & Off-hands (3P / 3S)",
    accessory: "Acessórios (3P / 3S)",
    jewel: "Joias (2P / 2S)",
    flask: "Flasks & Tinctures (1P / 1S)",
  };

  const SAMPLES = {
    gloves: `Item Class: Gloves
Rarity: Rare
Honour Nails
Phantom Mitts
--------
Quality: +30% (augmented)
Evasion Rating: 307 (augmented)
Energy Shield: 61 (augmented)
--------
Requirements:
Level: 84
Dex: 80
Int: 80
--------
Sockets: G-R-R A
--------
Item Level: 85
--------
25% chance to Unnerve Enemies for 4 seconds on Hit
35% of Physical Damage Converted to Cold Damage
--------
Has 1 Abyssal Socket
+129 to maximum Life
+48% to Lightning Resistance
35% of Physical Damage Converted to Fire Damage
5% increased Attack and Cast Speed for each Enemy within 6 metres, up to a maximum of 30%
25% of Physical Damage Converted to Lightning Damage
Searing Exarch Item
Eater of Worlds Item
--------
Fractured Item
--------
Note: ~b/o 50 mirror`,
    jewel: `Item Class: Jewels
Rarity: Rare
Gale Shard
Crimson Jewel
--------
Item Level: 83
--------
7% increased maximum Life
8% increased Attack Speed with Swords
+11% to Global Critical Strike Multiplier`,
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
    mode: "paste", // "paste" | "builder"
    catalog: null,
    economy: null,
    iconsMap: {},
    baseIconsMap: { bases: {}, class_fallback: {} },
    basesByClass: {},
    // Builder state
    selectedClass: null,
    selectedBase: null,
    ilvl: 86,
    influences: [],
    sources: ["natural", "influence"],
    selectedPrefixes: [],
    selectedSuffixes: [],
    // Active dashboard state
    currentItem: null,
    currentPool: null,
    currentPlan: null,
    completedSteps: new Set(),
    searchQuery: "",
    activeChip: "",
    pasteCollapsed: false,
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

  function getItemClassSvg(itemClass) {
    const cls = (itemClass || "").toLowerCase();
    if (cls.includes("glove")) {
      return `<svg viewBox="0 0 64 64" fill="none"><path d="M18 32V16C18 13.8 19.8 12 22 12C24.2 12 26 13.8 26 16V26M26 26V12C26 9.8 27.8 8 30 8C32.2 8 34 9.8 34 12V26M34 26V14C34 11.8 35.8 10 38 10C40.2 10 42 11.8 42 14V28M42 28V20C42 17.8 43.8 16 46 16C48.2 16 50 17.8 50 20V38C50 47.5 43.5 54 34 54H26C19.5 54 14 48.5 14 42V30C14 27.8 15.8 26 18 26" stroke="#facc15" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" fill="#241e14"/></svg>`;
    }
    if (cls.includes("jewel")) {
      return `<svg viewBox="0 0 64 64" fill="none"><polygon points="32,8 52,24 44,54 20,54 12,24" fill="#3a1622" stroke="#f43f5e" stroke-width="3"/></svg>`;
    }
    if (cls.includes("flask") || cls.includes("tincture")) {
      return `<svg viewBox="0 0 64 64" fill="none"><path d="M26 10H38V20L48 38C50 44 46 54 38 54H26C18 54 14 44 16 38L26 20V10Z" fill="#142d26" stroke="#10b981" stroke-width="3"/></svg>`;
    }
    return `<svg viewBox="0 0 64 64" fill="none"><path d="M48 10L54 16L26 44L18 46L20 38L48 10Z" fill="#241e14" stroke="#facc15" stroke-width="3"/></svg>`;
  }

  function getItemArtHtml(item) {
    const baseName = item?.base_name || "";
    const itemClass = item?.item_class || "";
    const imgUrl =
      state.baseIconsMap?.bases?.[baseName] ||
      state.baseIconsMap?.class_fallback?.[itemClass] ||
      null;
    if (imgUrl) {
      return `<img src="${imgUrl}" alt="${baseName || itemClass}" title="${baseName || itemClass}" />`;
    }
    return getItemClassSvg(itemClass);
  }

  function getCurrencyIconUrl(name) {
    if (!name) return null;
    if (state.iconsMap[name]) return state.iconsMap[name];
    const low = name.toLowerCase();
    for (const [k, v] of Object.entries(state.iconsMap)) {
      if (k.toLowerCase() === low) return v;
    }
    return null;
  }

  function getMethodIconsHtml(methodText) {
    const text = (methodText || "").toLowerCase();
    const matched = [];
    const lookupOrder = [
      ["fracturing orb", "Fracturing Orb"],
      ["veiled exalted", "Veiled Exalted Orb"],
      ["veiled chaos", "Veiled Chaos Orb"],
      ["veiled orb", "Veiled Exalted Orb"],
      ["hollow fossil", "Hollow Fossil"],
      ["resonator", "Primitive Chaotic Resonator"],
      ["eldritch chaos", "Eldritch Chaos Orb"],
      ["eldritch exalted", "Eldritch Exalted Orb"],
      ["eldritch annul", "Eldritch Orb of Annulment"],
      ["awakener", "Awakener's Orb"],
      ["alteration", "Orb of Alteration"],
      ["augmentation", "Orb of Augmentation"],
      ["regal", "Regal Orb"],
      ["exalted", "Exalted Orb"],
      ["annulment", "Orb of Annulment"],
      ["divine", "Divine Orb"],
      ["instilling", "Instilling Orb"],
      ["enkindling", "Enkindling Orb"],
      ["desolation", "Essence of Desolation"],
      ["insanity", "Essence of Insanity"],
      ["essence", "Essence of Desolation"],
    ];

    const seen = new Set();
    lookupOrder.forEach(([needle, iconKey]) => {
      const url = getCurrencyIconUrl(iconKey);
      if (text.includes(needle) && url && !seen.has(iconKey) && matched.length < 2) {
        seen.add(iconKey);
        matched.push(`<img class="currency-icon" src="${url}" alt="${iconKey}" title="${iconKey}" />`);
      }
    });

    if (matched.length) return matched.join("");
    if (text.includes("harvest")) {
      return `<svg class="method-svg-icon" viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="10" fill="#102a22" stroke="#10b981" stroke-width="1.8"/><path d="M12 6C9 9 9 14 12 18C15 14 15 9 12 6Z" fill="#10b981"/></svg>`;
    }
    if (text.includes("bench") || text.includes("metacraft")) {
      return `<svg class="method-svg-icon" viewBox="0 0 24 24" fill="none"><rect x="3" y="5" width="18" height="14" rx="3" fill="#192134" stroke="#22d3ee" stroke-width="1.8"/><path d="M7 10H17M7 14H13" stroke="#22d3ee" stroke-width="1.8" stroke-linecap="round"/></svg>`;
    }
    return `<svg class="method-svg-icon" viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="9" fill="#192134" stroke="#a855f7" stroke-width="1.8"/><circle cx="12" cy="12" r="3" fill="#22d3ee"/></svg>`;
  }

  // ===== RENDER COLUMN 1: ITEM DETECTADO =====
  function renderItemCard() {
    const body = $("item-card-body");
    const kicker = $("item-card-kicker");
    const item = state.currentItem;
    kicker.textContent = state.mode === "paste" ? "ITEM DETECTADO" : "ITEM EM MONTAGEM";

    if (!item) {
      body.innerHTML = `<div class="empty-state">Cole um item ou selecione uma base para começar.</div>`;
      return;
    }

    const isMagic = (item.rarity || "").toLowerCase() === "magic";
    const prefixes = item.prefixes || [];
    const suffixes = item.suffixes || [];
    const implicits = item.implicits || [];
    const maxP = item.max_prefixes || 3;
    const maxS = item.max_suffixes || 3;

    const badges = [];
    (item.eldritch_influences || []).forEach((e) => {
      if (e === "searing_exarch") badges.push(`<span class="mini-badge exarch">Searing Exarch</span>`);
      if (e === "eater_of_worlds") badges.push(`<span class="mini-badge eater">Eater of Worlds</span>`);
    });
    (item.influences || []).forEach((inf) => {
      badges.push(`<span class="mini-badge">${inf}</span>`);
    });
    if (item.is_fractured) {
      badges.push(`<span class="mini-badge fractured">Fractured</span>`);
    }

    const metaParts = [`Item Level: ${item.item_level}`, item.item_class];
    if (item.quality) metaParts.push(`Q+${item.quality}%`);
    if (item.sockets) metaParts.push(item.sockets);

    const drawMods = (list, kind, labelTag) => {
      if (!list.length) return `<li class="item-mod-li" style="color:var(--muted)">Nenhum</li>`;
      return list
        .map((m, idx) => {
          const txt = m.text || m.text_template || m.group;
          const tier = m.tier ? `T${m.tier}: ` : "";
          const rmBtn =
            state.mode === "builder"
              ? `<button class="rm-x" data-rm-affix="${kind}" data-rm-idx="${idx}" title="Remover">×</button>`
              : "";
          return `<li class="item-mod-li ${kind}"><span>• ${tier}${txt} [${labelTag}${idx + 1}]</span>${rmBtn}</li>`;
        })
        .join("");
    };

    const implHtml = implicits.length
      ? `<div class="item-group-label">IMPLÍCITOS (${implicits.length})</div>
         <ul class="item-mod-ul">${implicits.map((l) => `<li class="item-mod-li implicit">• ${l}</li>`).join("")}</ul>`
      : "";

    const warnNotes = [...(item.warnings || [])];
    if (item.unmatched_lines && item.unmatched_lines.length) {
      warnNotes.push(`Não reconhecido: ${item.unmatched_lines.join(" | ")}`);
    }
    const warnHtml = warnNotes.length
      ? `<div class="alert-error" style="margin-top:0.6rem">${warnNotes.join(" — ")}</div>`
      : "";

    body.innerHTML = `
      <div class="item-header-box">
        <div class="item-photo-frame ${isMagic ? "magic" : ""}">
          ${getItemArtHtml(item)}
        </div>
        <div class="item-title-block">
          <div class="${isMagic ? "item-name-magic" : "item-name-rare"}">${(item.name || item.base_name).toUpperCase()}</div>
          <div class="item-base-sub">${item.base_name}</div>
          <div class="item-meta-sub">${metaParts.join(" · ")}</div>
        </div>
      </div>
      ${badges.length ? `<div class="item-badges">${badges.join("")}</div>` : ""}
      ${implHtml}
      <div class="item-group-label">PREFIXOS (${prefixes.length}/${maxP})</div>
      <ul class="item-mod-ul">${drawMods(prefixes, "prefix", "P")}</ul>
      <div class="item-group-label">SUFIXOS (${suffixes.length}/${maxS})</div>
      <ul class="item-mod-ul">${drawMods(suffixes, "suffix", "S")}</ul>
      ${warnHtml}
      <div class="item-footer-bar">
        <span>Modificadores: ${prefixes.length + suffixes.length}/${maxP + maxS}</span>
        <span>${item.rarity || "Rare"}</span>
      </div>
    `;

    body.querySelectorAll(".rm-x").forEach((btn) => {
      btn.addEventListener("click", () => {
        const affix = btn.dataset.rmAffix;
        const idx = Number(btn.dataset.rmIdx);
        if (affix === "prefix") state.selectedPrefixes.splice(idx, 1);
        else state.selectedSuffixes.splice(idx, 1);
        syncBuilderItem();
      });
    });
  }

  // ===== RENDER COLUMN 1 (BOTTOM): MÉTRICAS & CUSTOS =====
  function renderMetricsCard() {
    const body = $("metrics-card-body");
    const plan = state.currentPlan;
    const item = state.currentItem;

    if (!plan || !item) {
      body.innerHTML = `<div class="empty-state">Analise um item ou gere o passo a passo para ver métricas e custos.</div>`;
      return;
    }

    const m = plan.metrics || {};
    let costMain = "Sem preços";
    let costSub = "poe.ninja offline";
    if (m.prices_available && m.total_expected_cost_chaos != null) {
      if (m.total_expected_cost_divines != null && m.total_expected_cost_divines >= 0.5) {
        costMain = `~${m.total_expected_cost_divines} Div`;
        costSub = `(~${Math.round(m.total_expected_cost_chaos)}c)`;
      } else {
        costMain = `~${Math.round(m.total_expected_cost_chaos)}c`;
        costSub = m.league ? `Liga ${m.league}` : "";
      }
    }

    const chanceStr = m.combined_stage_chance_pct != null ? `${m.combined_stage_chance_pct}%` : "—";
    const rollsStr = m.total_expected_attempts != null ? `~${Math.round(m.total_expected_attempts)} rolls` : "—";

    const allMods = [...(item.prefixes || []), ...(item.suffixes || [])];
    const checklistHtml = allMods
      .map((mod) => {
        const txt = mod.text || mod.text_template || mod.group;
        const t = mod.tier ? ` (T${mod.tier})` : "";
        return `<li><span class="chk-icon">✓</span><span>${txt}${t}</span></li>`;
      })
      .join("");

    const breakdownHtml = (m.currency_breakdown || [])
      .map((c) => {
        const iconUrl = getCurrencyIconUrl(c.name);
        const img = iconUrl
          ? `<img class="currency-mini-icon" src="${iconUrl}" alt="${c.name}" />`
          : `<span style="color:var(--cyan)">•</span>`;
        const qtyStr = c.count >= 10 ? Math.round(c.count) : c.count;
        return `<li>${img}<span>${qtyStr}x ${c.name}</span></li>`;
      })
      .join("");

    body.innerHTML = `
      <div class="kpi-grid">
        <div class="kpi-box">
          <span class="kpi-label">Custo Estimado</span>
          <span class="kpi-value">${costMain}</span>
          <span class="kpi-sub">${costSub}</span>
        </div>
        <div class="kpi-box">
          <span class="kpi-label">Chance / Ciclo</span>
          <span class="kpi-value">${chanceStr}</span>
          <span class="kpi-sub">ilvl ${plan.min_item_level}+</span>
        </div>
        <div class="kpi-box">
          <span class="kpi-label">Tentativas Médias</span>
          <span class="kpi-value">${rollsStr}</span>
          <span class="kpi-sub">${(plan.steps || []).length} passos</span>
        </div>
      </div>
      <ul class="target-checklist">${checklistHtml}</ul>
      ${breakdownHtml ? `<ul class="currency-breakdown">${breakdownHtml}</ul>` : ""}
    `;
  }

  // ===== RENDER COLUMN 2 (HERO): PASSO A PASSO TIMELINE =====
  function renderPlanHero() {
    const pill = $("plan-strategy-pill");
    const timeline = $("plan-timeline");
    const mcBox = $("mc-results-box");
    const altBox = $("alternatives-box");
    const btnMc = $("btn-run-mc");
    const btnAlt = $("btn-toggle-alts");
    const plan = state.currentPlan;

    mcBox.classList.add("hidden");
    altBox.classList.add("hidden");

    if (!plan) {
      pill.textContent = "Aguardando item ou modificadores selecionados...";
      timeline.innerHTML = `<div class="empty-state">Selecione afixos ou cole um item do PoE 1 para ver o guia passo a passo.</div>`;
      btnMc.disabled = true;
      btnAlt.disabled = true;
      return;
    }

    const m = plan.metrics || {};
    let costTag = "";
    if (m.prices_available && m.total_expected_cost_chaos != null) {
      costTag =
        m.total_expected_cost_divines >= 0.5
          ? ` · Custo Estimado: ~${m.total_expected_cost_divines} Divines`
          : ` · Custo Estimado: ~${Math.round(m.total_expected_cost_chaos)} Chaos`;
    }
    pill.textContent = `Método Principal: ${plan.strategy}${costTag}`;
    btnMc.disabled = false;
    btnAlt.disabled = !(plan.alternatives && plan.alternatives.length);

    const steps = plan.steps || [];
    // Find first non-completed step -> active
    let firstPendingIdx = steps.findIndex((s) => !state.completedSteps.has(s.step));
    if (firstPendingIdx === -1) firstPendingIdx = steps.length;

    timeline.innerHTML = "";
    steps.forEach((s, idx) => {
      const isDone = state.completedSteps.has(s.step);
      const isActive = idx === firstPendingIdx;
      const isFinal = idx === steps.length - 1 && !isDone && !isActive;

      let statusClass = "status-next";
      let badgeClass = "next";
      let badgeLabel = "○ PRÓXIMO PASSO";
      let dotSymbol = String(s.step);

      if (isDone) {
        statusClass = "status-done";
        badgeClass = "done";
        badgeLabel = "✓ CONCLUÍDO";
        dotSymbol = "✓";
      } else if (isActive) {
        statusClass = "status-active";
        badgeClass = "active";
        badgeLabel = "⚡ EM EXECUÇÃO";
        dotSymbol = "●";
      } else if (isFinal) {
        statusClass = "status-final";
        badgeClass = "final";
        badgeLabel = "★ FINALIZAÇÃO";
        dotSymbol = "★";
      }

      const row = document.createElement("div");
      row.className = `timeline-row ${statusClass}`;

      const statsParts = [];
      if (s.expected_attempts != null) statsParts.push(`~${s.expected_attempts}x tentativas`);
      if (s.chance_pct != null) statsParts.push(`Chance: ${s.chance_pct}%`);
      if (s.expected_cost_divines != null && s.expected_cost_divines >= 0.5) {
        statsParts.push(`~${s.expected_cost_divines} Div (~${Math.round(s.expected_cost_chaos)}c)`);
      } else if (s.expected_cost_chaos != null && s.expected_cost_chaos > 0) {
        statsParts.push(`~${Math.round(s.expected_cost_chaos)}c`);
      }

      const progressHtml = isActive
        ? `<div class="step-progress-bar">
             <div class="seg-track">
               ${Array.from({ length: 10 }, (_, i) => `<span class="seg ${i < 6 ? "filled" : ""}"></span>`).join("")}
             </div>
             <span>Clique no passo quando concluir esta etapa</span>
           </div>`
        : "";

      const tipHtml = s.tip ? `<div class="step-tip">💡 ${s.tip}</div>` : "";
      const iconsHtml = getMethodIconsHtml(`${s.method} ${s.title}`);

      row.innerHTML = `
        <div class="timeline-rail">
          <div class="timeline-dot" title="Clique para marcar como concluído">${dotSymbol}</div>
          <div class="timeline-line"></div>
        </div>
        <div class="step-card">
          <div class="step-top">
            <span class="step-tag-num">PASSO ${s.step}</span>
            <span class="step-status-badge ${badgeClass}">${badgeLabel}</span>
          </div>
          <div class="step-title-row">
            ${iconsHtml}
            <span class="step-title">${s.title}</span>
          </div>
          <p class="step-desc">${s.details}</p>
          ${statsParts.length ? `<div class="step-meta-stats">${statsParts.map((p) => `<span>${p}</span>`).join("<span>·</span>")}</div>` : ""}
          ${progressHtml}
          ${tipHtml}
        </div>
      `;

      const toggleDone = () => {
        if (state.completedSteps.has(s.step)) state.completedSteps.delete(s.step);
        else state.completedSteps.add(s.step);
        renderPlanHero();
      };
      row.querySelector(".timeline-dot").addEventListener("click", toggleDone);
      row.querySelector(".step-card").addEventListener("click", toggleDone);
      timeline.appendChild(row);
    });

    if (plan.alternatives && plan.alternatives.length) {
      altBox.innerHTML = `
        <strong style="color:var(--cyan)">🔀 Rotas Alternativas &amp; Dicas de Economia:</strong>
        <ul style="margin:0.4rem 0 0;padding-left:1.15rem">
          ${plan.alternatives.map((a) => `<li style="margin-bottom:0.25rem">${a}</li>`).join("")}
        </ul>
      `;
    }
  }

  // ===== RENDER COLUMN 3: PESQUISAR MODIFICADORES =====
  function renderPoolSidebar() {
    const area = $("pool-scroll-area");
    const pool = state.currentPool;
    const item = state.currentItem;

    if (!pool || !item) {
      area.innerHTML = `<div class="empty-state">Os modificadores disponíveis aparecerão aqui.</div>`;
      return;
    }

    const combinedQuery = `${state.activeChip} ${state.searchQuery}`.trim().toLowerCase();
    const tokens = combinedQuery ? combinedQuery.split(/\s+/).filter(Boolean) : [];
    const matchesSearch = (haystack) => !tokens.length || tokens.every((t) => haystack.includes(t));

    const interactive = state.mode === "builder";
    area.innerHTML = "";

    const sides = [
      {
        label: `PREFIXOS DISPONÍVEIS (${(item.prefixes || []).length}/${pool.max_prefixes})`,
        affix: "prefix",
        activeMods: item.prefixes || [],
        groups: pool.available_prefixes || [],
        canAdd: pool.open_prefixes > 0,
      },
      {
        label: `SUFIXOS DISPONÍVEIS (${(item.suffixes || []).length}/${pool.max_suffixes})`,
        affix: "suffix",
        activeMods: item.suffixes || [],
        groups: pool.available_suffixes || [],
        canAdd: pool.open_suffixes > 0,
      },
    ];

    sides.forEach((side) => {
      const sec = document.createElement("div");
      const h = document.createElement("div");
      h.className = "pool-section-title";
      h.textContent = side.label;
      sec.appendChild(h);

      const stack = document.createElement("div");
      stack.className = "mod-cards-stack";
      let countShown = 0;

      // 1. Show active mods on item with "Ativo" badge
      side.activeMods.forEach((m) => {
        const text = m.text || m.text_template || m.group;
        const hay = `${text} ${m.group || ""} ${m.source || ""} t${m.tier || ""}`.toLowerCase();
        if (!matchesSearch(hay)) return;
        countShown++;
        const card = document.createElement("div");
        card.className = "mod-pool-card active-mod";
        card.innerHTML = `
          <div class="mod-pool-main">
            <div class="mod-pool-title">T${m.tier || 1} · ${text}</div>
            <div class="mod-pool-sub">Fonte: ${m.source || "natural"} · ilvl ${m.required_level || 1}</div>
          </div>
          <span class="active-pill">Ativo</span>
        `;
        stack.appendChild(card);
      });

      // 2. Show available pool tiers (limit to 45 cards per side for snappy UI)
      for (const grp of side.groups) {
        if (countShown >= 45) break;
        for (const tier of grp.tiers || []) {
          if (countShown >= 45) break;
          const hay = `${grp.group} ${grp.source} ${grp.influence || ""} t${tier.tier} ${tier.text_template || ""}`.toLowerCase();
          if (!matchesSearch(hay)) continue;
          countShown++;

          const el = document.createElement(interactive ? "button" : "div");
          el.className = `mod-pool-card ${interactive ? "clickable" : ""}`;
          if (interactive) {
            el.disabled = !side.canAdd;
            el.addEventListener("click", () => {
              if (side.affix === "prefix") {
                if (state.selectedPrefixes.length >= pool.max_prefixes) return;
                state.selectedPrefixes.push({ ...tier, group: grp.group });
              } else {
                if (state.selectedSuffixes.length >= pool.max_suffixes) return;
                state.selectedSuffixes.push({ ...tier, group: grp.group });
              }
              syncBuilderItem();
            });
          }

          const rightBadge = interactive && side.canAdd ? `<span class="add-pill">+ Add</span>` : "";
          el.innerHTML = `
            <div class="mod-pool-main">
              <div class="mod-pool-title">T${tier.tier} · ${tier.text_template}</div>
              <div class="mod-pool-sub">Peso: ${tier.weight} &nbsp; Chance: ${tier.chance_pct}% · ${grp.source}</div>
            </div>
            ${rightBadge}
          `;
          stack.appendChild(el);
        }
      }

      if (!countShown) {
        const empty = document.createElement("div");
        empty.className = "empty-state";
        empty.textContent = side.canAdd
          ? "Nenhum afixo encontrado para esse filtro."
          : "Limite máximo atingido.";
        stack.appendChild(empty);
      }

      sec.appendChild(stack);
      area.appendChild(sec);
    });
  }

  // ===== MODE SWITCHING & ACTIONS =====
  function switchMode(mode) {
    state.mode = mode;
    document.querySelectorAll(".nav-link").forEach((btn) => {
      const active = btn.dataset.mode === mode;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", String(active));
    });
    $("strip-paste").classList.toggle("hidden", mode !== "paste");
    $("strip-builder").classList.toggle("hidden", mode !== "builder");
    if (mode === "builder") {
      syncBuilderItem();
    }
  }

  async function handleParse() {
    const text = $("paste-input").value.trim();
    const errBox = $("paste-error");
    const statusPill = $("paste-status-pill");
    errBox.classList.add("hidden");

    if (!text) {
      errBox.textContent = "Cole o texto de um item do Path of Exile 1 antes de analisar.";
      errBox.classList.remove("hidden");
      return;
    }

    try {
      const data = await apiPost("/api/parse", { text });
      state.currentItem = data.item;
      state.currentPool = data.pool;
      state.completedSteps = new Set([1]);

      statusPill.textContent = `✓ Item detectado: ${data.item.name || data.item.base_name} (${data.item.base_name} · ilvl ${data.item.item_level} · ${data.item.rarity})`;
      statusPill.classList.remove("hidden");
      $("btn-toggle-paste-box").classList.remove("hidden");
      $("paste-box-wrap").classList.add("hidden");
      state.pasteCollapsed = true;

      if (data.item.prefixes.length || data.item.suffixes.length) {
        state.currentPlan = await apiPost("/api/plan", {
          item_class: data.item.item_class,
          base_name: data.item.base_name,
          tags: data.item.tags,
          item_level: data.item.item_level,
          influences: data.item.influences,
          prefixes: data.item.prefixes,
          suffixes: data.item.suffixes,
        });
      } else {
        state.currentPlan = null;
      }

      renderItemCard();
      renderMetricsCard();
      renderPlanHero();
      renderPoolSidebar();
    } catch (err) {
      errBox.textContent = err.message;
      errBox.classList.remove("hidden");
    }
  }

  async function syncBuilderItem() {
    if (!state.selectedClass) return;
    const meta = state.catalog?.classes?.[state.selectedClass];
    const maxP = meta ? meta.max_prefixes : 3;
    const maxS = meta ? meta.max_suffixes : 3;
    $("builder-limits-badge").textContent = `Limites: ${maxP}P / ${maxS}S`;

    state.currentItem = {
      name: state.selectedBase || state.selectedClass,
      base_name: state.selectedBase || "",
      item_class: state.selectedClass,
      rarity: maxP === 1 ? "Magic" : "Rare",
      item_level: state.ilvl,
      influences: state.influences,
      max_prefixes: maxP,
      max_suffixes: maxS,
      prefixes: state.selectedPrefixes,
      suffixes: state.selectedSuffixes,
      implicits: [],
    };

    state.currentPool = await apiPost("/api/pool", {
      item_class: state.selectedClass,
      base_name: state.selectedBase,
      item_level: state.ilvl,
      influences: state.influences,
      prefixes: state.selectedPrefixes,
      suffixes: state.selectedSuffixes,
      sources: state.sources,
    });

    if (state.selectedPrefixes.length || state.selectedSuffixes.length) {
      try {
        state.currentPlan = await apiPost("/api/plan", {
          item_class: state.selectedClass,
          base_name: state.selectedBase,
          item_level: state.ilvl,
          influences: state.influences,
          prefixes: state.selectedPrefixes,
          suffixes: state.selectedSuffixes,
        });
        state.completedSteps = new Set([1]);
      } catch {
        state.currentPlan = null;
      }
    } else {
      state.currentPlan = null;
    }

    renderItemCard();
    renderMetricsCard();
    renderPlanHero();
    renderPoolSidebar();
  }

  async function loadBasesForClass(itemClass) {
    if (!state.basesByClass[itemClass]) {
      const data = await apiGet(`/api/bases?item_class=${encodeURIComponent(itemClass)}`);
      state.basesByClass[itemClass] = data.bases || [];
    }
    const bases = state.basesByClass[itemClass];
    const sel = $("builder-base");
    sel.innerHTML = "";
    bases.forEach((b) => {
      const opt = document.createElement("option");
      opt.value = b.name;
      opt.textContent = `${b.name} (drop lvl ${b.drop_level})`;
      sel.appendChild(opt);
    });
    state.selectedBase = bases[0]?.name || null;

    const meta = state.catalog?.classes?.[itemClass];
    const supportsInf = Boolean(meta?.supports_influences);
    const infBox = $("influences-container");
    infBox.classList.toggle("disabled", !supportsInf);
    infBox.querySelectorAll('input[name="influence"]').forEach((cb) => {
      cb.disabled = !supportsInf;
      if (!supportsInf) cb.checked = false;
    });
    if (!supportsInf) state.influences = [];
  }

  async function handleRunMonteCarlo() {
    if (!state.currentPlan) return;
    const mcBox = $("mc-results-box");
    mcBox.classList.remove("hidden");
    mcBox.innerHTML = `<span style="color:var(--cyan)">Rodando 4.000 simulações Monte Carlo (seed fixa 33042)...</span>`;
    try {
      const res = await apiPost("/api/simulate", { plan: state.currentPlan, trials: 4000, seed: 33042 });
      const fmt = (chaos, divs) => (divs != null && divs >= 0.5 ? `~${divs} Div (${Math.round(chaos)}c)` : `~${Math.round(chaos)}c`);
      mcBox.innerHTML = `
        <strong style="color:var(--cyan)">📊 Resultado Monte Carlo (${res.trials} simulações · seed ${res.seed})</strong>
        <div class="mc-grid">
          <div class="mc-stat"><span>Média</span><strong>${fmt(res.mean_chaos, res.mean_divines)}</strong></div>
          <div class="mc-stat"><span>Mediana (p50)</span><strong>${fmt(res.p50_chaos, res.p50_divines)}</strong></div>
          <div class="mc-stat"><span>Pior Caso (p90)</span><strong>${fmt(res.p90_chaos, res.p90_divines)}</strong></div>
          <div class="mc-stat"><span>Extremo (p95)</span><strong>${fmt(res.p95_chaos, res.p95_divines)}</strong></div>
        </div>
      `;
    } catch (err) {
      mcBox.innerHTML = `<span style="color:var(--danger)">Erro na simulação: ${err.message}</span>`;
    }
  }

  function handleExportJson() {
    const payload = {
      exported_at: new Date().toISOString(),
      item: state.currentItem,
      plan: state.currentPlan,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `poecraft-${(state.currentItem?.base_name || "plan").toLowerCase().replace(/\s+/g, "_")}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function initApp() {
    try {
      state.iconsMap = await apiGet("/icons_map.json");
    } catch {
      state.iconsMap = {};
    }
    try {
      state.baseIconsMap = await apiGet("/base_icons_map.json");
    } catch {
      state.baseIconsMap = { bases: {}, class_fallback: {} };
    }
    try {
      state.economy = await apiGet("/api/economy");
      const pill = $("economy-badge");
      if (state.economy.available) {
        pill.textContent = `Liga: ${state.economy.league} · 1 Div = ${Math.round(state.economy.divine_chaos)}c`;
      } else {
        pill.textContent = "Preços offline";
      }
    } catch {
      $("economy-badge").textContent = "Preços offline";
    }

    state.catalog = await apiGet("/api/catalog");
    const classSel = $("builder-class");
    classSel.innerHTML = "";
    const byCat = {};
    Object.values(state.catalog.classes || {}).forEach((meta) => {
      const cat = meta.category || "other";
      if (!byCat[cat]) byCat[cat] = [];
      byCat[cat].push(meta);
    });
    Object.keys(byCat).forEach((cat) => {
      const grp = document.createElement("optgroup");
      grp.label = CATEGORY_LABELS[cat] || cat;
      byCat[cat]
        .sort((a, b) => a.item_class.localeCompare(b.item_class))
        .forEach((meta) => {
          const opt = document.createElement("option");
          opt.value = meta.item_class;
          opt.textContent = `${meta.item_class} (${meta.max_prefixes}P/${meta.max_suffixes}S)`;
          grp.appendChild(opt);
        });
      classSel.appendChild(grp);
    });

    const firstClass = Object.keys(state.catalog.classes || {})[0];
    if (firstClass) {
      state.selectedClass = firstClass;
      classSel.value = firstClass;
      await loadBasesForClass(firstClass);
    }

    // Auto-load Honour Nails example on first open so dashboard looks alive immediately
    $("paste-input").value = SAMPLES.gloves;
    await handleParse();
  }

  function bindEvents() {
    document.querySelectorAll(".nav-link").forEach((btn) => {
      btn.addEventListener("click", () => switchMode(btn.dataset.mode));
    });

    document.querySelectorAll("[data-sample]").forEach((btn) => {
      btn.addEventListener("click", () => {
        switchMode("paste");
        $("paste-input").value = SAMPLES[btn.dataset.sample] || "";
        handleParse();
      });
    });

    $("btn-new-craft").addEventListener("click", () => {
      state.selectedPrefixes = [];
      state.selectedSuffixes = [];
      switchMode("builder");
    });

    $("btn-parse").addEventListener("click", handleParse);
    $("btn-toggle-paste-box").addEventListener("click", () => {
      state.pasteCollapsed = !state.pasteCollapsed;
      $("paste-box-wrap").classList.toggle("hidden", state.pasteCollapsed);
    });

    $("btn-clear-paste").addEventListener("click", () => {
      $("paste-input").value = "";
      $("paste-box-wrap").classList.remove("hidden");
      $("paste-status-pill").classList.add("hidden");
      $("btn-toggle-paste-box").classList.add("hidden");
      $("paste-error").classList.add("hidden");
      state.currentItem = null;
      state.currentPool = null;
      state.currentPlan = null;
      renderItemCard();
      renderMetricsCard();
      renderPlanHero();
      renderPoolSidebar();
    });

    $("builder-class").addEventListener("change", async (e) => {
      state.selectedClass = e.target.value;
      state.selectedPrefixes = [];
      state.selectedSuffixes = [];
      await loadBasesForClass(state.selectedClass);
      await syncBuilderItem();
    });

    $("builder-base").addEventListener("change", async (e) => {
      state.selectedBase = e.target.value;
      await syncBuilderItem();
    });

    $("builder-ilvl").addEventListener("input", async (e) => {
      state.ilvl = Math.max(1, Math.min(100, Number(e.target.value) || 1));
      await syncBuilderItem();
    });

    document.querySelectorAll('input[name="influence"]').forEach((cb) => {
      cb.addEventListener("change", async () => {
        state.influences = Array.from(
          document.querySelectorAll('input[name="influence"]:checked')
        ).map((el) => el.value);
        await syncBuilderItem();
      });
    });

    document.querySelectorAll('input[name="source"]').forEach((cb) => {
      cb.addEventListener("change", async () => {
        state.sources = Array.from(
          document.querySelectorAll('input[name="source"]:checked')
        ).map((el) => el.value);
        await syncBuilderItem();
      });
    });

    $("btn-plan-builder").addEventListener("click", syncBuilderItem);
    $("btn-reset-builder").addEventListener("click", () => {
      state.selectedPrefixes = [];
      state.selectedSuffixes = [];
      syncBuilderItem();
    });

    $("mod-search-input").addEventListener("input", (e) => {
      state.searchQuery = e.target.value;
      renderPoolSidebar();
    });

    document.querySelectorAll("#quick-chips .chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        document.querySelectorAll("#quick-chips .chip").forEach((c) => c.classList.remove("active"));
        chip.classList.add("active");
        state.activeChip = chip.dataset.chip || "";
        renderPoolSidebar();
      });
    });

    $("btn-run-mc").addEventListener("click", handleRunMonteCarlo);
    $("btn-toggle-alts").addEventListener("click", () => {
      $("alternatives-box").classList.toggle("hidden");
    });

    $("btn-export-json").addEventListener("click", handleExportJson);
    $("btn-top-export").addEventListener("click", handleExportJson);
  }

  document.addEventListener("DOMContentLoaded", () => {
    bindEvents();
    initApp();
  });
})();
