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
    iconsMap: {},
    baseIconsMap: { bases: {}, class_fallback: {} },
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

  function getItemClassSvg(itemClass) {
    const cls = (itemClass || "").toLowerCase();
    if (cls.includes("glove")) {
      return `<svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
        <path d="M18 32V16C18 13.8 19.8 12 22 12C24.2 12 26 13.8 26 16V26M26 26V12C26 9.8 27.8 8 30 8C32.2 8 34 9.8 34 12V26M34 26V14C34 11.8 35.8 10 38 10C40.2 10 42 11.8 42 14V28M42 28V20C42 17.8 43.8 16 46 16C48.2 16 50 17.8 50 20V38C50 47.5 43.5 54 34 54H26C19.5 54 14 48.5 14 42V30C14 27.8 15.8 26 18 26" stroke="#c8a25a" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" fill="#2c2418"/>
        <path d="M18 44H46M21 36H43" stroke="#88aaff" stroke-width="2" stroke-linecap="round" opacity="0.8"/>
        <circle cx="34" cy="48" r="3" fill="#7aa2f7"/>
      </svg>`;
    }
    if (cls.includes("helmet")) {
      return `<svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
        <path d="M14 34C14 20 22 12 32 12C42 12 50 20 50 34V48L38 54H26L14 48V34Z" fill="#2c2418" stroke="#c8a25a" stroke-width="3"/>
        <path d="M22 34H42M32 24V46" stroke="#c8a25a" stroke-width="2.5"/>
      </svg>`;
    }
    if (cls.includes("body")) {
      return `<svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
        <path d="M16 14L24 10H40L48 14L54 26L46 30L44 54H20L18 30L10 26L16 14Z" fill="#2c2418" stroke="#c8a25a" stroke-width="3" stroke-linejoin="round"/>
        <path d="M26 22L32 28L38 22" stroke="#88aaff" stroke-width="2.5"/>
      </svg>`;
    }
    if (cls.includes("boot")) {
      return `<svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
        <path d="M20 12H36V36L50 42V52H16V40L20 36V12Z" fill="#2c2418" stroke="#c8a25a" stroke-width="3" stroke-linejoin="round"/>
      </svg>`;
    }
    if (cls.includes("jewel")) {
      return `<svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
        <polygon points="32,8 52,24 44,54 20,54 12,24" fill="#1e2a3a" stroke="#7aa2f7" stroke-width="3"/>
        <polygon points="32,16 44,26 39,46 25,46 20,26" fill="#3a5ba0" opacity="0.55"/>
      </svg>`;
    }
    if (cls.includes("flask") || cls.includes("tincture")) {
      return `<svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
        <path d="M26 10H38V20L48 38C50 44 46 54 38 54H26C18 54 14 44 16 38L26 20V10Z" fill="#1e2d24" stroke="#9ece6a" stroke-width="3"/>
        <path d="M20 40H44" stroke="#9ece6a" stroke-width="2" opacity="0.7"/>
      </svg>`;
    }
    if (cls.includes("ring")) {
      return `<svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
        <circle cx="32" cy="36" r="16" stroke="#c8a25a" stroke-width="5"/>
        <polygon points="32,12 40,20 32,26 24,20" fill="#7aa2f7" stroke="#c8a25a" stroke-width="2"/>
      </svg>`;
    }
    if (cls.includes("amulet") || cls.includes("belt")) {
      return `<svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
        <rect x="12" y="24" width="40" height="16" rx="4" fill="#2c2418" stroke="#c8a25a" stroke-width="3"/>
        <circle cx="32" cy="32" r="5" fill="#7aa2f7"/>
      </svg>`;
    }
    // Default weapon / sword icon
    return `<svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
      <path d="M48 10L54 16L26 44L18 46L20 38L48 10Z" fill="#2c2418" stroke="#c8a25a" stroke-width="3" stroke-linejoin="round"/>
      <path d="M16 36L28 48M12 52L20 44" stroke="#c8a25a" stroke-width="3" stroke-linecap="round"/>
    </svg>`;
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
      ["primitive chaotic resonator", "Primitive Chaotic Resonator"],
      ["resonator", "Primitive Chaotic Resonator"],
      ["eldritch chaos", "Eldritch Chaos Orb"],
      ["eldritch exalted", "Eldritch Exalted Orb"],
      ["eldritch annul", "Eldritch Orb of Annulment"],
      ["awakener's orb", "Awakener's Orb"],
      ["orb of alteration", "Orb of Alteration"],
      ["alteration", "Orb of Alteration"],
      ["orb of augmentation", "Orb of Augmentation"],
      ["augmentation", "Orb of Augmentation"],
      ["regal orb", "Regal Orb"],
      ["exalted orb", "Exalted Orb"],
      ["orb of annulment", "Orb of Annulment"],
      ["divine", "Divine Orb"],
      ["instilling orb", "Instilling Orb"],
      ["enkindling orb", "Enkindling Orb"],
      ["essence of desolation", "Essence of Desolation"],
      ["essence of insanity", "Essence of Insanity"],
      ["essence", "Essence of Desolation"],
    ];

    const seen = new Set();
    lookupOrder.forEach(([needle, iconKey]) => {
      if (text.includes(needle) && state.iconsMap[iconKey] && !seen.has(iconKey) && matched.length < 2) {
        seen.add(iconKey);
        matched.push(`<img class="currency-icon" src="${state.iconsMap[iconKey]}" alt="${iconKey}" title="${iconKey}" />`);
      }
    });

    if (matched.length) return matched.join("");

    // Custom SVG badge for Harvest / Crafting Bench / Recombinator / Base
    if (text.includes("harvest")) {
      return `<svg class="method-svg-icon" viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="10" fill="#172b24" stroke="#58d68d" stroke-width="1.8"/><path d="M12 6C9 9 9 14 12 18C15 14 15 9 12 6Z" fill="#58d68d"/></svg>`;
    }
    if (text.includes("bench") || text.includes("metacraft")) {
      return `<svg class="method-svg-icon" viewBox="0 0 24 24" fill="none"><rect x="3" y="5" width="18" height="14" rx="3" fill="#1d2230" stroke="#c8a25a" stroke-width="1.8"/><path d="M7 10H17M7 14H13" stroke="#c8a25a" stroke-width="1.8" stroke-linecap="round"/></svg>`;
    }
    return `<svg class="method-svg-icon" viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="9" fill="#202632" stroke="#c8a25a" stroke-width="1.8"/><circle cx="12" cy="12" r="3.5" fill="#c8a25a"/></svg>`;
  }

  function renderItemTooltip(container, item) {
    if (!container || !item) return;
    const isMagic = (item.rarity || "").toLowerCase() === "magic";
    const enchants = item.enchants || [];
    const implicits = item.implicits || [];
    const allMods = [...(item.prefixes || []), ...(item.suffixes || [])];

    const badges = [];
    (item.eldritch_influences || []).forEach((e) => {
      if (e === "searing_exarch") badges.push(`<span class="poe-tag-badge exarch">Searing Exarch</span>`);
      if (e === "eater_of_worlds") badges.push(`<span class="poe-tag-badge eater">Eater of Worlds</span>`);
    });
    (item.influences || []).forEach((inf) => {
      badges.push(`<span class="poe-tag-badge">${inf}</span>`);
    });
    if (item.is_fractured) {
      badges.push(`<span class="poe-tag-badge fractured">Fractured</span>`);
    }

    const metaParts = [`Classe: ${item.item_class}`, `ilvl ${item.item_level}`];
    if (item.quality) metaParts.push(`Quality +${item.quality}%`);
    if (item.sockets) metaParts.push(`Sockets: ${item.sockets}`);

    const enchantsHtml = enchants.length
      ? `${enchants.map((l) => `<div class="poe-enchant-line">${l}</div>`).join("")}<hr class="poe-divider" />`
      : "";
    const implicitsHtml = implicits.length
      ? `${implicits.map((l) => `<div class="poe-implicit-line">${l}</div>`).join("")}<hr class="poe-divider" />`
      : "";

    const modsHtml = allMods.length
      ? allMods
          .map((m) => {
            const cls = m.fractured ? "fractured" : m.crafted ? "crafted" : "";
            const txt = m.text || m.text_template || m.group;
            const tierBadge = m.tier ? `<span class="poe-mod-tier-tag">T${m.tier}</span>` : "";
            return `<div class="poe-mod-line ${cls}">${tierBadge}${txt}</div>`;
          })
          .join("")
      : `<div class="poe-meta-line">Nenhum afixo explícito selecionado</div>`;

    container.innerHTML = `
      <div class="poe-tooltip-header ${isMagic ? "magic" : ""}">
        <div class="poe-item-art" title="${item.base_name || item.item_class}">${getItemArtHtml(item)}</div>
        <div class="poe-tooltip-titles">
          <div class="poe-item-name">${item.name || item.base_name}</div>
          <div class="poe-item-base">${item.base_name}</div>
        </div>
      </div>
      <div class="poe-tooltip-body">
        <div class="poe-meta-line">${metaParts.join(" · ")}</div>
        <hr class="poe-divider" />
        ${enchantsHtml}
        ${implicitsHtml}
        ${modsHtml}
        ${badges.length ? `<div class="poe-badges-row">${badges.join("")}</div>` : ""}
      </div>
    `;
  }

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
      const iconsHtml = getMethodIconsHtml(`${s.method} ${s.title}`);
      head.innerHTML = `<span class="plan-step-title">Passo ${s.step}: ${s.title}</span><span class="method-badge-wrap">${iconsHtml}<span class="method-pill">${s.method}</span></span>`;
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

      renderItemTooltip($("paste-item-tooltip"), item);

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

    renderItemTooltip($("builder-item-tooltip"), {
      name: state.selectedBase || state.selectedClass || "Item",
      base_name: state.selectedBase || "",
      item_class: state.selectedClass || "",
      rarity: maxP === 1 ? "Magic" : "Rare",
      item_level: state.ilvl,
      influences: state.influences,
      prefixes: state.selectedPrefixes,
      suffixes: state.selectedSuffixes,
    });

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
      renderSelectedMods();
      await refreshBuilderPool();
    });

    $("builder-ilvl").addEventListener("input", async (e) => {
      state.ilvl = Math.max(1, Math.min(100, Number(e.target.value) || 1));
      renderSelectedMods();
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
