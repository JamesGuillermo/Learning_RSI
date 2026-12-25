    /* === Built-In Visual Guide & Inline ? Explainers (v1.0.0 Option A — 100% Local, Zero CDNs) === */
    const VISUAL_GUIDE_SECTIONS = [
      {
        id: "overview",
        tab: "executive",
        title: "1. Overview & Learning (Health Card + Live Monitor)",
        tagline: "Your 10-second dashboard: Is the project healthy right now, and are mistakes actually decreasing?",
        what: "Combines the 5-line Quick Workspace Health Check with rolling 10-run pass/rollback trends, bug non-recurrence, and honest missing-data badges.",
        good: "Health badge is PASS (green), First-Try Acceptance trends upward, Mistakes Stayed Fixed stays high, and unmeasured provider API costs stay honestly marked null (not_assessable).",
        warn: "Health badge is FAIL or PENDING (amber/red), Follow-Up Fix Rate climbs, or a bug signature recurs multiple times — click Run Fast Safety Check or inspect Recent Runs.",
        when: "Updates live over localhost SSE after every crsi-run cycle, or immediately when you click Run Fast Safety Check.",
        svgTitle: "Overview & Learning Annotated Layout",
        pins: [
          { n: 1, x: 96, y: 34, label: "Quick Workspace Health Check", desc: "Instant 5-line PASS/FAIL summary; click Run Fast Safety Check to run Tier-1 compile + privacy gates live." },
          { n: 2, x: 324, y: 34, label: "Honesty Notice (dev_signal)", desc: "Prevents fake proof: unmeasured LLM tokens/USD remain strictly null (not_assessable), never 0." },
          { n: 3, x: 146, y: 108, label: "4 Plain-English KPIs", desc: "First-try pass rate, mistakes that stayed fixed, follow-up rework rate, and local file compaction estimate." },
          { n: 4, x: 386, y: 108, label: "10-Run Trend & Recurrence", desc: "Inline SVG trend charts showing whether rollbacks shrink and prior bug signatures stay solved." }
        ],
        boxes: [
          { x: 14, y: 16, w: 224, h: 48, tone: "green", title: "Health Card · PASS", sub: "5-line instant + fast gate" },
          { x: 248, y: 16, w: 258, h: 48, tone: "amber", title: "Honesty Strip · dev_signal", sub: "Unmeasured API cost = null" },
          { x: 14, y: 74, w: 224, h: 72, tone: "blue", title: "4 Learning KPIs", sub: "First-Try · Fixed · Rework · Brief" },
          { x: 248, y: 74, w: 258, h: 72, tone: "purple", title: "Rolling Charts + Story Table", sub: "Code vs Docs · Active Guardrails" }
        ]
      },
      {
        id: "scoreboard",
        tab: "executive",
        title: "2. Verified Memory Scoreboard & Hardened Skills",
        tagline: "Proves which saved rules and lessons actually helped pass real code tests — with zero AI self-grading.",
        what: "Tracks every memory returned by crsi_retrieve and scores it from 0–100 using a conservative Wilson lower-bound computed strictly by Python code after crsi-run evaluates real tests.",
        good: "Badge reads mcp_events_attached: true, SHA-256 Chain OK shows real eval events, scored memories climb toward 85+ with n >= 3 wins, and Compile Ready turns green for proven patterns.",
        warn: "Everything shows Unscored (null) and mcp_events_attached: false — this simply means you have not yet called crsi_retrieve via crsi-mcp before a crsi-run cycle in this project.",
        when: "Starts Unscored (null) on purpose. Updates automatically every time your AI calls crsi_retrieve (logs .crsi_local/retrieval_trace.jsonl) followed by crsi-run evaluate or crsi-run worktree evaluate.",
        svgTitle: "Verified Memory Scoreboard Lifecycle",
        pins: [
          { n: 1, x: 96, y: 34, label: "MCP Attachment & SHA-256 Chain", desc: "mcp_events_attached flips false -> true on the first crsi_retrieve + crsi-run cycle; SHA-256 hashes prevent tampering." },
          { n: 2, x: 350, y: 34, label: "Fleet Avg & Median (Scored Only)", desc: "Excludes Unscored (null) items so new memories never artificially drag down or inflate fleet stats." },
          { n: 3, x: 148, y: 112, label: "Wilson Lower-Bound Bars (0–100)", desc: "Conservative score rewards consistent wins across multiple runs instead of 1 lucky pass." },
          { n: 4, x: 396, y: 112, label: "Compile Ready -> Hardened Skills", desc: "At >= 3 wins, >= 85.0 score, and 0 regressions, a pattern can graduate into a read-only SHA-256 tool." }
        ],
        boxes: [
          { x: 14, y: 16, w: 236, h: 48, tone: "green", title: "mcp_events_attached: true", sub: "SHA-256 tamper-evident chain" },
          { x: 260, y: 16, w: 246, h: 48, tone: "blue", title: "Fleet Avg / Median", sub: "Scored only · null excluded" },
          { x: 14, y: 74, w: 236, h: 72, tone: "amber", title: "Memory Score Bars (0-100)", sub: "Unscored (null) -> Scored -> Ready" },
          { x: 260, y: 74, w: 246, h: 72, tone: "purple", title: "Hardened Skills (0-Scan)", sub: ">= 3 wins · >= 85.0 · 0 reg" }
        ]
      },
      {
        id: "proof",
        tab: "proof",
        title: "3. Proof & Approvals (Scorecards, Queue & Data Ownership)",
        tagline: "Auditable benchmark proof, human approval firewall for shared rules, and one-click data export/delete.",
        what: "Separates early dev signals from paired statistical proof, lets you Approve or Reject cross-project rules before they go global, and gives you full Inspect / Export / Supersede / Delete control.",
        good: "0 timeouts or silent exclusions, clear evidence tier badge, pending global rules reviewed with a note, and all project/global records inspectable in safe JSON.",
        warn: "High timeout/excluded counts, 'Not Enough Paired Data' banner (do not claim statistical proof yet), or stale pending rules waiting for your Approve/Reject click.",
        when: "Project summary updates on every run; Paired Scorecard populates when you load a local observer .jsonl log; Approval Queue updates whenever crsi-sim rules propose creates a candidate.",
        svgTitle: "Proof, Governance & Data Ownership Flow",
        pins: [
          { n: 1, x: 102, y: 34, label: "Anti-Survivorship KPIs", desc: "Counts timeouts as failures and shows excluded/unmatched runs so benchmarks cannot cherry-pick." },
          { n: 2, x: 356, y: 34, label: "Human Approval Firewall", desc: "Cross-project rules stay quarantined until you explicitly click Approve or Reject with an audit note." },
          { n: 3, x: 148, y: 112, label: "Paired Scorecard Exports", desc: "Download auditable JSON, CSV, or Markdown reports with exact confidence intervals and null telemetry." },
          { n: 4, x: 390, y: 112, label: "One-Click Data Ownership", desc: "Inspect, Export, Replace (Supersede), or Delete/Archive any rule, gist, or session note anytime." }
        ],
        boxes: [
          { x: 14, y: 16, w: 232, h: 48, tone: "blue", title: "1. Verified Scorecard", sub: "Counted · Timeouts · Excluded" },
          { x: 256, y: 16, w: 250, h: 48, tone: "green", title: "2. Approval Queue", sub: "Approve / Reject global rules" },
          { x: 14, y: 74, w: 232, h: 72, tone: "amber", title: "Paired Comparisons", sub: "p-value · 95% CI · null cost" },
          { x: 256, y: 74, w: 250, h: 72, tone: "purple", title: "3. Your Data & Privacy", sub: "Inspect · Export · Delete" }
        ]
      },
      {
        id: "codemap",
        tab: "arch",
        title: "4. Code Map (Zero-Token AST Dependency & Plan Roadmap)",
        tagline: "See how every file connects and what might break before you edit — computed locally with zero LLM tokens.",
        what: "Parses Python imports directly via local AST in milliseconds to draw your Plan 0–12 progress map, module dependency graph, coupling hotspots, and click-to-inspect blast radius.",
        good: "0 Circular Pairs, Green Leaf/Safe boundaries, Plan roadmap nodes turning green, and fast (<100ms) local AST scans.",
        warn: "Red/Dashed Circular import pairs or Amber Monolith (>500L) badges — use these as refactor signals and inspect blast radius before editing.",
        when: "Scans live from disk whenever you open the Code Map tab or click Refresh Live Scan (works even on unpushed local branches).",
        svgTitle: "Zero-Token Code Map & Blast Radius",
        pins: [
          { n: 1, x: 108, y: 34, label: "Plan 0–12 Live Progress Map", desc: "Auto-synced from ACTIVE_PLAN.json + master backlog: Green = Done, Amber = Active, Slate = Queued." },
          { n: 2, x: 364, y: 34, label: "4-Color Pareto Boundaries", desc: "Green Leaf/Safe, Blue Core Hub, Amber Monolith (>500L), Red Circular import pair." },
          { n: 3, x: 146, y: 112, label: "Click-to-Inspect Blast Radius", desc: "Click any module box: Amber arrows = what it depends on; Green arrows = what breaks if you change it." },
          { n: 4, x: 392, y: 112, label: "Coupling Hotspots & SVG Export", desc: "Shows top fan-in/fan-out files and exports standalone SVG/HTML diagrams for docs or sharing." }
        ],
        boxes: [
          { x: 14, y: 16, w: 236, h: 48, tone: "green", title: "Plan 0–12 Roadmap", sub: "Synced from ACTIVE_PLAN.json" },
          { x: 260, y: 16, w: 246, h: 48, tone: "blue", title: "0-Token AST Scan", sub: "Modules · Edges · Circular = 0" },
          { x: 14, y: 74, w: 236, h: 72, tone: "amber", title: "Interactive Architecture SVG", sub: "Click box -> Depends / Used by" },
          { x: 260, y: 74, w: 246, h: 72, tone: "purple", title: "Hotspots + Filter Cards", sub: "Export SVG or standalone HTML" }
        ]
      },
      {
        id: "convo",
        tab: "convo",
        title: "5. Session Notes (Layer C Human Conversation Journal)",
        tagline: "A searchable, human-readable memory of why decisions were made — kept out of AI context unless queried.",
        what: "Records structured summaries of substantive work sessions (Prompt, Key Insight, Concrete Facts, 80/20 Pareto takeaway, 5W1H context, and Thinking Effort) without bloating AI prompts.",
        good: "High 5W1H coverage, concise 80/20 takeaways linked to SIM IDs or Gists, and fast search across This Project Only or All Projects.",
        warn: "0 logged turns when you want cross-session decision history — ask your AI or run crsi-sim convo add --sync-md after key sessions.",
        when: "Updates automatically whenever crsi-sim convo add or MCP crsi_log_turn logs a substantive turn; switch between This Project Only and All Projects anytime.",
        svgTitle: "Layer C Session Notes Structure",
        pins: [
          { n: 1, x: 108, y: 34, label: "Scope Switch & Exports", desc: "Toggle between This Project Only and All Projects, or download CONVERSATION_LOG.md / CSV." },
          { n: 2, x: 364, y: 34, label: "Effort & 5W1H KPIs", desc: "Tracks high/medium/low thinking effort split, 5W1H completeness, and SIM/Gist traceability." },
          { n: 3, x: 148, y: 112, label: "Weighted Relevance Search", desc: "Filter by keyword or thinking effort; never auto-dumped into AI context (zero token bloat)." },
          { n: 4, x: 392, y: 112, label: "80/20 Pareto & Facts Card", desc: "Captures the core insight, concrete verified facts, and the 20% takeaway driving 80% of value." }
        ],
        boxes: [
          { x: 14, y: 16, w: 236, h: 48, tone: "blue", title: "Project / Global Scope", sub: "Export MD & CSV anytime" },
          { x: 260, y: 16, w: 246, h: 48, tone: "purple", title: "Effort & 5W1H KPIs", sub: "High/Med/Low · SIM links" },
          { x: 14, y: 74, w: 236, h: 72, tone: "green", title: "Search & Filter Bar", sub: "Query on demand (0 bloat)" },
          { x: 260, y: 74, w: 246, h: 72, tone: "amber", title: "Structured Turn Cards", sub: "Insight · Facts · 80/20 · 5W1H" }
        ]
      },
      {
        id: "classic",
        tab: "classic",
        title: "6. Full Controls & Memory (6-Node Pipeline + Risk Advisor)",
        tagline: "Watch the 6-step AI safety airbag in real time, check edit risk beforehand, and search every saved lesson.",
        what: "Shows the ComfyUI-style 6-node safety loop (Read Lessons -> Check Past Fails -> Save Sandbox Copy -> Live Edit & Diff -> Run Safety Check -> Keep or Auto-Undo) plus Pre-Edit Risk Check and BM25 search.",
        good: "Green node borders through step 6 (Accepted), Low Risk before edits, and clean diff previews in Developer Details mode.",
        warn: "Amber Pending Snapshot banner (finish with crsi-run evaluate or click Restore Safe Copy), High Risk warning matching a prior Rejected entry, or Red node border (auto-undone).",
        when: "Streams live over SSE during every crsi-run snapshot / worktree session; Pre-Edit Risk Check and BM25 search run immediately on submit/typing.",
        svgTitle: "6-Step Safety Loop & Risk Advisor",
        pins: [
          { n: 1, x: 96, y: 34, label: "6-Node Live Safety Loop", desc: "Click any node (1..6) to inspect what happened, file diffs, and Automated Safety Check stdout/stderr." },
          { n: 2, x: 364, y: 34, label: "Safety Score Trajectory", desc: "Plots verified scores (0.0–1.0) over time; Green = Kept, Red = Auto-Undone, Blue = Baseline." },
          { n: 3, x: 146, y: 112, label: "Pre-Edit Risk Advisor", desc: "Type files + rationale before editing to check past Rejections, sensitive paths, and active Guardrails." },
          { n: 4, x: 392, y: 112, label: "BM25 Memory & Pitfalls", desc: "Search project + global lessons by error or topic; Past Mistakes panel keeps Rejected ideas visible." }
        ],
        boxes: [
          { x: 14, y: 16, w: 236, h: 48, tone: "green", title: "6-Node Safety Pipeline", sub: "Read -> Check -> Copy -> Eval -> Keep" },
          { x: 260, y: 16, w: 246, h: 48, tone: "blue", title: "Step Inspector + Score SVG", sub: "Live diffs in Developer Details" },
          { x: 14, y: 74, w: 236, h: 72, tone: "amber", title: "Pre-Edit Risk Advisor", sub: "Low / Med / High before edits" },
          { x: 260, y: 74, w: 246, h: 72, tone: "red", title: "BM25 Ledger & Pitfalls", sub: "Past Rejected fails never hidden" }
        ]
      }
    ];

    const INLINE_HELP_ITEMS = {
      health_card: {
        section: "overview",
        title: "Quick Workspace Health Check",
        what: "A 5-line snapshot of whether your repository compiles cleanly, passes privacy checks, and has no half-finished snapshots.",
        good: "PASS (green) with Blocking: none.",
        when: "Shows an instant estimate on page load; click Run Fast Safety Check to run live Tier-1 checks (~1s)."
      },
      live_monitor: {
        section: "overview",
        title: "Live Learning Monitor & Honesty Strip",
        what: "Tracks whether first-try acceptance is rising and past bugs stay fixed across 10-run windows.",
        good: "First-try rate rises, rework stays low, and unmeasured provider token costs stay honestly null.",
        when: "Updates automatically after every crsi-run evaluate or crsi-run worktree evaluate."
      },
      memory_scoreboard: {
        section: "scoreboard",
        title: "Verified Memory Scoreboard (Code-Only)",
        what: "Scores saved rules and episodes (0–100 Wilson lower-bound) strictly from real test results — never AI self-ratings.",
        good: "mcp_events_attached: true, SHA-256 Chain OK, and scored memories climbing toward Compile Ready (>= 85.0, n >= 3).",
        when: "Starts Unscored (null). Populates automatically after your AI calls crsi_retrieve via crsi-mcp before a crsi-run cycle."
      },
      hardened_skills: {
        section: "scoreboard",
        title: "Hardened Procedural Skills (0-Scan Tools)",
        what: "Proven workflows promoted into read-only, SHA-256-locked recipes so future sessions can reuse them without re-scanning history.",
        good: "Read-Only SHA-256 badge with >= 3 verified SIM refs and 0 regressions.",
        when: "Populates when a Compile Ready memory is hardened via skill_registry.harden_skill."
      },
      proof_approvals: {
        section: "proof",
        title: "Proof & Approvals",
        what: "Auditable benchmark scorecards, a human Approve/Reject firewall for cross-project rules, and full data export/delete controls.",
        good: "0 silent exclusions, reviewed global candidates, and clean JSON/CSV/MD exports.",
        when: "Project stats update every run; paired rows populate when loading an observer .jsonl benchmark log."
      },
      code_map: {
        section: "codemap",
        title: "Zero-Token Code Map",
        what: "Local Python AST dependency diagram, Plan 0–12 roadmap, and click-to-inspect blast radius computed with zero LLM tokens.",
        good: "0 circular pairs, clean green leaf boundaries, and clear blast-radius awareness before editing.",
        when: "Scans live on disk whenever you open Code Map or click Refresh Live Scan."
      },
      session_notes: {
        section: "convo",
        title: "Session Notes (Layer C)",
        what: "Structured human memory of why decisions were made (Insight, Facts, 80/20 Pareto, 5W1H) stored outside AI prompt bloat.",
        good: "Clear 80/20 takeaways linked to SIM runs or gists.",
        when: "Updates whenever crsi-sim convo add --sync-md or MCP crsi_log_turn logs a turn."
      },
      classic_pipeline: {
        section: "classic",
        title: "6-Node Safety Loop & Pre-Edit Risk Check",
        what: "Real-time view of the 6-step snapshot/worktree airbag, live file diffs, BM25 memory search, and pre-edit risk checks.",
        good: "Green completion through Step 6 (Accepted) or clean automatic rollback on failure.",
        when: "Streams live via SSE during every crsi-run session."
      }
    };

    let visualGuideFilter = "ALL";
    let visualGuideMaskPath = false;

    function _vgToneColors(tone) {
      if (tone === "green") return { stroke: "var(--green)", fill: "var(--green-soft)", ink: "var(--green)" };
      if (tone === "amber") return { stroke: "var(--amber)", fill: "var(--amber-soft)", ink: "var(--amber)" };
      if (tone === "purple") return { stroke: "var(--purple)", fill: "var(--purple-soft)", ink: "var(--purple)" };
      if (tone === "red") return { stroke: "var(--red)", fill: "var(--red-soft)", ink: "var(--red)" };
      return { stroke: "var(--blue)", fill: "var(--blue-soft)", ink: "var(--blue)" };
    }

    function _vgRenderDiagramSvg(sec) {
      const boxesHtml = (sec.boxes || []).map((b) => {
        const c = _vgToneColors(b.tone);
        return (
          '<rect x="' + b.x + '" y="' + b.y + '" width="' + b.w + '" height="' + b.h + '" rx="9" fill="' + c.fill + '" stroke="' + c.stroke + '" stroke-width="1.5" />' +
          '<text x="' + (b.x + 12) + '" y="' + (b.y + 21) + '" font-size="11.5" font-weight="700" fill="var(--ink)">' + escHtml(b.title) + "</text>" +
          '<text x="' + (b.x + 12) + '" y="' + (b.y + 38) + '" font-size="10" fill="var(--muted)">' + escHtml(b.sub) + "</text>"
        );
      }).join("");
      const pinsHtml = (sec.pins || []).map((p, idx) => {
        const box = (sec.boxes || [])[idx];
        const px = box ? (box.x + box.w - 16) : p.x;
        const py = box ? (box.y + 18) : p.y;
        return (
          '<g class="vg-pin-marker">' +
            '<circle cx="' + px + '" cy="' + py + '" r="10.5" fill="var(--btn-primary-bg)" stroke="var(--card)" stroke-width="2" />' +
            '<text x="' + px + '" y="' + (py + 3.8) + '" text-anchor="middle" font-size="10.5" font-weight="800" fill="var(--btn-primary-ink)">' + escHtml(String(p.n)) + "</text>" +
            "<title>" + escHtml(p.n + ". " + p.label + ": " + p.desc) + "</title>" +
          "</g>"
        );
      }).join("");
      return (
        '<svg viewBox="0 0 520 162" width="100%" height="162" role="img" aria-label="' + escHtml(sec.svgTitle) + '" style="display:block;border-radius:10px;background:var(--canvas-bg);border:1px solid var(--border);">' +
          boxesHtml + pinsHtml +
        "</svg>"
      );
    }

    function renderVisualGuide() {
      const host = document.getElementById("visual-guide-sections");
      if (!host) return;
      const items = visualGuideFilter === "ALL"
        ? VISUAL_GUIDE_SECTIONS
        : VISUAL_GUIDE_SECTIONS.filter((s) => s.id === visualGuideFilter);
      host.innerHTML = items.map((sec) => {
        const pinsList = (sec.pins || []).map((p) => (
          '<li><span class="guide-pin">' + escHtml(String(p.n)) + "</span>" +
          "<span><strong>" + escHtml(p.label) + ":</strong> " + escHtml(p.desc) + "</span></li>"
        )).join("");
        return (
          '<article class="panel guide-card" id="vg-sec-' + escHtml(sec.id) + '" data-vg-section="' + escHtml(sec.id) + '">' +
            '<h3><span>' + escHtml(sec.title) + '</span>' +
            '<button type="button" class="btn" data-vg-open-tab="' + escHtml(sec.tab) + '">Open This Tab →</button></h3>' +
            '<div class="hint">' + escHtml(sec.tagline) + "</div>" +
            '<div class="guide-svg-frame">' + _vgRenderDiagramSvg(sec) + "</div>" +
            '<ol class="guide-callout-list">' + pinsList + "</ol>" +
            '<div class="mini-card"><strong>What am I looking at?</strong> ' + escHtml(sec.what) + "</div>" +
            '<div class="guide-example-row">' +
              '<div class="mini-card guide-good"><strong>What Good Looks Like:</strong> ' + escHtml(sec.good) + "</div>" +
              '<div class="mini-card guide-warn"><strong>What Warning / Empty Means:</strong> ' + escHtml(sec.warn) + "</div>" +
            "</div>" +
            '<div class="mini-card guide-when"><strong>When It Updates:</strong> ' + escHtml(sec.when) + "</div>" +
          "</article>"
        );
      }).join("");
    }

    function openVisualGuideSection(sectionId) {
      visualGuideFilter = "ALL";
      document.querySelectorAll("[data-vg-filter]").forEach((b) => {
        const active = b.dataset.vgFilter === "ALL";
        b.classList.toggle("active", active);
        b.setAttribute("aria-pressed", active ? "true" : "false");
      });
      renderVisualGuide();
      if (typeof setMainTab === "function") setMainTab("guide");
      const target = document.getElementById("vg-sec-" + sectionId);
      if (target && typeof target.scrollIntoView === "function") {
        target.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    }

    function toggleInlineHelp(btn) {
      const key = btn.dataset.helpKey || "";
      const item = INLINE_HELP_ITEMS[key];
      if (!item) return;
      const popId = "inline-help-pop-" + key;
      const existing = document.getElementById(popId);
      if (existing) {
        existing.remove();
        btn.setAttribute("aria-expanded", "false");
        return;
      }
      const box = document.createElement("div");
      box.id = popId;
      box.className = "help-q-pop";
      box.setAttribute("role", "region");
      box.setAttribute("aria-label", item.title + " explanation");
      box.innerHTML =
        '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:4px;">' +
          '<strong>' + escHtml(item.title) + "</strong>" +
          '<button type="button" class="btn" data-vg-jump="' + escHtml(item.section) + '">Open in Visual Guide →</button>' +
        "</div>" +
        '<div><strong>Plain English:</strong> ' + escHtml(item.what) + "</div>" +
        '<div style="margin-top:4px;"><strong>What Good Looks Like:</strong> ' + escHtml(item.good) + "</div>" +
        '<div style="margin-top:4px;"><strong>When It Updates:</strong> ' + escHtml(item.when) + "</div>";
      const anchor = btn.closest("h3, .health-head, .monitor-strip, .canvas-head") || btn.parentElement;
      if (anchor && anchor.parentElement) {
        anchor.insertAdjacentElement("afterend", box);
        btn.setAttribute("aria-expanded", "true");
      }
    }

    function applyPrivacySafeHeader(state) {
      const pathEl = document.getElementById("project-path");
      const btn = document.getElementById("privacy-path-toggle");
      if (btn) {
        btn.textContent = visualGuideMaskPath ? "Show Local Path" : "Hide Local Path";
        btn.setAttribute("aria-pressed", visualGuideMaskPath ? "true" : "false");
      }
      if (!pathEl) return;
      const st = state || currentState || {};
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
      if (demoParam === "1" || demoParam === "true" || demoParam === "yes") {
        visualGuideMaskPath = true;
      } else {
        try {
          if (localStorage.getItem("crsi_mask_path") === "1") visualGuideMaskPath = true;
        } catch (_) {}
      }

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
        });
      }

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
        if (jumpBtn) { openVisualGuideSection(jumpBtn.dataset.vgJump || "overview"); return; }
        const tabBtn = ev.target.closest("button[data-vg-open-tab]");
        if (tabBtn && typeof setMainTab === "function") { setMainTab(tabBtn.dataset.vgOpenTab || "executive"); }
      });

      if (typeof renderState === "function") {
        const prevRender = renderState;
        renderState = function (st) {
          prevRender(st);
          applyPrivacySafeHeader(st);
        };
      }

      renderVisualGuide();
      applyPrivacySafeHeader(currentState);
    }

    wireVisualGuideUi();
