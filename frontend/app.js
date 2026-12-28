(() => {
  const DEFAULT_STAGES = window.ICM_CONFIG?.stages || [
    "01_generate_labs",
    "02_crawl_blogs",
    "03_filter_articles",
    "04_generate_digest",
  ];

  const state = {
    r2BaseUrl: "",
    runIdOverride: "",
    runInfo: null,
    stages: {},
    digestMd: "",
    selectedPromptStage: null,
    rawPrompt: false,
  };

  const els = {
    r2Input: document.getElementById("r2-url-input"),
    runSelect: document.getElementById("run-select"),
    loadBtn: document.getElementById("load-btn"),
    runSubtitle: document.getElementById("run-subtitle"),
    banner: document.getElementById("status-banner"),
    tabs: Array.from(document.querySelectorAll(".tab")),
    views: Array.from(document.querySelectorAll(".view")),
    digestContent: document.getElementById("digest-content"),
    digestMetaPills: document.getElementById("digest-meta-pills"),
    promptStagePills: document.getElementById("prompt-stage-pills"),
    promptStageInfo: document.getElementById("prompt-stage-info"),
    promptRawToggle: document.getElementById("prompt-raw-toggle"),
    systemPromptBody: document.getElementById("system-prompt-body"),
    userPromptBody: document.getElementById("user-prompt-body"),
    copySystemBtn: document.getElementById("copy-system-btn"),
    copyUserBtn: document.getElementById("copy-user-btn"),
    telemetryKpis: document.getElementById("telemetry-kpis"),
    cacheBars: document.getElementById("cache-bars"),
    telemetryTbody: document.getElementById("telemetry-tbody"),
  };

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatNumber(n) {
    if (n === null || n === undefined || Number.isNaN(n)) return "—";
    return Number(n).toLocaleString();
  }

  function formatMs(ms) {
    if (ms === null || ms === undefined) return "—";
    return ms >= 1000 ? `${(ms / 1000).toFixed(2)}s` : `${Math.round(ms)}ms`;
  }

  function formatBytes(bytes) {
    if (bytes === null || bytes === undefined) return "—";
    if (bytes < 1024) return `${bytes} B`;
    return `${(bytes / 1024).toFixed(1)} KB`;
  }

  function showBanner(msg, isError = false) {
    if (!msg) {
      els.banner.classList.add("hidden");
      els.banner.textContent = "";
      return;
    }
    els.banner.textContent = msg;
    els.banner.classList.toggle("error", isError);
    els.banner.classList.remove("hidden");
  }

  function renderInlineMarkdown(text) {
    let html = escapeHtml(text);
    html = html.replace(/`([^`]+)`/g, "<code>$1</code>");
    html = html.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    html = html.replace(/\*([^*]+)\*/g, "<em>$1</em>");
    html = html.replace(
      /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
      '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>'
    );
    return html;
  }

  function renderMarkdown(md) {
    const lines = String(md || "").replace(/\r\n/g, "\n").split("\n");
    const out = [];
    let i = 0;

    while (i < lines.length) {
      const line = lines[i];

      if (line.startsWith("```")) {
        const lang = line.slice(3).trim();
        const codeLines = [];
        i++;
        while (i < lines.length && !lines[i].startsWith("```")) {
          codeLines.push(lines[i]);
          i++;
        }
        out.push(
          `<pre><code class="lang-${escapeHtml(lang)}">${escapeHtml(
            codeLines.join("\n")
          )}</code></pre>`
        );
        i++;
        continue;
      }

      if (line.trim().startsWith("|") && i + 1 < lines.length && /^\s*\|[\s:-]+\|/.test(lines[i + 1])) {
        const headers = line
          .trim()
          .slice(1, -1)
          .split("|")
          .map((c) => `<th>${renderInlineMarkdown(c.trim())}</th>`)
          .join("");
        i += 2;
        const rows = [];
        while (i < lines.length && lines[i].trim().startsWith("|")) {
          const cells = lines[i]
            .trim()
            .slice(1, -1)
            .split("|")
            .map((c) => `<td>${renderInlineMarkdown(c.trim())}</td>`)
            .join("");
          rows.push(`<tr>${cells}</tr>`);
          i++;
        }
        out.push(`<table><thead><tr>${headers}</tr></thead><tbody>${rows.join("")}</tbody></table>`);
        continue;
      }

      const heading = line.match(/^(#{1,4})\s+(.*)$/);
      if (heading) {
        const level = heading[1].length;
        out.push(`<h${level}>${renderInlineMarkdown(heading[2])}</h${level}>`);
        i++;
        continue;
      }

      if (line.startsWith("> ")) {
        const quoteLines = [];
        while (i < lines.length && lines[i].startsWith("> ")) {
          quoteLines.push(renderInlineMarkdown(lines[i].slice(2)));
          i++;
        }
        out.push(`<blockquote>${quoteLines.join("<br />")}</blockquote>`);
        continue;
      }

      if (/^[-*]\s+/.test(line)) {
        const items = [];
        while (i < lines.length && /^[-*]\s+/.test(lines[i])) {
          items.push(`<li>${renderInlineMarkdown(lines[i].replace(/^[-*]\s+/, ""))}</li>`);
          i++;
        }
        out.push(`<ul>${items.join("")}</ul>`);
        continue;
      }

      if (/^\d+\.\s+/.test(line)) {
        const items = [];
        while (i < lines.length && /^\d+\.\s+/.test(lines[i])) {
          items.push(`<li>${renderInlineMarkdown(lines[i].replace(/^\d+\.\s+/, ""))}</li>`);
          i++;
        }
        out.push(`<ol>${items.join("")}</ol>`);
        continue;
      }

      if (line.trim() === "---") {
        out.push("<hr />");
        i++;
        continue;
      }

      if (line.trim() === "") {
        i++;
        continue;
      }

      const para = [];
      while (
        i < lines.length &&
        lines[i].trim() !== "" &&
        !lines[i].startsWith("#") &&
        !lines[i].startsWith("> ") &&
        !lines[i].startsWith("```") &&
        !/^[-*]\s+/.test(lines[i]) &&
        !/^\d+\.\s+/.test(lines[i])
      ) {
        para.push(renderInlineMarkdown(lines[i]));
        i++;
      }
      out.push(`<p>${para.join(" ")}</p>`);
    }

    return out.join("\n");
  }

  async function fetchText(url) {
    const res = await fetch(url, { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status} for ${url}`);
    return res.text();
  }

  async function fetchJson(url) {
    const res = await fetch(url, { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status} for ${url}`);
    return res.json();
  }

  function normalizeRunId(val) {
    return String(val || "")
      .trim()
      .replace(/^\/+|\/+$/g, "")
      .replace(/^icm-digest-/, "");
  }

  function renderRunOptions(remoteRuns = []) {
    const seen = new Set();
    const allRuns = [];
    for (const r of [...remoteRuns, ...(window.ICM_CONFIG?.knownRuns || []), state.runIdOverride]) {
      const id = normalizeRunId(r);
      if (id && !seen.has(id)) {
        seen.add(id);
        allRuns.push(id);
      }
    }

    const current = normalizeRunId(state.runIdOverride);
    const options = ['<option value="">Latest (latest.json)</option>'];
    for (const id of allRuns) {
      const selected = id === current ? " selected" : "";
      options.push(`<option value="${escapeHtml(id)}"${selected}>icm-digest-${escapeHtml(id)}</option>`);
    }
    els.runSelect.innerHTML = options.join("");
  }

  async function refreshRunList() {
    const cleanBase = state.r2BaseUrl.replace(/\/+$/, "");
    if (!cleanBase || /\/(icm-digest-[^/]+)$/.test(cleanBase)) {
      renderRunOptions([]);
      return;
    }

    try {
      const runsData = await fetchJson(`${cleanBase}/runs.json`);
      const list = Array.isArray(runsData) ? runsData : runsData.runs || [];
      renderRunOptions(list.map((r) => (typeof r === "string" ? r : r.run_id || r.prefix)));
    } catch (_) {
      renderRunOptions([]);
    }
  }

  async function resolveRunBase() {
    const cleanBase = state.r2BaseUrl.replace(/\/+$/, "");
    if (!cleanBase) {
      return {
        mode: "local",
        stageRoot: "../stages",
        runId: "local",
        updatedAt: null,
        stageIds: DEFAULT_STAGES,
      };
    }

    // If user pasted a direct run folder URL like https://pub-....r2.dev/icm-digest-52320244315
    const directFolderMatch = cleanBase.match(/\/(icm-digest-[^/]+)$/);
    if (directFolderMatch) {
      return {
        mode: "r2",
        stageRoot: cleanBase,
        runId: directFolderMatch[1].replace(/^icm-digest-/, ""),
        updatedAt: null,
        stageIds: DEFAULT_STAGES,
      };
    }

    // If user selected a Run ID from the dropdown
    const override = normalizeRunId(state.runIdOverride);
    if (override) {
      const prefix = `icm-digest-${override}`;
      return {
        mode: "r2",
        stageRoot: `${cleanBase}/${prefix}`,
        runId: override,
        updatedAt: null,
        stageIds: DEFAULT_STAGES,
      };
    }

    let latest;
    try {
      latest = await fetchJson(`${cleanBase}/latest.json`);
    } catch (err) {
      throw new Error(`Could not fetch ${cleanBase}/latest.json (${err.message}). `);
    }

    const prefix = (latest.prefix || `icm-digest-${latest.run_id}`).replace(/^\/+|\/+$/g, "");
    return {
      mode: "r2",
      stageRoot: `${cleanBase}/${prefix}`,
      runId: latest.run_id || prefix,
      updatedAt: latest.updated_at || null,
      stageIds: Array.isArray(latest.stages) && latest.stages.length ? latest.stages : DEFAULT_STAGES,
    };
  }

  function parsePromptFile(raw) {
    const sysMarker = "<!-- SYSTEM PROMPT -->";
    const userMarker = "<!-- USER PROMPT -->";
    const sysIdx = raw.indexOf(sysMarker);
    const userIdx = raw.indexOf(userMarker);

    let systemText = "";
    let userText = "";

    if (sysIdx !== -1 && userIdx !== -1) {
      systemText = raw.slice(sysIdx + sysMarker.length, userIdx).trim();
      userText = raw.slice(userIdx + userMarker.length).trim();
    } else if (sysIdx !== -1) {
      systemText = raw.slice(sysIdx + sysMarker.length).trim();
    } else {
      userText = raw.trim();
    }

    const files = [];
    const fileRegex = /<file\s+([^>]*)>([\s\S]*?)<\/file>/g;
    let remaining = userText;
    let match;

    while ((match = fileRegex.exec(userText)) !== null) {
      const attrs = match[1];
      const layerMatch = attrs.match(/layer="([^"]+)"/);
      const pathMatch = attrs.match(/path="([^"]+)"/);
      files.push({
        layer: layerMatch ? layerMatch[1] : "L?",
        path: pathMatch ? pathMatch[1] : "unknown",
        content: match[2].trim(),
      });
    }

    if (files.length > 0) {
      remaining = userText.replace(fileRegex, "").trim();
    }

    return { systemText, userText, files, remainingUserText: remaining };
  }

  async function loadAllData() {
    showBanner("");
    els.runSubtitle.textContent = "Fetching latest run…";

    try {
      const runInfo = await resolveRunBase();
      state.runInfo = runInfo;
      state.stages = {};
      state.digestMd = "";

      const stageResults = await Promise.all(
        runInfo.stageIds.map(async (id) => {
          const base = `${runInfo.stageRoot}/${id}/output`;
          let meta = null;
          let promptRaw = null;

          try {
            meta = await fetchJson(`${base}/_run_meta.json`);
          } catch (_) {
            meta = null;
          }

          try {
            promptRaw = await fetchText(`${base}/_prompt.md`);
          } catch (_) {
            promptRaw = null;
          }

          return { id, meta, promptRaw };
        })
      );

      for (const item of stageResults) {
        if (item.meta || item.promptRaw) {
          state.stages[item.id] = {
            id: item.id,
            meta: item.meta,
            promptRaw: item.promptRaw,
            promptParsed: item.promptRaw ? parsePromptFile(item.promptRaw) : null,
          };
        }
      }

      try {
        state.digestMd = await fetchText(
          `${runInfo.stageRoot}/04_generate_digest/output/digest.md`
        );
      } catch (_) {
        state.digestMd = "";
      }

      if (Object.keys(state.stages).length === 0 && !state.digestMd) {
        throw new Error(
          runInfo.mode === "local"
            ? "Could not load ../stages/*/output/. Serve from the repo root (e.g. `python3 -m http.server`) or enter your R2 Public URL."
            : "No stage outputs found at the specified R2 URL."
        );
      }

      renderHeader();
      renderDigest();
      renderPromptViewer();
      renderTelemetry();
    } catch (err) {
      els.runSubtitle.textContent = "Failed to load run";
      showBanner(err.message || String(err), true);
    }
  }

  function renderHeader() {
    const info = state.runInfo;
    const latestMeta = Object.values(state.stages)
      .map((s) => s.meta?.ran_at)
      .filter(Boolean)
      .sort()
      .pop();

    const dateLabel = latestMeta
      ? new Date(latestMeta).toLocaleString()
      : info.updatedAt
        ? new Date(info.updatedAt).toLocaleString()
        : "Unknown time";

    const sourceLabel = info.mode === "r2" ? `R2 Run #${info.runId}` : "Local Workspace (../stages)";
    els.runSubtitle.textContent = `${sourceLabel} • ${dateLabel}`;
  }

  function renderDigest() {
    const meta04 = state.stages["04_generate_digest"]?.meta;
    const pills = [];
    if (meta04?.params?.today) pills.push(`<span class="pill accent">Date: ${escapeHtml(meta04.params.today)}</span>`);
    if (meta04?.model) pills.push(`<span class="pill">Model: ${escapeHtml(meta04.model)}</span>`);
    if (meta04?.stage_metrics?.line_count) {
      pills.push(`<span class="pill">${formatNumber(meta04.stage_metrics.line_count)} lines</span>`);
    }
    els.digestMetaPills.innerHTML = pills.join("");

    if (!state.digestMd) {
      els.digestContent.innerHTML = `<p class="muted">No digest.md found for this run.</p>`;
      return;
    }
    els.digestContent.innerHTML = renderMarkdown(state.digestMd);
  }

  function renderPromptViewer() {
    const stageIds = Object.keys(state.stages);
    if (!state.selectedPromptStage || !state.stages[state.selectedPromptStage]) {
      state.selectedPromptStage =
        stageIds.find((id) => state.stages[id].promptParsed) || stageIds[0] || null;
    }

    els.promptStagePills.innerHTML = stageIds
      .map((id) => {
        const s = state.stages[id];
        const active = id === state.selectedPromptStage ? "active" : "";
        const hasPrompt = Boolean(s.promptParsed);
        const label = hasPrompt ? id : `${id} (script)`;
        return `<button class="stage-pill ${active}" data-stage="${escapeHtml(id)}" type="button">${escapeHtml(label)}</button>`;
      })
      .join("");

    els.promptStagePills.querySelectorAll(".stage-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.selectedPromptStage = btn.dataset.stage;
        renderPromptViewer();
      });
    });

    const stage = state.stages[state.selectedPromptStage];
    if (!stage) {
      els.systemPromptBody.innerHTML = `<p class="muted">No stages loaded.</p>`;
      els.userPromptBody.innerHTML = "";
      return;
    }

    if (stage.meta) {
      const m = stage.meta;
      const filesCount = m.loaded_context_files?.length ?? 0;
      els.promptStageInfo.classList.remove("hidden");
      els.promptStageInfo.innerHTML = `
        <strong>${escapeHtml(m.title || stage.id)}</strong>
        <span class="muted"> • Executor: ${escapeHtml(m.executor || "—")}</span>
        ${m.model ? `<span class="muted"> • Model: ${escapeHtml(m.model)}</span>` : ""}
        <span class="muted"> • Context files: ${filesCount}</span>
      `;
    } else {
      els.promptStageInfo.classList.add("hidden");
    }

    if (!stage.promptParsed) {
      els.systemPromptBody.innerHTML = `<p class="muted">Stage <code>${escapeHtml(stage.id)}</code> is a script stage and has no <code>_prompt.md</code>.</p>`;
      els.userPromptBody.innerHTML = `<p class="muted">No user prompt recorded.</p>`;
      return;
    }

    const { systemText, userText, files, remainingUserText } = stage.promptParsed;

    if (state.rawPrompt) {
      els.systemPromptBody.innerHTML = `<pre class="prompt-raw">${escapeHtml(systemText)}</pre>`;
      els.userPromptBody.innerHTML = `<pre class="prompt-raw">${escapeHtml(userText)}</pre>`;
      return;
    }

    els.systemPromptBody.innerHTML = `<div class="markdown-body">${renderMarkdown(systemText)}</div>`;

    const parts = [];
    if (remainingUserText) {
      parts.push(`<div class="markdown-body">${renderMarkdown(remainingUserText)}</div>`);
    }
    for (const f of files) {
      const approxTokens = Math.round(f.content.length / 4);
      parts.push(`
        <details class="context-file">
          <summary>
            <span><span class="layer-badge">${escapeHtml(f.layer)}</span>${escapeHtml(f.path)}</span>
            <span class="muted">~${formatNumber(approxTokens)} tok</span>
          </summary>
          <div class="context-file-content">
            <pre class="prompt-raw">${escapeHtml(f.content)}</pre>
          </div>
        </details>
      `);
    }
    els.userPromptBody.innerHTML = parts.length
      ? parts.join("")
      : `<p class="muted">Empty user prompt.</p>`;
  }

  function renderTelemetry() {
    const stages = Object.values(state.stages).filter((s) => s.meta);
    if (!stages.length) {
      els.telemetryKpis.innerHTML = "";
      els.cacheBars.innerHTML = `<p class="muted">No telemetry metadata found.</p>`;
      els.telemetryTbody.innerHTML = "";
      return;
    }

    let promptTokens = 0;
    let completionTokens = 0;
    let totalTokens = 0;
    let cacheHit = 0;
    let cacheMiss = 0;
    let totalLatency = 0;
    let totalCalls = 0;
    let totalAttempts = 0;

    for (const s of stages) {
      const u = s.meta.usage || {};
      const t = s.meta.telemetry || {};
      promptTokens += u.prompt_tokens || 0;
      completionTokens += u.completion_tokens || 0;
      totalTokens += u.total_tokens || 0;
      cacheHit += u.cache_hit_tokens || 0;
      cacheMiss += u.cache_miss_tokens || 0;
      totalLatency += t.latency_ms || 0;
      totalCalls += t.api_calls || 0;
      totalAttempts += t.attempts || 0;
    }

    const overallHitRate = promptTokens > 0 ? ((cacheHit / promptTokens) * 100).toFixed(1) : "0.0";

    els.telemetryKpis.innerHTML = `
      <div class="kpi-card">
        <div class="kpi-label">Total Tokens</div>
        <div class="kpi-value">${formatNumber(totalTokens)}</div>
        <div class="kpi-sub">${formatNumber(promptTokens)} prompt • ${formatNumber(completionTokens)} completion</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Prompt Cache Hit Rate</div>
        <div class="kpi-value">${overallHitRate}%</div>
        <div class="kpi-sub">${formatNumber(cacheHit)} hit • ${formatNumber(cacheMiss)} miss</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Pipeline Latency</div>
        <div class="kpi-value">${formatMs(totalLatency)}</div>
        <div class="kpi-sub">Across ${stages.length} stages</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">LLM API Calls</div>
        <div class="kpi-value">${formatNumber(totalCalls)}</div>
        <div class="kpi-sub">${formatNumber(totalAttempts)} total stage attempts</div>
      </div>
    `;

    const llmStages = stages.filter((s) => s.meta.usage);
    els.cacheBars.innerHTML = llmStages.length
      ? llmStages
          .map((s) => {
            const u = s.meta.usage;
            const p = u.prompt_tokens || 1;
            const hitPct = ((u.cache_hit_tokens || 0) / p) * 100;
            const missPct = Math.max(0, 100 - hitPct);
            return `
              <div class="bar-row">
                <div class="bar-row-head">
                  <span><strong>${escapeHtml(s.id)}</strong> (${escapeHtml(s.meta.model || "llm")})</span>
                  <span class="muted">${hitPct.toFixed(1)}% hit (${formatNumber(u.cache_hit_tokens)} / ${formatNumber(u.prompt_tokens)} prompt tokens)</span>
                </div>
                <div class="bar-track">
                  <div class="bar-hit" style="width:${hitPct.toFixed(2)}%"></div>
                  <div class="bar-miss" style="width:${missPct.toFixed(2)}%"></div>
                </div>
              </div>
            `;
          })
          .join("")
      : `<p class="muted">No LLM usage data available.</p>`;

    els.telemetryTbody.innerHTML = stages
      .map((s) => {
        const m = s.meta;
        const u = m.usage || {};
        const t = m.telemetry || {};
        const layers = Object.entries(m.context_layer_tokens || {})
          .map(([k, v]) => `${k}:${formatNumber(v)}`)
          .join(" ");
        const metrics = Object.entries(m.stage_metrics || {})
          .map(([k, v]) => `${k}=${v}`)
          .join(", ");
        const hitRate =
          t.cache_hit_rate !== undefined && t.cache_hit_rate !== null
            ? `${(t.cache_hit_rate * 100).toFixed(1)}%`
            : "—";

        return `
          <tr>
            <td><strong>${escapeHtml(s.id)}</strong><br /><span class="muted">${escapeHtml(m.title || "")}</span></td>
            <td>${escapeHtml(m.executor || "—")}<br /><span class="muted">${escapeHtml(m.model || "—")}</span></td>
            <td class="num">${formatNumber(u.prompt_tokens)}</td>
            <td class="num">${formatNumber(u.completion_tokens)}</td>
            <td class="num">${formatNumber(u.total_tokens)}</td>
            <td class="num">${formatNumber(u.cache_hit_tokens)}</td>
            <td class="num">${hitRate}</td>
            <td class="num">${formatMs(t.latency_ms)}</td>
            <td class="num">${formatBytes(t.output_bytes)}</td>
            <td class="muted">${escapeHtml(layers || "—")}</td>
            <td class="muted">${escapeHtml(metrics || "—")}</td>
          </tr>
        `;
      })
      .join("");
  }

  function setupEvents() {
    els.tabs.forEach((tab) => {
      tab.addEventListener("click", () => {
        const target = tab.dataset.tab;
        els.tabs.forEach((t) => {
          const isActive = t === tab;
          t.classList.toggle("active", isActive);
          t.setAttribute("aria-selected", String(isActive));
        });
        els.views.forEach((v) => v.classList.toggle("active", v.id === `view-${target}`));
      });
    });

    els.promptRawToggle.addEventListener("change", (e) => {
      state.rawPrompt = e.target.checked;
      renderPromptViewer();
    });

    els.loadBtn.addEventListener("click", async () => {
      state.r2BaseUrl = els.r2Input.value.trim();
      state.runIdOverride = els.runSelect.value;
      localStorage.setItem("icm_r2_base_url", state.r2BaseUrl);
      localStorage.setItem("icm_r2_run_id", state.runIdOverride);
      await refreshRunList();
      loadAllData();
    });

    els.runSelect.addEventListener("change", () => {
      state.r2BaseUrl = els.r2Input.value.trim();
      state.runIdOverride = els.runSelect.value;
      localStorage.setItem("icm_r2_run_id", state.runIdOverride);
      loadAllData();
    });

    els.r2Input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") els.loadBtn.click();
    });

    els.copySystemBtn.addEventListener("click", async () => {
      const text = state.stages[state.selectedPromptStage]?.promptParsed?.systemText || "";
      if (text) await navigator.clipboard.writeText(text);
    });

    els.copyUserBtn.addEventListener("click", async () => {
      const text = state.stages[state.selectedPromptStage]?.promptParsed?.userText || "";
      if (text) await navigator.clipboard.writeText(text);
    });
  }

  async function init() {
    const params = new URLSearchParams(window.location.search);
    const fromQuery = params.get("r2");
    const fromStorage = localStorage.getItem("icm_r2_base_url");
    const fromConfig = window.ICM_CONFIG?.r2BaseUrl || "";

    const runQuery = params.get("run");
    const runStorage = localStorage.getItem("icm_r2_run_id");

    state.r2BaseUrl = (fromQuery ?? fromStorage ?? fromConfig).trim();
    state.runIdOverride = normalizeRunId(runQuery ?? runStorage ?? "");

    els.r2Input.value = state.r2BaseUrl;
    renderRunOptions([]);

    setupEvents();
    await refreshRunList();
    loadAllData();
  }

  init();
})();
