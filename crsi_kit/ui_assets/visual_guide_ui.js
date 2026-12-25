    /* === Built-In Dynamic Software User Manual & Inline ? Explainers (v1.0.1 — 100% Local, Zero CDNs) === */
    const VISUAL_GUIDE_SECTIONS = [
      { id: "overview", tab: "executive", title: "1. Overview & Learning (Health Card + Live Monitor)" },
      { id: "scoreboard", tab: "executive", title: "2. Verified Memory Scoreboard & Hardened Skills" },
      { id: "proof", tab: "proof", title: "3. Proof & Approvals (Scorecards, Queue & Data Ownership)" },
      { id: "codemap", tab: "arch", title: "4. Code Map (Zero-Token AST Dependency & Plan Roadmap)" },
      { id: "convo", tab: "convo", title: "5. Session Notes (Layer C Human Conversation Journal)" },
      { id: "classic", tab: "classic", title: "6. Full Controls & Memory (6-Node Pipeline + Risk Advisor)" }
    ];

    const _VG_FALLBACK_ENTRIES = VISUAL_GUIDE_SECTIONS.map((s) => ({
      id: s.id, chapter: s.id, tab: s.tab, tabLabel: s.title, targetEl: "tab-pane-" + s.tab,
      title: s.title, keywords: s.title.toLowerCase(),
      what: "Plain-English reference for " + s.title + ".",
      read: ["Open this tab to inspect live workspace telemetry and controls."],
      good: "Green PASS / healthy indicators and honest null badges for unmeasured metrics.",
      warn: "Amber/Red badges flag items needing review or safe rollback.",
      controls: "Use tab filters and inline ? buttons.",
      when: "Updates automatically via live localhost SSE or offline file load."
    }));

    function _vgAllEntries() {
      const core = typeof MANUAL_ENTRIES_CORE !== "undefined" ? MANUAL_ENTRIES_CORE : [];
      const extra = typeof MANUAL_ENTRIES_EXTRA !== "undefined" ? MANUAL_ENTRIES_EXTRA : [];
      const merged = core.concat(extra);
      return merged.length ? merged : _VG_FALLBACK_ENTRIES;
    }

    function _vgInlineHelpMap() {
      if (typeof MANUAL_INLINE_HELP !== "undefined") return MANUAL_INLINE_HELP;
      const out = {};
      _VG_FALLBACK_ENTRIES.forEach((e) => {
        out[e.id] = { entryId: e.id, title: e.title, what: e.what, good: e.good, when: e.when };
      });
      return out;
    }

    let visualGuideFilter = "ALL";
    let visualGuideSearch = "";
    let visualGuideMaskPath = false;
    let visualGuideExpanded = new Set(["topbar_header", "health_card", "memory_scoreboard"]);
    let visualGuideHighlightTimer = null;

    function _vgToneCss(tone) {
      const map = {
        green: { fg: "var(--green)", bg: "var(--green-soft)", border: "var(--green)", dash: false },
        amber: { fg: "var(--amber)", bg: "var(--amber-soft)", border: "var(--amber)", dash: false },
        red: { fg: "var(--red)", bg: "var(--red-soft)", border: "var(--red)", dash: false },
        purple: { fg: "var(--purple)", bg: "var(--purple-soft)", border: "var(--purple)", dash: false },
        dashed: { fg: "var(--muted)", bg: "var(--card-alt)", border: "var(--muted)", dash: true }
      };
      return map[tone] || { fg: "var(--blue)", bg: "var(--blue-soft)", border: "var(--blue)", dash: false };
    }

    function _vgLegendVisualSvg(kind) {
      const svgs = {
        trend_lines:
          '<svg viewBox="0 0 180 40" width="180" height="40" role="img" aria-label="Solid green pass line and dashed red rollback line">' +
          '<polyline fill="none" stroke="var(--green)" stroke-width="2.4" points="8,30 56,22 112,15 170,8" />' +
          '<circle cx="170" cy="8" r="3.2" fill="var(--green)" />' +
          '<polyline fill="none" stroke="var(--red)" stroke-width="2" stroke-dasharray="5,3" points="8,12 56,19 112,26 170,32" /></svg>',
        category_bars:
          '<svg viewBox="0 0 180 40" width="180" height="40" role="img" aria-label="Stacked green accepted, red rejected, blue baseline bar">' +
          '<rect x="6" y="11" width="108" height="16" rx="3" fill="var(--green)" />' +
          '<rect x="114" y="11" width="36" height="16" fill="var(--red)" />' +
          '<rect x="150" y="11" width="24" height="16" rx="3" fill="var(--blue)" /></svg>',
        recurrence_bars:
          '<svg viewBox="0 0 180 40" width="180" height="40" role="img" aria-label="Repeats green/red and status blue/amber bars">' +
          '<rect x="6" y="5" width="126" height="12" rx="3" fill="var(--green)" /><rect x="132" y="5" width="42" height="12" rx="3" fill="var(--red)" />' +
          '<rect x="6" y="23" width="136" height="12" rx="3" fill="var(--blue)" /><rect x="142" y="23" width="32" height="12" rx="3" fill="var(--amber)" /></svg>',
        wilson_ref:
          '<svg viewBox="0 0 180 40" width="180" height="40" role="img" aria-label="Wilson score bars with amber average and green median lines">' +
          '<rect x="6" y="8" width="142" height="9" rx="3" fill="var(--green)" /><rect x="6" y="23" width="96" height="9" rx="3" fill="var(--blue)" />' +
          '<line x1="112" y1="3" x2="112" y2="37" stroke="var(--amber)" stroke-width="1.8" stroke-dasharray="4,2" />' +
          '<line x1="128" y1="3" x2="128" y2="37" stroke="var(--green)" stroke-width="1.8" stroke-dasharray="2,2" /></svg>',
        codemap_arrows:
          '<svg viewBox="0 0 180 40" width="180" height="40" role="img" aria-label="Amber depends-on arrow and green used-by arrow">' +
          '<line x1="10" y1="12" x2="164" y2="12" stroke="var(--amber)" stroke-width="2.4" /><polygon points="164,8 174,12 164,16" fill="var(--amber)" />' +
          '<line x1="10" y1="28" x2="164" y2="28" stroke="var(--green)" stroke-width="2.4" /><polygon points="164,24 174,28 164,32" fill="var(--green)" /></svg>',
        diff_lines:
          '<svg viewBox="0 0 180 40" width="180" height="40" role="img" aria-label="Diff add green, delete red, hunk blue">' +
          '<rect x="6" y="3" width="168" height="10" rx="2" fill="var(--blue-soft)" /><text x="12" y="11" font-size="9" fill="var(--blue)">@@ -12,4 +12,5 @@</text>' +
          '<rect x="6" y="15" width="168" height="10" rx="2" fill="var(--green-soft)" /><text x="12" y="23" font-size="9" fill="var(--green)">+ added safe check</text>' +
          '<rect x="6" y="27" width="168" height="10" rx="2" fill="var(--red-soft)" /><text x="12" y="35" font-size="9" fill="var(--red)">- removed risky line</text></svg>'
      };
      return svgs[kind] || svgs.diff_lines;
    }

    function _vgLiveSummary(entryId) {
      const st = typeof currentState !== "undefined" ? currentState : null;
      const ex = typeof execDashboardData !== "undefined" ? execDashboardData : null;
      const ms = typeof lastMemoryScoreData !== "undefined" ? lastMemoryScoreData : null;
      const ag = typeof archGraphData !== "undefined" ? archGraphData : null;
      const cv = typeof convoData !== "undefined" ? convoData : null;
      const ps = typeof proofScorecardData !== "undefined" ? proofScorecardData : null;
      const pq = typeof proofQueueData !== "undefined" ? proofQueueData : null;
      const po = typeof proofOwnershipData !== "undefined" ? proofOwnershipData : null;
      if (!st && !ex && !ms && !ag && !cv) return null;
      const entries = (st && Array.isArray(st.entries)) ? st.entries : [];
      const mon = (ex && ex.live_learning_monitor) || {};
      const sb = (ms && ms.scoreboard) || (ex && ex.memory_scoreboard) || mon.verified_memory_scoreboard || null;
      const skills = (ms && ms.hardenedSkills) || (ex && ex.hardened_skills) || mon.hardened_skills || null;
      const hc = (ex && ex.health_card) || null;
      const stacks = (st && st.status && st.status.stacks) || [];
      const snapOn = Boolean(st && st.status && st.status.snapshot && st.status.snapshot.active);
      const acc = entries.filter((e) => e.verdict === "Accepted").length;
      const rej = entries.filter((e) => e.verdict === "Rejected").length;
      const fl = (sb && sb.fleet) || {};
      const dec = (st && st.pipeline && st.pipeline.decision) || null;
      const agSum = (ag && ag.summary) ? ((ag.summary.module_count || 0) + " modules · " + (ag.summary.edge_count || 0) + " edges · " + (ag.summary.circular_pair_count || 0) + " circular") : null;
      const map = {
        topbar_header: (st ? (st.project_name || "Workspace") : "Workspace") + " · stacks: " + (stacks.join(", ") || "general") + (visualGuideMaskPath ? " · Path Hidden" : ""),
        topbar_actions: snapOn ? "Active Safe Sandbox Copy pending" : ("Idle · " + entries.length + " logged run(s)"),
        health_card: hc ? ("VERDICT: " + (hc.verdict || "IDLE") + " · mode: " + (hc.source || "derived")) : null,
        live_monitor: "evidence_tier: " + (mon.evidence_tier || "dev_signal") + " · provider_cost: null",
        overview_kpis: mon.first_try_acceptance ? ("First-try " + ((mon.first_try_acceptance.overall && mon.first_try_acceptance.overall.display) || "n/a") + " · Follow-up fixes " + ((mon.aligned_ledger_metrics && mon.aligned_ledger_metrics.post_hoc_rework_display) || "n/a")) : null,
        chart_first_try: mon.first_try_acceptance ? ((mon.first_try_acceptance.rolling_series || []).length + " rolling point(s) · window=" + (mon.first_try_acceptance.window_size || 10)) : null,
        chart_recurrence: mon.failure_signature_recurrence ? ((mon.failure_signature_recurrence.distinct_signatures || 0) + " pattern(s) · " + (mon.failure_signature_recurrence.resolved_count || 0) + " fixed / " + (mon.failure_signature_recurrence.open_count || 0) + " open") : null,
        chart_rework_avoid: mon.aligned_ledger_metrics ? ("Avoided " + (mon.aligned_ledger_metrics.repeat_rejection_avoidance_display || "n/a") + " · Rework " + (mon.aligned_ledger_metrics.post_hoc_rework_display || "n/a")) : null,
        chart_attribution: mon.memory_attribution ? (((mon.memory_attribution.rules && mon.memory_attribution.rules.project_active) || 0) + " active guardrails · " + (mon.memory_attribution.gists_active || 0) + " gists") : null,
        memory_scoreboard: sb ? ("mcp_events_attached: " + Boolean((ms && ms.mcpAttached) || sb.mcp_events_attached) + " · " + (fl.scored_count || 0) + " scored / " + (fl.unscored_count || 0) + " unscored · " + (typeof fl.avg === "number" ? ("Avg " + fl.avg.toFixed(1)) : "Avg Unscored")) : null,
        hardened_skills: skills ? ((skills.count || 0) + " hardened · " + (fl.compile_candidate_count || 0) + " compile-ready") : null,
        story_table: ex ? ((ex.story_rows || []).length + " run(s) in Story Table") : null,
        active_guardrails: ex ? ((ex.rules || []).length + " active guardrail(s)") : null,
        short_takeaways: ex ? ((ex.gists || []).length + " takeaway(s) · " + (ex.gists || []).filter((g) => g.open_question).length + " open question(s)") : null,
        proof_approvals: ps ? ("Counted " + ((ps.anti_survivorship && ps.anti_survivorship.eligible_runs) || 0) + " · Timeouts " + ((ps.anti_survivorship && ps.anti_survivorship.timeout_count) || 0) + " · Excluded " + ((ps.anti_survivorship && ps.anti_survivorship.excluded_count) || 0)) : null,
        approval_queue: pq ? ((pq.pending_count || 0) + " pending · " + (pq.verified_count || 0) + " global_verified") : null,
        data_ownership: po ? (Object.values(po.records || {}).reduce((s, a) => s + (Array.isArray(a) ? a.length : 0), 0) + " inspectable record(s)") : null,
        code_map: agSum,
        arch_diagram: agSum,
        arch_inspector: agSum,
        arch_plan_map: (ag && ag.active_plan) ? ("Active: " + (ag.active_plan.current_phase || ag.active_plan.plan_id || "synced")) : null,
        session_notes: cv ? ((cv.total_project || 0) + " project note(s) · " + (cv.total_global || 0) + " global") : null,
        classic_pipeline: dec ? ("Latest decision: " + (dec.status || "idle") + (dec.summary ? (" (" + String(dec.summary).slice(0, 42) + ")") : "")) : null,
        classic_kpis_inspector: entries.length + " total · " + acc + " Accepted · " + rej + " Rejected",
        saved_lessons: entries.length + " total · " + acc + " Accepted · " + rej + " Rejected",
        classic_dev_details: st ? ((st.events || []).length + " telemetry event(s) · " + (st.live_diffs || []).length + " live diff(s)") : null,
        classic_pitfalls_tools: st ? (rej + " recorded pitfall(s) · " + (((st.status && st.status.cross_project_lessons) || []).length) + " cross-project lesson(s)") : null
      };
      return map[entryId] || null;
    }

    function _vgRenderColorLegend(qLower) {
      const host = document.getElementById("visual-guide-legend");
      if (!host) return;
      const legend = typeof MANUAL_COLOR_LEGEND !== "undefined" ? MANUAL_COLOR_LEGEND : null;
      if (!legend || (visualGuideFilter !== "ALL" && visualGuideFilter !== "legend" && !qLower)) { host.innerHTML = ""; return; }

      const matchTxt = (txt) => !qLower || String(txt || "").toLowerCase().includes(qLower);
      const pills = (legend.pills || []).filter((p) => matchTxt(p.name + " " + p.badges.join(" ") + " " + p.meaning));
      const visuals = (legend.visuals || []).filter((v) => matchTxt(v.title + " " + v.where + " " + v.meaning));
      if (!pills.length && !visuals.length) { host.innerHTML = ""; return; }

      const pillsHtml = pills.map((p) => {
        const c = _vgToneCss(p.tone);
        const st = "border:1.5px " + (c.dash ? "dashed " : "solid ") + c.border + ";background:" + c.bg + ";color:" + c.fg + ";";
        const badges = p.badges.map((b) => '<span class="pill" style="' + st + '">' + escHtml(b) + "</span>").join(" ");
        return '<div class="vg-legend-item"><div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;">' +
          '<span class="vg-swatch" style="' + st + '" aria-hidden="true"></span><strong>' + escHtml(p.name) + "</strong></div>" +
          '<div style="display:flex;flex-wrap:wrap;gap:5px;margin-bottom:6px;">' + badges + '</div><div class="hint">' + escHtml(p.meaning) + "</div></div>";
      }).join("");

      const visualsHtml = visuals.map((v) => (
        '<div class="vg-legend-item"><div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:4px;">' +
        "<strong>" + escHtml(v.title) + '</strong><span class="pill">' + escHtml(v.where) + "</span></div>" +
        '<div class="vg-legend-svg">' + _vgLegendVisualSvg(v.kind) + '</div><div class="hint" style="margin-top:6px;">' + escHtml(v.meaning) + "</div></div>"
      )).join("");

      host.innerHTML =
        '<section class="panel" id="vg-sec-legend" aria-label="Master Color, Line and Badge Legend Decoder">' +
          '<h3><span>Master Color, Line &amp; Badge Legend Decoder</span><span class="pill live">Theme-Adaptive (Dark &amp; Light)</span></h3>' +
          '<div class="hint">Every color pill, line style, bar stack, and arrow in CRSI Studio uses consistent semantic CSS variables across Light and Dark themes.</div>' +
          (pillsHtml ? '<div class="vg-legend-grid">' + pillsHtml + "</div>" : "") +
          (visualsHtml ? '<div class="vg-legend-grid" style="margin-top:8px;">' + visualsHtml + "</div>" : "") +
        "</section>";
    }

    function renderVisualGuide() {
      const host = document.getElementById("visual-guide-sections");
      if (!host) return;
      const allEntries = _vgAllEntries();
      const qLower = visualGuideSearch.trim().toLowerCase();
      _vgRenderColorLegend(qLower);

      const matches = allEntries.filter((entry) => {
        if (visualGuideFilter === "legend" && !qLower) return false;
        if (visualGuideFilter !== "ALL" && visualGuideFilter !== "legend" && entry.chapter !== visualGuideFilter) return false;
        if (!qLower) return true;
        const hay = [
          entry.id, entry.title, entry.tabLabel, entry.keywords, entry.what,
          (entry.read || []).join(" "), entry.good, entry.warn, entry.controls, entry.when
        ].join(" ").toLowerCase();
        return hay.includes(qLower);
      });

      const countEl = document.getElementById("vg-match-count");
      if (countEl) countEl.textContent = "Showing " + matches.length + " of " + allEntries.length + " documented components";
      if (!matches.length) {
        host.innerHTML = visualGuideFilter === "legend" && !qLower
          ? ""
          : '<div class="panel"><div class="hint">No manual components matched <strong>"' + escHtml(visualGuideSearch) + '"</strong>. Clear search or switch to All Manual Chapters.</div></div>';
        return;
      }

      host.innerHTML = matches.map((entry) => {
        const isOpen = Boolean(qLower) || visualGuideExpanded.has(entry.id);
        const liveTxt = _vgLiveSummary(entry.id);
        const liveHtml = liveTxt
          ? '<div class="vg-live-pill"><span class="pill live">Right Now in Your Workspace</span> <span>' + escHtml(liveTxt) + "</span></div>"
          : '<div class="vg-live-pill"><span class="pill nullable">No live data loaded yet — example shown below</span></div>';
        const readList = (entry.read || []).map((r) => "<li>" + escHtml(r) + "</li>").join("");
        return (
          '<article class="panel guide-card" id="vg-entry-' + escHtml(entry.id) + '" data-vg-entry="' + escHtml(entry.id) + '" data-vg-section="' + escHtml(entry.chapter) + '">' +
            '<div class="vg-entry-head"><div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">' +
              '<button type="button" class="btn vg-toggle-btn" data-vg-toggle="' + escHtml(entry.id) + '" aria-expanded="' + (isOpen ? "true" : "false") + '">' + (isOpen ? "▾" : "▸") + "</button>" +
              '<div><strong class="vg-entry-title">' + escHtml(entry.title) + '</strong> <span class="pill stack">' + escHtml(entry.tabLabel) + "</span></div></div>" +
              '<button type="button" class="btn" data-vg-jump-live="' + escHtml(entry.id) + '">Jump to Live Component →</button></div>' +
            liveHtml +
            '<div class="vg-entry-body"' + (isOpen ? "" : ' style="display:none;"') + ">" +
              '<div class="mini-card"><strong>What It Displays (Plain English):</strong> ' + escHtml(entry.what) + "</div>" +
              '<div class="mini-card"><strong>How to Read Every Metric / Column / Bar / Color:</strong><ul class="vg-read-list">' + readList + "</ul></div>" +
              '<div class="guide-example-row"><div class="mini-card guide-good"><strong>Good Example:</strong> ' + escHtml(entry.good) + "</div>" +
              '<div class="mini-card guide-warn"><strong>Warning / Empty Example:</strong> ' + escHtml(entry.warn) + "</div></div>" +
              '<div class="mini-card"><strong>Interactive Controls &amp; Exports:</strong> ' + escHtml(entry.controls) + "</div>" +
              '<div class="mini-card guide-when"><strong>When It Updates &amp; Where Data Lives:</strong> ' + escHtml(entry.when) + "</div>" +
            "</div></article>"
        );
      }).join("");
    }

    function _vgFlashElement(el) {
      if (!el || !el.classList) return;
      el.classList.add("vg-flash-highlight");
      if (visualGuideHighlightTimer) clearTimeout(visualGuideHighlightTimer);
      visualGuideHighlightTimer = setTimeout(() => { el.classList.remove("vg-flash-highlight"); }, 1800);
    }

    function openUserManualEntry(entryOrSectionId) {
      const entries = _vgAllEntries();
      const found = entries.find((e) => e.id === entryOrSectionId) || entries.find((e) => e.chapter === entryOrSectionId);
      const targetId = found ? found.id : entryOrSectionId;
      visualGuideFilter = "ALL";
      visualGuideSearch = "";
      const searchEl = document.getElementById("vg-manual-search");
      if (searchEl) searchEl.value = "";
      document.querySelectorAll("[data-vg-filter]").forEach((b) => {
        const active = b.dataset.vgFilter === "ALL";
        b.classList.toggle("active", active);
        b.setAttribute("aria-pressed", active ? "true" : "false");
      });
      if (targetId) visualGuideExpanded.add(targetId);
      if (typeof setMainTab === "function") setMainTab("guide");
      else renderVisualGuide();
      const el = document.getElementById("vg-entry-" + targetId) || document.getElementById("vg-sec-" + entryOrSectionId);
      if (el) {
        if (typeof el.scrollIntoView === "function") el.scrollIntoView({ behavior: "smooth", block: "start" });
        _vgFlashElement(el);
      }
    }

    function openVisualGuideSection(sectionId) { openUserManualEntry(sectionId); }

    function jumpToLiveComponent(entryId) {
      const entry = _vgAllEntries().find((e) => e.id === entryId);
      if (!entry) return;
      if (typeof setMainTab === "function") setMainTab(entry.tab || "executive");
      const target = document.getElementById(entry.targetEl);
      if (target) {
        if (typeof target.scrollIntoView === "function") target.scrollIntoView({ behavior: "smooth", block: "center" });
        _vgFlashElement(target);
      }
    }

    function toggleInlineHelp(btn) {
      const key = btn.dataset.helpKey || "";
      const item = _vgInlineHelpMap()[key];
      if (!item) return;
      const popId = "inline-help-pop-" + key;
      const existing = document.getElementById(popId);
      if (existing) { existing.remove(); btn.setAttribute("aria-expanded", "false"); return; }
      const box = document.createElement("div");
      box.id = popId;
      box.className = "help-q-pop";
      box.setAttribute("role", "region");
      box.setAttribute("aria-label", item.title + " explanation");
      box.innerHTML =
        '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:4px;">' +
          "<strong>" + escHtml(item.title) + "</strong>" +
          '<button type="button" class="btn" data-vg-jump="' + escHtml(item.entryId || key) + '">Open in User Manual →</button></div>' +
        "<div><strong>Plain English:</strong> " + escHtml(item.what) + "</div>" +
        '<div style="margin-top:4px;"><strong>What Good Looks Like:</strong> ' + escHtml(item.good) + "</div>" +
        '<div style="margin-top:4px;"><strong>When It Updates:</strong> ' + escHtml(item.when) + "</div>";
      const anchor = btn.closest("h3, .health-head, .monitor-strip, .canvas-head") || btn.parentElement;
      if (anchor && anchor.parentElement) { anchor.insertAdjacentElement("afterend", box); btn.setAttribute("aria-expanded", "true"); }
    }

    function applyPrivacySafeHeader(state) {
      const pathEl = document.getElementById("project-path");
      const btn = document.getElementById("privacy-path-toggle");
      if (btn) {
        btn.textContent = visualGuideMaskPath ? "Show Local Path" : "Hide Local Path";
        btn.setAttribute("aria-pressed", visualGuideMaskPath ? "true" : "false");
      }
      if (!pathEl) return;
      const st = state || (typeof currentState !== "undefined" ? currentState : null) || {};
      if (visualGuideMaskPath) {
        const name = String(st.project_name || "Project").trim() || "Project";
        pathEl.textContent = "workspace: ./" + name + " (privacy-safe header)";
      } else if (st.project_root) {
        pathEl.textContent = st.project_root;
      }
    }

    function wireVisualGuideUi() {
      const qs = new URLSearchParams(window.location.search || "");
      const demoParam = (qs.get("demo_header") || qs.get("privacy") || "").trim().toLowerCase();
      if (demoParam === "1" || demoParam === "true" || demoParam === "yes") visualGuideMaskPath = true;
      else { try { if (localStorage.getItem("crsi_mask_path") === "1") visualGuideMaskPath = true; } catch (_) {} }

      const prevSetTab = typeof setMainTab === "function" ? setMainTab : null;
      setMainTab = function (tab) {
        const guidePane = document.getElementById("tab-pane-guide");
        const btnGuide = document.getElementById("tab-btn-guide");
        if (tab === "guide") {
          activeTab = "guide";
          ["executive", "proof", "arch", "convo", "classic"].forEach((k) => {
            const p = document.getElementById("tab-pane-" + k);
            const b = document.getElementById("tab-btn-" + k);
            if (p) p.style.display = "none";
            if (b) { b.classList.remove("active"); b.setAttribute("aria-selected", "false"); }
          });
          if (guidePane) guidePane.style.display = "flex";
          if (btnGuide) { btnGuide.classList.add("active"); btnGuide.setAttribute("aria-selected", "true"); }
          renderVisualGuide();
          return;
        }
        if (guidePane) guidePane.style.display = "none";
        if (btnGuide) { btnGuide.classList.remove("active"); btnGuide.setAttribute("aria-selected", "false"); }
        if (prevSetTab) prevSetTab(tab);
        ["executive", "proof", "arch", "convo", "classic"].forEach((k) => {
          const b = document.getElementById("tab-btn-" + k);
          if (b) b.setAttribute("aria-selected", activeTab === k ? "true" : "false");
        });
      };

      const btnGuide = document.getElementById("tab-btn-guide");
      if (btnGuide) btnGuide.addEventListener("click", () => setMainTab("guide"));
      const btnPrivacy = document.getElementById("privacy-path-toggle");
      if (btnPrivacy) {
        btnPrivacy.addEventListener("click", () => {
          visualGuideMaskPath = !visualGuideMaskPath;
          try { localStorage.setItem("crsi_mask_path", visualGuideMaskPath ? "1" : "0"); } catch (_) {}
          applyPrivacySafeHeader(currentState);
          if (activeTab === "guide") renderVisualGuide();
        });
      }
      const searchEl = document.getElementById("vg-manual-search");
      if (searchEl) searchEl.addEventListener("input", () => { visualGuideSearch = searchEl.value || ""; renderVisualGuide(); });
      const btnExp = document.getElementById("vg-expand-all");
      if (btnExp) btnExp.addEventListener("click", () => { _vgAllEntries().forEach((e) => visualGuideExpanded.add(e.id)); renderVisualGuide(); });
      const btnCol = document.getElementById("vg-collapse-all");
      if (btnCol) btnCol.addEventListener("click", () => { visualGuideExpanded.clear(); renderVisualGuide(); });

      document.querySelectorAll("[data-vg-filter]").forEach((btn) => {
        btn.addEventListener("click", () => {
          visualGuideFilter = btn.dataset.vgFilter || "ALL";
          document.querySelectorAll("[data-vg-filter]").forEach((b) => {
            const on = b === btn;
            b.classList.toggle("active", on);
            b.setAttribute("aria-pressed", on ? "true" : "false");
          });
          renderVisualGuide();
        });
      });

      document.addEventListener("click", (ev) => {
        const qBtn = ev.target.closest("button[data-help-key]");
        if (qBtn) { toggleInlineHelp(qBtn); return; }
        const jumpBtn = ev.target.closest("button[data-vg-jump]");
        if (jumpBtn) { openUserManualEntry(jumpBtn.dataset.vgJump || "health_card"); return; }
        const liveBtn = ev.target.closest("button[data-vg-jump-live]");
        if (liveBtn) { jumpToLiveComponent(liveBtn.dataset.vgJumpLive || ""); return; }
        const togBtn = ev.target.closest("button[data-vg-toggle]");
        if (togBtn) {
          const id = togBtn.dataset.vgToggle || "";
          if (visualGuideExpanded.has(id)) visualGuideExpanded.delete(id);
          else visualGuideExpanded.add(id);
          renderVisualGuide();
          return;
        }
        const tabBtn = ev.target.closest("button[data-vg-open-tab]");
        if (tabBtn && typeof setMainTab === "function") setMainTab(tabBtn.dataset.vgOpenTab || "executive");
      });

      if (typeof renderState === "function") {
        const prevRender = renderState;
        renderState = function (st) { prevRender(st); applyPrivacySafeHeader(st); if (activeTab === "guide") renderVisualGuide(); };
      }
      if (typeof renderExecDashboard === "function") {
        const prevExec = renderExecDashboard;
        renderExecDashboard = function (d) { prevExec(d); if (activeTab === "guide") renderVisualGuide(); };
      }
      if (typeof renderArchMap === "function") {
        const prevArch = renderArchMap;
        renderArchMap = function () { prevArch(); if (activeTab === "guide") renderVisualGuide(); };
      }
      renderVisualGuide();
      applyPrivacySafeHeader(typeof currentState !== "undefined" ? currentState : null);
    }

    wireVisualGuideUi();
