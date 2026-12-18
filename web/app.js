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
    // Builder state (auto influences & auto ilvl!)
    selectedClass: null,
    selectedBase: null,
    maxReqLevel: null, // null = highest tier available
    detectedInfluences: [],
    selectedPrefixes: [],
    selectedSuffixes: [],
    // Active dashboard state
    currentItem: null,
    currentPool: null,
    currentPlan: null,
    activeMethodIdx: 0,
    completedSteps: new Set(),
    searchQuery: "",
    activeChip: "",
    activeSourceChip: "",
    pasteCollapsed: false,
    // AI guide & saved history state
    currentAiGuide: null,
    aiHistory: [],
    activeHistoryId: null,
    matchedHistoryEntry: null,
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

  function getActiveMethodObj() {
    if (!state.currentPlan) return null;
    const methods = state.currentPlan.methods || [];
    if (methods.length) {
      return methods[Math.min(state.activeMethodIdx, methods.length - 1)];
    }
    return {
      id: "primary",
      title: `Método 1: ${state.currentPlan.strategy}`,
      summary: "",
      strategy: state.currentPlan.strategy,
      steps: state.currentPlan.steps || [],
      metrics: state.currentPlan.metrics || {},
    };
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
      ["scouring", "Orb of Scouring"],
      ["alteration", "Orb of Alteration"],
      ["augmentation", "Orb of Augmentation"],
      ["regal", "Regal Orb"],
      ["exalted", "Exalted Orb"],
      ["annulment", "Orb of Annulment"],
      ["divine", "Divine Orb"],
      ["instilling", "Instilling Orb"],
      ["enkindling", "Enkindling Orb"],
      ["essence of wrath", "Deafening Essence of Wrath"],
      ["essence of anger", "Deafening Essence of Anger"],
      ["essence of hatred", "Deafening Essence of Hatred"],
      ["essence of desolation", "Essence of Desolation"],
      ["essence of insanity", "Essence of Insanity"],
      ["essence", "Deafening Essence of Wrath"],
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
    if (text.includes("recombinator")) {
      return `<svg class="method-svg-icon" viewBox="0 0 24 24" fill="none"><circle cx="8" cy="12" r="5" stroke="#22d3ee" stroke-width="1.8" fill="rgba(34,211,238,0.12)"/><circle cx="16" cy="12" r="5" stroke="#a855f7" stroke-width="1.8" fill="rgba(168,85,247,0.12)"/></svg>`;
    }
    if (text.includes("harvest")) {
      return `<svg class="method-svg-icon" viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="10" fill="#102a22" stroke="#10b981" stroke-width="1.8"/><path d="M12 6C9 9 9 14 12 18C15 14 15 9 12 6Z" fill="#10b981"/></svg>`;
    }
    if (text.includes("bench") || text.includes("metacraft") || text.includes("cannot be changed")) {
      return `<svg class="method-svg-icon" viewBox="0 0 24 24" fill="none"><rect x="3" y="5" width="18" height="14" rx="3" fill="#192134" stroke="#22d3ee" stroke-width="1.8"/><path d="M7 10H17M7 14H13" stroke="#22d3ee" stroke-width="1.8" stroke-linecap="round"/></svg>`;
    }
    return `<svg class="method-svg-icon" viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="9" fill="#192134" stroke="#a855f7" stroke-width="1.8"/><circle cx="12" cy="12" r="3" fill="#22d3ee"/></svg>`;
  }

  function updateAutoBadges() {
    const ilvlEl = $("auto-ilvl-value");
    const infEl = $("auto-inf-value");
    const infPill = $("auto-inf-pill");

    if (state.currentPlan) {
      const rec = state.currentPlan.recommended_ilvl;
      const safe = state.currentPlan.max_safe_ilvl;
      ilvlEl.textContent = safe && safe >= rec ? `${rec}–${safe} (Req ≤ ${state.maxReqLevel})` : `${rec}`;
    } else if (state.maxReqLevel) {
      ilvlEl.textContent = `Req Lvl ≤ ${state.maxReqLevel}`;
    } else {
      ilvlEl.textContent = "Auto (melhor tier)";
    }

    const infs = state.detectedInfluences || [];
    if (infs.length) {
      infEl.textContent = infs.map((i) => i.charAt(0).toUpperCase() + i.slice(1)).join(" + ");
      infPill.classList.add("has-inf");
    } else {
      infEl.textContent = "Nenhuma (auto)";
      infPill.classList.remove("has-inf");
    }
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
    const infList = state.currentPlan?.detected_influences?.length
      ? state.currentPlan.detected_influences
      : item.influences || [];
    infList.forEach((inf) => {
      badges.push(`<span class="mini-badge">${inf.charAt(0).toUpperCase() + inf.slice(1)}</span>`);
    });
    if (item.is_fractured) {
      badges.push(`<span class="mini-badge fractured">Fractured</span>`);
    }

    const displayIlvl = state.currentPlan?.recommended_ilvl || item.item_level;
    const displayReqLvl = state.currentPlan?.item_equip_level;
    const metaParts = [
      state.mode === "builder" ? `ilvl Ideal: ${displayIlvl}` : `Item Level: ${item.item_level}`,
      item.item_class,
    ];
    if (displayReqLvl) metaParts.push(`Req Lvl ${displayReqLvl}`);
    if (item.quality) metaParts.push(`Q+${item.quality}%`);
    if (item.sockets) metaParts.push(item.sockets);

    const drawMods = (list, kind, labelTag) => {
      if (!list.length) return `<li class="item-mod-li" style="color:var(--muted)">Nenhum</li>`;
      return list
        .map((m, idx) => {
          const txt = m.text || m.text_template || m.group;
          const tier = m.tier ? `T${m.tier}: ` : "";
          const infTag = m.influence ? ` <span class="src-tag">${m.influence}</span>` : "";
          const rmBtn =
            state.mode === "builder"
              ? `<button class="rm-x" data-rm-affix="${kind}" data-rm-idx="${idx}" title="Remover">×</button>`
              : "";
          return `<li class="item-mod-li ${kind}"><span>• ${tier}${txt} [${labelTag}${idx + 1}]${infTag}</span>${rmBtn}</li>`;
        })
        .join("");
    };

    const implHtml = implicits.length
      ? `<div class="item-group-label">IMPLÍCITOS (${implicits.length})</div>
         <ul class="item-mod-ul">${implicits.map((l) => `<li class="item-mod-li implicit">• ${l}</li>`).join("")}</ul>`
      : "";

    const warnNotes = [...(item.warnings || []), ...(state.currentPlan?.warnings || [])];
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
    const activeMethod = getActiveMethodObj();
    const item = state.currentItem;

    if (!plan || !activeMethod || !item) {
      body.innerHTML = `<div class="empty-state">Analise um item ou selecione afixos para ver métricas e custos.</div>`;
      return;
    }

    const m = activeMethod.metrics || plan.metrics || {};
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
          <span class="kpi-label">ilvl Ideal</span>
          <span class="kpi-value">ilvl ${plan.recommended_ilvl || plan.min_item_level}</span>
          <span class="kpi-sub">Req Lvl ${plan.item_equip_level || "—"}</span>
        </div>
        <div class="kpi-box">
          <span class="kpi-label">Tentativas Médias</span>
          <span class="kpi-value">${rollsStr}</span>
          <span class="kpi-sub">Chance: ${chanceStr}</span>
        </div>
      </div>
      <ul class="target-checklist">${checklistHtml}</ul>
      ${breakdownHtml ? `<ul class="currency-breakdown">${breakdownHtml}</ul>` : ""}
    `;
  }

  // ===== RENDER COLUMN 2 (HERO): PASSO A PASSO + MÉTODOS + POR QUE EVITAR =====
  function renderPlanHero() {
    const tabsEl = $("plan-method-tabs");
    const pill = $("plan-strategy-pill");
    const ilvlBanner = $("plan-ilvl-banner");
    const summaryEl = $("plan-method-summary");
    const timeline = $("plan-timeline");
    const avoidBox = $("avoid-methods-box");
    const mcBox = $("mc-results-box");
    const altBox = $("alternatives-box");
    const btnMc = $("btn-run-mc");
    const btnAlt = $("btn-toggle-alts");
    const plan = state.currentPlan;
    const activeMethod = getActiveMethodObj();

    mcBox.classList.add("hidden");
    altBox.classList.add("hidden");

    if (!plan || !activeMethod) {
      tabsEl.classList.add("hidden");
      ilvlBanner.classList.add("hidden");
      summaryEl.classList.add("hidden");
      avoidBox.classList.add("hidden");
      pill.textContent = "Aguardando item ou modificadores selecionados...";
      timeline.innerHTML = `<div class="empty-state">Selecione afixos ou cole um item do PoE 1 para ver os métodos de craft (Base Fraturada/Essência, Recombinator e Por que evitar outros caminhos).</div>`;
      btnMc.disabled = true;
      btnAlt.disabled = true;
      return;
    }

    // Method Tabs (Método 1, Método 2: Recombinator)
    const methods = plan.methods || [];
    if (methods.length > 1) {
      tabsEl.innerHTML = "";
      methods.forEach((mObj, idx) => {
        const btn = document.createElement("button");
        btn.className = `method-tab ${idx === state.activeMethodIdx ? "active" : ""}`;
        const shortTitle = mObj.title.length > 38 ? `${mObj.title.slice(0, 38)}…` : mObj.title;
        btn.innerHTML = `<span>${shortTitle}</span>${mObj.badge ? `<span class="method-tab-badge">${mObj.badge}</span>` : ""}`;
        btn.addEventListener("click", () => {
          state.activeMethodIdx = idx;
          state.completedSteps = new Set([1]);
          renderPlanHero();
          renderMetricsCard();
        });
        tabsEl.appendChild(btn);
      });
      tabsEl.classList.remove("hidden");
    } else {
      tabsEl.classList.add("hidden");
    }

    const m = activeMethod.metrics || plan.metrics || {};
    let costTag = "";
    if (m.prices_available && m.total_expected_cost_chaos != null) {
      costTag =
        m.total_expected_cost_divines >= 0.5
          ? ` · Custo Estimado: ~${m.total_expected_cost_divines} Divines`
          : ` · Custo Estimado: ~${Math.round(m.total_expected_cost_chaos)} Chaos`;
    }
    pill.textContent = `${activeMethod.title}${costTag}`;

    if (plan.ilvl_reason) {
      ilvlBanner.innerHTML = `🎯 <strong>Melhor ilvl:</strong> ${plan.ilvl_reason}.`;
      ilvlBanner.classList.remove("hidden");
    } else {
      ilvlBanner.classList.add("hidden");
    }

    if (activeMethod.summary) {
      summaryEl.textContent = activeMethod.summary;
      summaryEl.classList.remove("hidden");
    } else {
      summaryEl.classList.add("hidden");
    }

    btnMc.disabled = false;
    btnAlt.disabled = !(plan.alternatives && plan.alternatives.length);

    const steps = activeMethod.steps || [];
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

    // "Por que evitar outros caminhos"
    if (plan.avoid_methods && plan.avoid_methods.length) {
      avoidBox.innerHTML = `
        <h4>⚠ Por que evitar outros caminhos</h4>
        <ul>
          ${plan.avoid_methods.map((av) => `<li><strong>${av.method}:</strong> ${av.reason}</li>`).join("")}
        </ul>
      `;
      avoidBox.classList.remove("hidden");
    } else {
      avoidBox.classList.add("hidden");
    }

    if (plan.alternatives && plan.alternatives.length) {
      altBox.innerHTML = `
        <strong style="color:var(--cyan)">💡 Dicas Extras (Crafting Bench / Harvest / Eldritch):</strong>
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
    const srcFilter = state.activeSourceChip;
    const matchesSearch = (haystack, source) => {
      if (srcFilter && source !== srcFilter) return false;
      return !tokens.length || tokens.every((t) => haystack.includes(t));
    };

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

      // 1. Active mods on item
      side.activeMods.forEach((m) => {
        const text = m.text || m.text_template || m.group;
        const hay = `${text} ${m.group || ""} ${m.source || ""} ${m.influence || ""} t${m.tier || ""}`.toLowerCase();
        if (!matchesSearch(hay, m.source || "natural")) return;
        countShown++;
        const card = document.createElement("div");
        card.className = "mod-pool-card active-mod";
        card.innerHTML = `
          <div class="mod-pool-main">
            <div class="mod-pool-title">T${m.tier || 1} · ${text}</div>
            <div class="mod-pool-sub">Fonte: ${m.influence || m.source || "natural"} · ilvl ${m.required_level || 1}</div>
          </div>
          <span class="active-pill">Ativo</span>
        `;
        stack.appendChild(card);
      });

      // 2. Available pool tiers (limit to 60 cards per side for smooth performance)
      for (const grp of side.groups) {
        if (countShown >= 60) break;
        for (const tier of grp.tiers || []) {
          if (countShown >= 60) break;
          const hay = `${grp.group} ${grp.source} ${grp.influence || ""} ${tier.essence_name || ""} t${tier.tier} ${tier.text_template || ""}`.toLowerCase();
          if (!matchesSearch(hay, grp.source)) continue;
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

          let badgeTag = "";
          if (grp.influence) {
            badgeTag = `<span class="src-tag">${grp.influence}</span>`;
          } else if (grp.source === "essence") {
            badgeTag = `<span class="src-tag essence">${tier.essence_name || "essence"}</span>`;
          } else if (grp.source !== "natural") {
            badgeTag = `<span class="src-tag ${grp.source}">${grp.source}</span>`;
          }

          const eqStr = tier.equip_level ? `Req Lvl ${tier.equip_level}` : `ilvl ${tier.required_level}`;
          const rightBadge = interactive && side.canAdd ? `<span class="add-pill">+ Add</span>` : "";
          el.innerHTML = `
            <div class="mod-pool-main">
              <div class="mod-pool-title">T${tier.tier} · ${tier.text_template}${badgeTag}</div>
              <div class="mod-pool-sub">Peso: ${tier.weight} · Chance: ${tier.chance_pct}% · ${eqStr} (ilvl ${tier.required_level})</div>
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
          ? "Nenhum afixo encontrado para esse filtro / Level Req."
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
      state.activeMethodIdx = 0;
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
      checkHistoryMatchForCurrentItem();
    } catch (err) {
      errBox.textContent = err.message;
      errBox.classList.remove("hidden");
    }
  }

  function populateBaseSelectForClass(itemClass) {
    const bases = state.basesByClass[itemClass] || [];
    const sel = $("builder-base");
    const prev = state.selectedBase;
    sel.innerHTML = "";

    const reqCap = state.maxReqLevel;
    const eligible = reqCap ? bases.filter((b) => b.drop_level <= reqCap) : bases;
    const listToShow = eligible.length ? eligible : bases;

    listToShow.forEach((b) => {
      const opt = document.createElement("option");
      opt.value = b.name;
      opt.textContent = `${b.name} (req lvl ${b.drop_level})`;
      sel.appendChild(opt);
    });

    if (prev && listToShow.some((b) => b.name === prev)) {
      sel.value = prev;
      state.selectedBase = prev;
    } else {
      // Pick highest equippable base by default
      const best = listToShow[listToShow.length - 1];
      state.selectedBase = best?.name || null;
      if (state.selectedBase) sel.value = state.selectedBase;
    }
  }

  async function syncBuilderItem() {
    if (!state.selectedClass) return;
    const meta = state.catalog?.classes?.[state.selectedClass];
    const maxP = meta ? meta.max_prefixes : 3;
    const maxS = meta ? meta.max_suffixes : 3;
    $("builder-limits-badge").textContent = `Limites: ${maxP}P / ${maxS}S`;

    // Pool automatically exposes ALL sources & ALL influences (capped to 2 once 2 influences are picked)
    state.currentPool = await apiPost("/api/pool", {
      item_class: state.selectedClass,
      base_name: state.selectedBase,
      item_level: null,
      max_req_level: state.maxReqLevel,
      auto_influences: true,
      prefixes: state.selectedPrefixes,
      suffixes: state.selectedSuffixes,
      sources: null,
    });

    state.detectedInfluences = state.currentPool.detected_influences || [];

    if (state.selectedPrefixes.length || state.selectedSuffixes.length) {
      try {
        state.currentPlan = await apiPost("/api/plan", {
          item_class: state.selectedClass,
          base_name: state.selectedBase,
          item_level: null,
          max_req_level: state.maxReqLevel,
          influences: state.detectedInfluences,
          prefixes: state.selectedPrefixes,
          suffixes: state.selectedSuffixes,
        });
        state.activeMethodIdx = 0;
        state.completedSteps = new Set([1]);
      } catch {
        state.currentPlan = null;
      }
    } else {
      state.currentPlan = null;
    }

    state.currentItem = {
      name: state.currentPlan?.base_name || state.selectedBase || state.selectedClass,
      base_name: state.currentPlan?.base_name || state.selectedBase || "",
      item_class: state.selectedClass,
      rarity: maxP === 1 ? "Magic" : "Rare",
      item_level: state.currentPlan?.recommended_ilvl || state.currentPool.item_level || 86,
      influences: state.detectedInfluences,
      max_prefixes: maxP,
      max_suffixes: maxS,
      prefixes: state.selectedPrefixes,
      suffixes: state.selectedSuffixes,
      implicits: [],
    };

    updateAutoBadges();
    renderItemCard();
    renderMetricsCard();
    renderPlanHero();
    renderPoolSidebar();
    checkHistoryMatchForCurrentItem();
  }

  async function loadBasesForClass(itemClass) {
    if (!state.basesByClass[itemClass]) {
      const data = await apiGet(`/api/bases?item_class=${encodeURIComponent(itemClass)}`);
      state.basesByClass[itemClass] = data.bases || [];
    }
    populateBaseSelectForClass(itemClass);
  }

  async function handleRunMonteCarlo() {
    const activeMethod = getActiveMethodObj();
    if (!activeMethod) return;
    const mcBox = $("mc-results-box");
    mcBox.classList.remove("hidden");
    mcBox.innerHTML = `<span style="color:var(--cyan)">Rodando 4.000 simulações Monte Carlo para ${activeMethod.title} (seed fixa 33042)...</span>`;
    try {
      const res = await apiPost("/api/simulate", { plan: activeMethod, trials: 4000, seed: 33042 });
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

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderSimpleMarkdown(md) {
    const escaped = escapeHtml(md || "");
    const lines = escaped.split("\n");
    const out = [];
    let inUl = false;
    const closeUl = () => {
      if (inUl) {
        out.push("</ul>");
        inUl = false;
      }
    };
    const inlineFmt = (txt) =>
      txt
        .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
        .replace(/`([^`]+)`/g, "<code>$1</code>");

    lines.forEach((raw) => {
      const line = raw.trim();
      if (!line) {
        closeUl();
        return;
      }
      if (line.startsWith("### ")) {
        closeUl();
        out.push(`<h4>${inlineFmt(line.slice(4))}</h4>`);
      } else if (line.startsWith("## ") || line.startsWith("# ")) {
        closeUl();
        out.push(`<h3>${inlineFmt(line.replace(/^#+\s+/, ""))}</h3>`);
      } else if (/^[-*]\s+/.test(line)) {
        if (!inUl) {
          out.push("<ul>");
          inUl = true;
        }
        out.push(`<li>${inlineFmt(line.replace(/^[-*]\s+/, ""))}</li>`);
      } else {
        closeUl();
        out.push(`<p>${inlineFmt(line)}</p>`);
      }
    });
    closeUl();
    return out.join("");
  }

  function formatHistoryDate(isoStr) {
    if (!isoStr) return "";
    try {
      const d = new Date(isoStr);
      return d.toLocaleString("pt-BR", {
        day: "2-digit",
        month: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
      });
    } catch {
      return isoStr;
    }
  }

  function buildMarkdownReport() {
    const item = state.currentItem;
    const lines = [];
    const title = item ? `${item.name || item.base_name} (${item.base_name || item.item_class})` : "PoECraft Item";
    lines.push(`# PoECraft — ${title}`);
    lines.push("");
    if (item) {
      lines.push(`- **Classe:** ${item.item_class || "-"}`);
      lines.push(`- **Base:** ${item.base_name || "-"}`);
      lines.push(`- **Item Level:** ${item.item_level || "-"}`);
      if (item.influences && item.influences.length) {
        lines.push(`- **Influências:** ${item.influences.join(", ")}`);
      }
      const mods = [...(item.prefixes || []), ...(item.suffixes || [])];
      if (mods.length) {
        lines.push("");
        lines.push("## Modificadores");
        mods.forEach((m) => {
          const kind = (item.prefixes || []).includes(m) ? "Prefixo" : "Sufixo";
          lines.push(`- [${kind} | T${m.tier ?? "?"}] ${m.text || m.text_template || m.id}`);
        });
      }
    }
    if (state.currentAiGuide && state.currentAiGuide.guide) {
      lines.push("");
      lines.push(
        `## Guia de Craft com IA (${state.currentAiGuide.provider === "gemini" ? "Google AI Studio" : "Ollama Local"} · ${state.currentAiGuide.model})`
      );
      lines.push("");
      lines.push(state.currentAiGuide.guide);
    } else if (state.currentPlan && state.currentPlan.steps && state.currentPlan.steps.length) {
      lines.push("");
      lines.push(`## Guia Determinístico (${state.currentPlan.strategy})`);
      state.currentPlan.steps.forEach((st) => {
        lines.push(`${st.step}. **${st.title}** (${st.method}): ${st.description}`);
      });
    } else {
      lines.push("");
      lines.push("*(Nenhum guia gerado ainda para este item.)*");
    }
    return lines.join("\n");
  }

  function downloadFile(filename, content, mimeType) {
    const blob = new Blob([content], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  }

  function showExportFeedback(msg) {
    const box = $("export-modal-feedback");
    if (!box) return;
    box.textContent = msg;
    box.classList.remove("hidden");
  }

  function handleExportMarkdown() {
    const slug = (state.currentItem?.base_name || "craft").toLowerCase().replace(/[^a-z0-9]+/g, "_");
    downloadFile(`poecraft-${slug}.md`, buildMarkdownReport(), "text/markdown;charset=utf-8");
    showExportFeedback(`✓ Arquivo poecraft-${slug}.md baixado com sucesso!`);
  }

  async function handleCopyMarkdown() {
    const text = buildMarkdownReport();
    try {
      await navigator.clipboard.writeText(text);
      showExportFeedback("✓ Guia copiado! Cole (Ctrl+V) no Discord ou Bloco de Notas.");
      const quickBtn = $("btn-copy-ai-guide");
      if (quickBtn) {
        const orig = quickBtn.textContent;
        quickBtn.textContent = "✓ Copiado!";
        setTimeout(() => {
          quickBtn.textContent = orig;
        }, 1800);
      }
    } catch {
      showExportFeedback("Não foi possível copiar automaticamente. Use 'Baixar Guia Legível (.md)'.");
    }
  }

  function handleExportJson() {
    const payload = {
      exported_at: new Date().toISOString(),
      item: state.currentItem,
      ai_guide: state.currentAiGuide,
      plan: state.currentPlan,
    };
    const slug = (state.currentItem?.base_name || "plan").toLowerCase().replace(/[^a-z0-9]+/g, "_");
    downloadFile(`poecraft-${slug}.json`, JSON.stringify(payload, null, 2), "application/json;charset=utf-8");
    showExportFeedback(`✓ Backup poecraft-${slug}.json baixado com sucesso!`);
  }

  function openExportModal() {
    $("export-modal-feedback").classList.add("hidden");
    $("export-modal").classList.remove("hidden");
  }

  function closeExportModal() {
    $("export-modal").classList.add("hidden");
  }

  function displayAiGuide(guideObj, fromHistory = false) {
    state.currentAiGuide = guideObj;
    const outCard = $("ai-output-card");
    const emptyHint = $("ai-empty-hint");
    const errBox = $("ai-error");
    if (errBox) errBox.classList.add("hidden");
    if (emptyHint) emptyHint.classList.add("hidden");

    const provLabel = guideObj.provider === "gemini" ? "Google AI Studio" : "Ollama Local";
    const originTag = fromHistory
      ? `📜 Carregado do histórico (${formatHistoryDate(guideObj.created_at)}) — 0 chamadas de API`
      : `✨ Recém-gerado e salvo no histórico`;
    $("ai-output-meta").textContent = `${originTag} · ${provLabel} (${guideObj.model})`;
    $("ai-output-content").innerHTML = renderSimpleMarkdown(guideObj.guide || "");
    outCard.classList.remove("hidden");
  }

  function checkHistoryMatchForCurrentItem() {
    const banner = $("ai-history-match-banner");
    const bannerText = $("ai-history-match-text");
    if (!banner || !state.currentItem) {
      if (banner) banner.classList.add("hidden");
      state.matchedHistoryEntry = null;
      return;
    }
    const curBase = (state.currentItem.base_name || "").toLowerCase();
    const curClass = (state.currentItem.item_class || "").toLowerCase();
    const curMods = [...(state.currentItem.prefixes || []), ...(state.currentItem.suffixes || [])]
      .map((m) => String(m.id || m.group || m.text || "").toLowerCase())
      .filter(Boolean)
      .sort()
      .join("|");

    const match = (state.aiHistory || []).find((entry) => {
      if ((entry.base_name || "").toLowerCase() !== curBase) return false;
      if ((entry.item_class || "").toLowerCase() !== curClass) return false;
      const eMods = (entry.target_mod_ids || [])
        .map((id) => String(id).toLowerCase())
        .sort()
        .join("|");
      return curMods && eMods === curMods;
    });

    state.matchedHistoryEntry = match || null;
    if (match && state.activeHistoryId !== match.id) {
      bannerText.textContent = `📜 Você já gerou um guia para "${match.item_title}" em ${formatHistoryDate(match.created_at)} (${match.model}).`;
      banner.classList.remove("hidden");
    } else {
      banner.classList.add("hidden");
    }
  }

  function applyHistoryEntry(entry) {
    if (!entry) return;
    state.activeHistoryId = entry.id;
    if (entry.item_state) {
      state.currentItem = entry.item_state;
      renderItemCard();
    }
    displayAiGuide(entry, true);
    $("ai-history-match-banner").classList.add("hidden");
    renderAiHistory();
  }

  async function deleteHistoryEntry(entryId) {
    try {
      const res = await apiPost("/api/history/delete", { id: entryId });
      state.aiHistory = res.entries || [];
      if (state.activeHistoryId === entryId) {
        state.activeHistoryId = null;
      }
      renderAiHistory();
      checkHistoryMatchForCurrentItem();
    } catch {
      // ignore transient delete errors
    }
  }

  async function clearAiHistory() {
    try {
      const res = await apiPost("/api/history/delete", { clear_all: true });
      state.aiHistory = res.entries || [];
      state.activeHistoryId = null;
      renderAiHistory();
      checkHistoryMatchForCurrentItem();
    } catch {
      // ignore
    }
  }

  function renderAiHistory() {
    const listEl = $("ai-history-list");
    const badge = $("history-count-badge");
    const clearBtn = $("btn-clear-history");
    if (!listEl) return;
    const entries = state.aiHistory || [];
    if (badge) badge.textContent = `${entries.length} ${entries.length === 1 ? "salvo" : "salvos"}`;
    if (clearBtn) clearBtn.classList.toggle("hidden", entries.length === 0);

    if (!entries.length) {
      listEl.innerHTML = `<div class="empty-state">Nenhum guia salvo ainda. Gere seu primeiro guia com IA acima!</div>`;
      return;
    }

    listEl.innerHTML = "";
    entries.forEach((entry) => {
      const row = document.createElement("div");
      row.className = `history-item${state.activeHistoryId === entry.id ? " active" : ""}`;
      const provLabel = entry.provider === "gemini" ? "Gemini" : "Ollama";
      const modsPreview = (entry.mod_summary || []).slice(0, 3).join(" · ");
      row.innerHTML = `
        <div class="history-item-main">
          <div class="history-item-title">${escapeHtml(entry.item_title || entry.base_name)}</div>
          <div class="history-item-meta">${escapeHtml(entry.item_class)} · ilvl ${escapeHtml(entry.item_level ?? "?")} · ${provLabel} (${escapeHtml(entry.model)}) · ${escapeHtml(formatHistoryDate(entry.created_at))}</div>
          ${modsPreview ? `<div class="history-item-mods">${escapeHtml(modsPreview)}</div>` : ""}
        </div>
        <button class="history-item-del" title="Remover do histórico">✕</button>
      `;
      row.addEventListener("click", () => applyHistoryEntry(entry));
      row.querySelector(".history-item-del").addEventListener("click", (ev) => {
        ev.stopPropagation();
        deleteHistoryEntry(entry.id);
      });
      listEl.appendChild(row);
    });
  }

  async function loadAiHistory() {
    try {
      const data = await apiGet("/api/history");
      state.aiHistory = data.entries || [];
    } catch {
      state.aiHistory = [];
    }
    renderAiHistory();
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

    await loadAiHistory();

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
      state.maxReqLevel = null;
      $("builder-req-lvl").value = "";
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
      checkHistoryMatchForCurrentItem();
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

    $("builder-req-lvl").addEventListener("input", async (e) => {
      const raw = e.target.value.trim();
      state.maxReqLevel = raw ? Math.max(1, Math.min(100, Number(raw))) : null;
      if (state.selectedClass) {
        populateBaseSelectForClass(state.selectedClass);
      }
      await syncBuilderItem();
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

    document.querySelectorAll("#source-chips .chip-src").forEach((chip) => {
      chip.addEventListener("click", () => {
        document.querySelectorAll("#source-chips .chip-src").forEach((c) => c.classList.remove("active"));
        chip.classList.add("active");
        state.activeSourceChip = chip.dataset.src || "";
        renderPoolSidebar();
      });
    });

    $("btn-run-mc").addEventListener("click", handleRunMonteCarlo);
    $("btn-toggle-alts").addEventListener("click", () => {
      $("alternatives-box").classList.toggle("hidden");
    });

    // Clear Export Modal & Quick AI Guide Export Buttons
    $("btn-export-json").addEventListener("click", openExportModal);
    $("btn-top-export").addEventListener("click", openExportModal);
    $("btn-close-export-modal").addEventListener("click", closeExportModal);
    $("export-modal").addEventListener("click", (e) => {
      if (e.target === $("export-modal")) closeExportModal();
    });
    $("btn-modal-export-md").addEventListener("click", handleExportMarkdown);
    $("btn-modal-copy-md").addEventListener("click", handleCopyMarkdown);
    $("btn-modal-export-json").addEventListener("click", handleExportJson);
    $("btn-copy-ai-guide").addEventListener("click", handleCopyMarkdown);
    $("btn-download-ai-md").addEventListener("click", handleExportMarkdown);

    // History controls
    $("btn-load-matched-history").addEventListener("click", () => {
      if (state.matchedHistoryEntry) applyHistoryEntry(state.matchedHistoryEntry);
    });
    $("btn-clear-history").addEventListener("click", clearAiHistory);

    // Center view switcher: AI Guide (default) + Deterministic Engine in Standby via checkbox
    const setCenterView = (view) => {
      document.querySelectorAll(".center-view-tab").forEach((t) => {
        const active = t.dataset.centerView === view;
        t.classList.toggle("active", active);
        t.setAttribute("aria-selected", String(active));
      });
      $("center-view-deterministic").classList.toggle("hidden", view !== "deterministic");
      $("center-view-ai").classList.toggle("hidden", view !== "ai");
    };

    document.querySelectorAll(".center-view-tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        setCenterView(tab.dataset.centerView);
      });
    });

    const LS_DET_KEY = "poecraft_deterministic_standby";
    const detToggle = $("toggle-deterministic-mode");
    const tabsWrap = $("center-view-tabs");

    const applyDeterministicStandby = (switchToDetOnEnable = false) => {
      const enabled = Boolean(detToggle.checked);
      tabsWrap.classList.toggle("hidden", !enabled);
      if (!enabled) {
        setCenterView("ai");
      } else if (switchToDetOnEnable) {
        setCenterView("deterministic");
      }
    };

    detToggle.checked = window.localStorage.getItem(LS_DET_KEY) === "1";
    applyDeterministicStandby(false);

    detToggle.addEventListener("change", () => {
      if (detToggle.checked) {
        window.localStorage.setItem(LS_DET_KEY, "1");
      } else {
        window.localStorage.removeItem(LS_DET_KEY);
      }
      applyDeterministicStandby(true);
    });

    // AI Provider config
    const LS_KEY = "poecraft_gemini_api_key";
    const savedKey = window.localStorage.getItem(LS_KEY);
    if (savedKey) {
      $("ai-api-key").value = savedKey;
      $("ai-remember-key").checked = true;
    }

    const syncAiProviderFields = () => {
      const prov = $("ai-provider").value;
      const isGemini = prov === "gemini";
      $("ai-apikey-field").classList.toggle("hidden", !isGemini);
      $("ai-remember-wrap").classList.toggle("hidden", !isGemini);
      $("ai-ollama-url-field").classList.toggle("hidden", isGemini);
      const modelInput = $("ai-model");
      if (isGemini && (!modelInput.value.trim() || modelInput.value.trim() === "qwen3.5:4b")) {
        modelInput.value = "gemini-2.5-flash";
      } else if (!isGemini && (!modelInput.value.trim() || modelInput.value.trim().startsWith("gemini-"))) {
        modelInput.value = "qwen3.5:4b";
      }
    };

    $("ai-provider").addEventListener("change", syncAiProviderFields);
    $("ai-remember-key").addEventListener("change", () => {
      if ($("ai-remember-key").checked && $("ai-api-key").value.trim()) {
        window.localStorage.setItem(LS_KEY, $("ai-api-key").value.trim());
      } else {
        window.localStorage.removeItem(LS_KEY);
      }
    });
    $("ai-api-key").addEventListener("input", () => {
      if ($("ai-remember-key").checked) {
        const val = $("ai-api-key").value.trim();
        if (val) window.localStorage.setItem(LS_KEY, val);
        else window.localStorage.removeItem(LS_KEY);
      }
    });

    $("btn-generate-ai").addEventListener("click", async () => {
      const errBox = $("ai-error");
      const loading = $("ai-loading");
      const outCard = $("ai-output-card");
      const emptyHint = $("ai-empty-hint");
      errBox.classList.add("hidden");
      outCard.classList.add("hidden");

      if (!state.currentItem) {
        errBox.textContent = "Selecione uma base/afixos ou cole um item antes de gerar o guia com IA.";
        errBox.classList.remove("hidden");
        return;
      }

      const provider = $("ai-provider").value;
      const model = $("ai-model").value.trim();
      const apiKey = $("ai-api-key").value.trim();
      const ollamaUrl = $("ai-ollama-url").value.trim();

      $("ai-loading-text").textContent =
        provider === "gemini"
          ? `Consultando Google AI Studio (${model || "gemini-2.5-flash"}) com retry automático em 429/503...`
          : `Consultando Ollama local (${model || "qwen3.5:4b"})...`;
      loading.classList.remove("hidden");
      if (emptyHint) emptyHint.classList.add("hidden");
      $("btn-generate-ai").disabled = true;

      try {
        const targetIds = [
          ...(state.currentItem.prefixes || []),
          ...(state.currentItem.suffixes || []),
        ]
          .map((m) => m.id || m.group)
          .filter(Boolean);

        const res = await apiPost("/api/ai-guide", {
          provider,
          model,
          api_key: provider === "gemini" ? apiKey : undefined,
          ollama_url: provider === "ollama" ? ollamaUrl : undefined,
          item_state: {
            ...state.currentItem,
            max_req_level: state.maxReqLevel,
          },
          target_mod_ids: targetIds,
        });

        if (res.history_entry) {
          state.activeHistoryId = res.history_entry.id;
          state.aiHistory = [
            res.history_entry,
            ...(state.aiHistory || []).filter((e) => e.id !== res.history_entry.id),
          ];
          renderAiHistory();
        }
        $("ai-history-match-banner").classList.add("hidden");
        displayAiGuide(res, false);
      } catch (err) {
        errBox.textContent = err.message;
        errBox.classList.remove("hidden");
      } finally {
        loading.classList.add("hidden");
        $("btn-generate-ai").disabled = false;
      }
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    bindEvents();
    initApp();
  });
})();
