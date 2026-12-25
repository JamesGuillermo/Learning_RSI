    /* === CRSI Studio Software User Manual — Core Data & Master Color/Legend Decoder (v1.0.1, <=450L) === */
    const MANUAL_CHAPTERS = [
      { id: "ALL", label: "All Manual Chapters" },
      { id: "legend", label: "Master Color & Legend Key" },
      { id: "topbar", label: "Top Bar & Actions" },
      { id: "overview", label: "1. Overview & Learning" },
      { id: "scoreboard", label: "2. Verified Scoreboard & Skills" },
      { id: "proof", label: "3. Proof & Approvals" },
      { id: "codemap", label: "4. Code Map" },
      { id: "convo", label: "5. Session Notes" },
      { id: "classic", label: "6. Full Controls & Memory" }
    ];

    const MANUAL_COLOR_LEGEND = {
      pills: [
        {
          tone: "green",
          name: "Green — Verified / Healthy / Active",
          badges: ["PASS", "Live Connected", "Accepted", "Compile Ready", "Read-Only SHA-256", "Fixed", "Active"],
          meaning: "Real checks passed, live localhost stream is healthy, an edit was kept, a bug stayed fixed, or a memory met hardened compile gates."
        },
        {
          tone: "blue",
          name: "Blue — Core / In-Progress / Baseline",
          badges: ["Core Hub", "Scored", "Baseline", "Running (pulsing)"],
          meaning: "Foundational high-fan-in module, a memory with real eval outcomes, a starting baseline run, or an active pipeline node running now."
        },
        {
          tone: "amber",
          name: "Amber — Caution / Pending / Rework",
          badges: ["WARN", "PENDING", "follow-up fix", "Still open", "Monolith >500L", "Contested"],
          meaning: "Needs human attention: unfinished snapshot/worktree, follow-up rework after an accepted run, open bug signature, >500L file, or contested guardrail."
        },
        {
          tone: "red",
          name: "Red — Failure / Rollback / Cycle",
          badges: ["FAIL", "Rejected / Auto-Undone", "Needs Review", "Came back", "Circular Loop", "BLOCKED"],
          meaning: "Tests failed and edits were safely auto-undone, a memory had regressions, a bug signature recurred, or two Python modules mutually import each other."
        },
        {
          tone: "purple",
          name: "Purple — Aborted / Hardened / Estimate",
          badges: ["Aborted", "Hardened Skills", "Local Estimate"],
          meaning: "Manually aborted sandbox copy, graduated zero-scan procedural skills, or local file-size/heuristic compaction numbers (not API billing)."
        },
        {
          tone: "dashed",
          name: "Dashed Slate — Honestly Unmeasured (null)",
          badges: ["Unscored (null)", "Not Measurable Yet / not_assessable", "mcp_events_attached: false"],
          meaning: "Honest missing-data contract: never faked as 0 or pass until real provider telemetry or crsi_retrieve + crsi-run eval events exist."
        }
      ],
      visuals: [
        {
          kind: "trend_lines",
          title: "Pass vs. Rollback Trend Lines",
          where: "Overview & Learning · Chart 1",
          meaning: "Solid Green line = rolling 10-run first-try acceptance rate; Dashed Red line = rolling rollback/undone rate on a 0%–100% axis."
        },
        {
          kind: "category_bars",
          title: "Stacked Category Breakdown Bars",
          where: "Overview & Learning · Chart 4",
          meaning: "Each work-type bar (code, tests, eval, docs, mixed) stacks Green (Accepted), Red (Rejected), and Blue (Baseline) run counts."
        },
        {
          kind: "recurrence_bars",
          title: "Repeats & Status Dual Bars",
          where: "Overview & Learning · Chart 2",
          meaning: "Top Repeats bar splits Green (Stayed fixed) vs. Red (Came back); bottom Status bar splits Blue (Fixed) vs. Amber (Still open)."
        },
        {
          kind: "wilson_ref",
          title: "Scoreboard Bars & Fleet Reference Lines",
          where: "Overview & Learning · Verified Memory Scoreboard",
          meaning: "Horizontal 0–100 Wilson bars (Green Compile Ready, Blue Scored, Red Regressed) crossed by vertical Amber dashed Fleet Avg and Green dotted Fleet Median lines."
        },
        {
          kind: "codemap_arrows",
          title: "Code Map Dependency & Blast-Radius Arrows",
          where: "Code Map · Local Architecture Diagram",
          meaning: "When a module is selected: Amber arrow = Depends on (upstream imports); Green arrow = Used by (downstream blast radius)."
        },
        {
          kind: "diff_lines",
          title: "Live File Diff Line Colors",
          where: "Full Controls & Memory · Developer Details",
          meaning: "Green '+' = added lines, Red '-' = removed lines, Blue '@@' = unified diff hunk header."
        }
      ]
    };

    const MANUAL_ENTRIES_CORE = [
      {
        id: "topbar_header",
        chapter: "topbar",
        tab: "executive",
        tabLabel: "Top Bar (All Tabs)",
        targetEl: "project-title",
        title: "Workspace Header, Status Pills & Display Toggles",
        keywords: "header title live connected reconnecting offline stack pills path hide local path demo_header everyday view developer details dark light theme",
        what: "Identifies your active repository, shows whether localhost live streaming is connected, lists detected tech stacks, and switches between Everyday/Developer views, privacy masking, and Dark/Light themes.",
        read: [
          "Project Title & Stack Pills: Shows workspace folder name plus blue monospace pills for detected stacks (e.g., python, node).",
          "Connection Status Pill: Green 'Live Connected' (SSE active), Amber 'Reconnecting...' or 'Session Locked', or neutral 'Offline Mode' when opened as static HTML.",
          "Local Path & Hide Local Path (?demo_header=1): Displays the OS workspace path; click 'Hide Local Path' (or append ?demo_header=1) to mask it as './Project (privacy-safe header)' for clean screenshots.",
          "Everyday View vs. Developer Details: Everyday hides raw stdout/stderr, raw JSON payloads, live file diffs, developer event feed, and installed tools; Developer Details reveals all of them.",
          "Dark Theme / Light Theme: Switches CSS custom properties between WCAG 2.1 AA Light and Dark palettes (persisted in localStorage)."
        ],
        good: "Green 'Live Connected' pill, accurate stack pills, and 'Hide Local Path' toggled on before taking shareable screenshots.",
        warn: "Amber 'Reconnecting...' means the local crsi-ui server stopped; 'Session Locked' means reopen the tokenized URL printed by crsi-ui.",
        controls: "Everyday View / Developer Details toggle, Hide Local Path toggle (persisted in crsi_mask_path), Dark/Light Theme toggle (persisted in crsi_theme).",
        when: "Updates immediately via localhost SSE (/api/stream) or on offline file load. Backed by live status probe and localStorage."
      },
      {
        id: "topbar_actions",
        chapter: "topbar",
        tab: "executive",
        tabLabel: "Top Bar (All Tabs)",
        targetEl: "action-bar",
        title: "Global Action Bar, Offline Dropzone & Pending Copy Banner",
        keywords: "run safety check copy plan first prompt export safe lessons load local file json csv dropzone offline viewer safe sandbox copy pending restore banner",
        what: "Provides one-click project actions across every tab, lets you drop local JSON/CSV files when viewing offline, and warns you whenever an active snapshot is waiting to be finished or restored.",
        read: [
          "▶ Run Safety Check: Executes your project's configured eval command live on localhost and posts pass/fail status in the toast region.",
          "📋 Copy Plan-First Prompt: Copies the project-aware Stage-1 Plan-First / Stage-2 Verify prompt to your clipboard.",
          "🌍 Export Safe Lessons: Downloads COMMUNITY_LESSONS.md with personal emails, user home paths, and Drive URLs scrubbed out.",
          "📂 Load Local File (JSON / CSV) & Offline Dropzone: Opens sim_ledger.json or exported CSV 100% locally in the browser with zero uploads.",
          "Amber 'Safe Sandbox Copy Pending' Banner: Appears whenever a snapshot is active, showing target files, baseline score, and a red '↩ Restore Safe Copy' abort button."
        ],
        good: "No pending banner when idle; green toast confirmation after Run Safety Check or Export Safe Lessons.",
        warn: "Amber Pending banner means a snapshot is still open — either finish with crsi-run evaluate or click Restore Safe Copy before starting new edits.",
        controls: "Run Safety Check (live-only), Copy Plan-First Prompt, Export Safe Lessons, Load Local File picker + drag-and-drop dropzone, Restore Safe Copy button.",
        when: "Runs on click; Pending Banner updates live via SSE from .crsi_snapshot.json / worktree state."
      },
      {
        id: "health_card",
        chapter: "overview",
        tab: "executive",
        tabLabel: "1. Overview & Learning",
        targetEl: "exec-health-card",
        title: "Quick Workspace Health Check (5-Line Health Card)",
        keywords: "health card verdict mode checks blocking failures pass fail ready idle pending offline fast safety check --fast-only --card",
        what: "A compact 5-line readout answering whether your repo currently compiles cleanly, passes privacy checks, and has zero half-finished sandboxes.",
        read: [
          "Status Badge: Green PASS / READY / IDLE = healthy; Amber PENDING = active snapshot or worktree; Red FAIL = fast safety check failed; Slate OFFLINE = static viewer mode.",
          "Line 1 — VERDICT: Overall status plus total logged runs and code-only acceptance rate (or live passed/total checks and score).",
          "Line 2 — Mode: 'derived-instant' on initial <10ms page load, switching to 'fast-only' when you run live Tier-1 checks.",
          "Line 3 — Checks / Summary: Verified HEAD SHA status, eval_suite presence, repeat rejections, or live fast-check summary.",
          "Lines 4–5 — Blocking & Failures: Lists any blocking gate (e.g., pending sandbox, timeout, hygiene) and post-hoc fix or failure details."
        ],
        good: "Green PASS badge, 'Blocking: none', and 'Failures: none' (or 0 post-hoc regressions) after clicking ⚡ Run Fast Safety Check.",
        warn: "Amber PENDING means finish or abort the open snapshot/worktree; Red FAIL means inspect the Failures line before committing.",
        controls: "⚡ Run Fast Safety Check button (POST /api/actions/health-card -> runs eval_suite/eval.py --fast-only --card) and inline ? explainer.",
        when: "Instant derived summary loads on open; live fast check updates on button click. Reads git HEAD status, sim_ledger.json, and eval_suite/eval.py."
      },
      {
        id: "live_monitor",
        chapter: "overview",
        tab: "executive",
        tabLabel: "1. Overview & Learning",
        targetEl: "exec-monitor-strip",
        title: "Live Learning Monitor Honesty Notice",
        keywords: "honesty notice early dev signal descriptive only evidence_tier dev_signal null not_assessable export live monitor json",
        what: "Sets the statistical boundary for Tab 1: Overview charts are descriptive developer signals, not controlled A/B proof, and missing telemetry is never fabricated.",
        read: [
          "Amber Signal Pill ('Early Dev Signal — Descriptive Only'): Clarifies these rolling trends track your live project trajectory rather than blinded paired trials.",
          "Tier Pill (evidence_tier: dev_signal): Machine-readable evidence tier exported into JSON reports.",
          "Null Telemetry Contract: Unmeasured values (such as real provider API tokens or USD cost) stay explicitly null (not_assessable), never 0 or fake pass.",
          "⬇ Export Live Monitor JSON: Downloads the full crsi.live_learning_monitor.v1 payload (works both live and in Offline Viewer)."
        ],
        good: "Amber dev_signal strip clearly visible, keeping descriptive monitoring separate from Proof & Approvals paired scorecards.",
        warn: "Never cite Tab 1 dev_signal charts as causal A/B proof — use Tab 2 (Proof & Approvals) with matched observer logs for statistical claims.",
        controls: "⬇ Export Live Monitor JSON button (/api/export/learning-monitor.json or local blob) and inline ? explainer.",
        when: "Recomputed from sim_ledger.json, crsi_rules.jsonl, ~/.crsi/gists.jsonl, and .crsi_local/ on every dashboard refresh."
      },
      {
        id: "overview_kpis",
        chapter: "overview",
        tab: "executive",
        tabLabel: "1. Overview & Learning",
        targetEl: "exec-kpi-grid",
        title: "The 4 Top Learning KPI Cards",
        keywords: "kpi got it right first try mistakes stayed fixed follow-up fix rate rework post_hoc_rework_rate local memory shortcut estimate compaction token cost null not_assessable delta pp",
        what: "Four headline cards tracking first-try quality, bug non-recurrence, post-hoc rework, and local brief compaction while keeping unmeasured API billing honestly null.",
        read: [
          "1. Got It Right on the First Try (Green): Recent window passed/total ratio, subline compares Earlier runs, Δ pp change, and Code-only acceptance ratio.",
          "2. Mistakes Stayed Fixed (Blue): Zero-recurrence ratio across distinct failure signatures; subline breaks down Still open, Fixed, and Came back counts.",
          "3. Follow-Up Fix Rate / Rework (Amber): Lower is better — post_hoc_rework_rate (accepted runs later needing a follow-up fix) plus 'Avoided repeating rejected ideas' aligned with Proof & Approvals.",
          "4. Local Memory Shortcut / Estimate (Purple): Local file-size compaction % (short brief vs. full ledger at ~4 chars/token heuristic) paired with the dashed 'Real API Token & Cost Savings: Not Measured — null (not_assessable)' pill."
        ],
        good: "Rising First-Try %, high Mistakes Stayed Fixed %, low Follow-Up Fix Rate, and dashed null pill confirming zero fake billing estimates.",
        warn: "Negative Δ pp, rising Came back / Still open counts, or climbing Follow-Up Fix Rate — inspect Chart 2 and Recent Runs below.",
        controls: "Read-only live KPI cards with hover tooltips explaining exact technical field names.",
        when: "Updates automatically after every crsi-run evaluate / worktree evaluate from sim_ledger.json."
      },
      {
        id: "chart_first_try",
        chapter: "overview",
        tab: "executive",
        tabLabel: "1. Overview & Learning",
        targetEl: "exec-chart-first-try-panel",
        title: "Chart 1 — Pass vs. Rollback Trend (10-Run Moving Window)",
        keywords: "chart trend rolling 10-run window pass rollback solid green line dashed red line hover dots y-axis",
        what: "Inline SVG line chart plotting your rolling 10-run first-try acceptance rate alongside your rolling rollback rate over time.",
        read: [
          "Solid Green Line + Hover Dots: Rolling N-run 'Passed 1st Try' rate; hover any dot to see the exact SIM ID and raw fraction.",
          "Dashed Red Line: Rolling N-run 'Undone / Rollback' rate (Rejected entries safely reverted by CRSI).",
          "Y-Axis (100% / 50% / 0%): Fixed percentage scale with dashed guide lines so trends are never visually exaggerated."
        ],
        good: "Solid green line climbing and holding near 80%–100% while the dashed red rollback line drops toward 0%.",
        warn: "Green line dipping while dashed red line spikes — indicates repeated regressions or an underspecified plan/evaluator.",
        controls: "Hover tooltips on each run point + inline ? explainer.",
        when: "Re-plotted automatically from sim_ledger.json chronological entries on each run."
      },
      {
        id: "chart_recurrence",
        chapter: "overview",
        tab: "executive",
        tabLabel: "1. Overview & Learning",
        targetEl: "exec-chart-recurrence-panel",
        title: "Chart 2 — Did Past Mistakes Come Back?",
        keywords: "chart recurrence repeats status stayed fixed came back fixed still open bug signature pattern",
        what: "Visualizes whether previously seen failure signatures stayed permanently fixed or came back in later runs, plus a scrollable list of individual bug patterns.",
        read: [
          "Top 'Repeats' Bar: Green segment = bug signatures that Stayed fixed (0 repeats after first seen); Red segment = signatures that Came back.",
          "Bottom 'Status' Bar: Blue segment = signatures currently Fixed (resolved by a later passing run); Amber segment = Still open.",
          "Bug-Signature Rows: Each row shows signature code, first-seen -> resolving SIM ID, and a status pill (Green 'Fixed', Amber 'Still open', or Red when recurred) with 'N repeats'."
        ],
        good: "Mostly Green 'Stayed fixed' and Blue 'Fixed' bars with 0 repeats on resolved signatures.",
        warn: "Red 'Came back' bars or Amber 'Still open' signatures — promote a Do/Avoid Guardrail so future sessions do not repeat the mistake.",
        controls: "Scrollable bug-pattern list + inline ? explainer.",
        when: "Computed from failure_signatures recorded on sim_ledger.json entries."
      },
      {
        id: "chart_rework_avoid",
        chapter: "overview",
        tab: "executive",
        tabLabel: "1. Overview & Learning",
        targetEl: "exec-chart-rework-avoid-panel",
        title: "Chart 3 — Avoided Repeat Mistakes vs. Follow-Up Fixes",
        keywords: "chart avoided repeats follow-up fixes recent rollbacks local estimate only horizontal bars rework",
        what: "Three horizontal percentage bars comparing how often CRSI avoided repeating rejected ideas against post-hoc follow-up fixes and recent rollbacks.",
        read: [
          "Green Bar — Avoided Repeats: Share of prior rejected problem approaches that were not blindly repeated (higher is better).",
          "Amber Bar — Follow-Up Fixes: Share of accepted changes that required another fix shortly afterward (lower is better).",
          "Red Bar — Recent Rollbacks: Rollback rate in the recent window (lower is better).",
          "Dashed 'Local Estimate Only' Box: Reminds you that local ledger/brief ratios do not measure real provider API tokens or dollars."
        ],
        good: "Long Green Avoided Repeats bar with very short Amber Follow-Up Fixes and Red Recent Rollbacks bars.",
        warn: "Growing Amber or Red bars signal rushed edits or incomplete test coverage — tighten plans and run crsi-sim advise first.",
        controls: "Inline ? explainer; metrics strictly match Tab 2 (Proof & Approvals).",
        when: "Updated automatically from sim_ledger.json aligned_ledger_metrics."
      },
      {
        id: "chart_attribution",
        chapter: "overview",
        tab: "executive",
        tabLabel: "1. Overview & Learning",
        targetEl: "exec-chart-attribution-panel",
        title: "Chart 4 — What the System Remembers & Category Breakdown",
        keywords: "what the system remembers inventory only no causal claim active guardrails shared across projects pending contested short takeaways lookups category breakdown code tests eval docs mixed",
        what: "Shows a strict inventory of active memory items (without claiming they caused pass rates) above a stacked bar chart of runs grouped by work type.",
        read: [
          "Amber Observational Caveat: Explicitly marks memory counts as 'observational_only_no_causal_attribution'.",
          "5 Inventory Pills: Green Active Guardrails, Blue Shared Across Projects, Amber Pending/Contested, Neutral Short Takeaways, and Dashed Slate Lookups (status & risk-check events).",
          "Stacked Category Breakdown Bars: One row per work type (code, tests, eval, docs, mixed) stacking Green (Accepted), Red (Rejected), and Blue (Baseline) plus total count and acceptance %."
        ],
        good: "Balanced test/code acceptance rates and active guardrails/lookups showing the system is actually consulted before edits.",
        warn: "Low code-only acceptance masked by high docs acceptance, or Lookups showing not_collected — ensure crsi_orient / crsi_retrieve are called.",
        controls: "Inline ? explainer.",
        when: "Aggregated live from sim_ledger.json, crsi_rules.jsonl, ~/.crsi/gists.jsonl, and .crsi_local/ retrieval logs."
      },
      {
        id: "memory_scoreboard",
        chapter: "scoreboard",
        tab: "executive",
        tabLabel: "1. Overview & Learning",
        targetEl: "exec-memory-scoreboard-panel",
        title: "Verified Memory Scoreboard (Code-Only Outcomes)",
        keywords: "verified memory scoreboard code-only outcomes wilson lower-bound mcp_events_attached sha-256 chain fleet avg median scored unscored null compile ready needs review",
        what: "Scores every retrieved memory from 0–100 using a conservative Wilson lower-bound computed strictly by Python code from real crsi-run test outcomes — zero AI self-grading.",
        read: [
          "Header Badges: 'mcp_events_attached: true' (Green) confirms crsi_retrieve MCP traces linked to real evals (Dashed Slate 'false' until first linked run); 'SHA-256 Chain OK (N eval event(s))' verifies tamper-evident log integrity (Red if broken).",
          "4 Scoreboard KPIs: Fleet Avg (Green) and Fleet Median (Blue) exclude Unscored (null) items; Scored vs. Unscored (Amber) shows coverage; Hardened Skills (Purple) counts graduated & ready tools.",
          "Wilson 0–100 Bar Chart: Top scored memories with Green (Compile Ready), Blue (Scored), or Red (Regressed) bars, crossed by vertical Amber dashed Fleet Avg and Green dotted Fleet Median lines.",
          "6 Table Columns: ID, Memory summary, Code-Verified Score (0–100 or Unscored null), n (verified uses), Status pill (Compile Ready / Scored / Needs Review / Unscored), and Compile Ready? (Yes/No)."
        ],
        good: "Green mcp_events_attached: true, SHA-256 Chain OK with rising eval events, and scored memories climbing toward >= 85.0 with n >= 3.",
        warn: "All Unscored (null) with mcp_events_attached: false means call crsi_retrieve via crsi-mcp before crsi-run; Red 'Needs Review' or 'SHA-256 Chain Error' requires auditing regressions or log tampering.",
        controls: "Status filter dropdown (All / Scored / Unscored / Compile Ready), ID/summary search box, and inline ? explainer.",
        when: "Starts Unscored (null). Updates automatically whenever crsi_retrieve logs .crsi_local/retrieval_trace.jsonl followed by crsi-run evaluate / worktree evaluate writing .crsi_local/memory_outcomes.jsonl."
      },
      {
        id: "hardened_skills",
        chapter: "scoreboard",
        tab: "executive",
        tabLabel: "1. Overview & Learning",
        targetEl: "exec-hardened-skills-list",
        title: "Hardened Procedural Skills (0-Scan Tools)",
        keywords: "hardened procedural skills 0-scan tools read-only sha-256 scope project global graduation 3 wins 85.0 0 regressions skill_registry",
        what: "Displays proven workflows that graduated from scored memories into immutable, SHA-256-verified reusable skills so future runs execute them without re-scanning old history.",
        read: [
          "Skill ID & Version: Unique identifier and semantic version of each hardened skill.",
          "Read-Only SHA-256 Pill (Green): Confirms the skill payload is hash-locked against silent drift ('Unlocked' if unsealed).",
          "Scope Pill (Blue): Shows whether the skill applies to 'project' or 'global' scope.",
          "Graduation Rule: Requires >= 3 verified wins, Wilson score >= 85.0, and 0 regressions before hardening via skill_registry.harden_skill."
        ],
        good: "Green Read-Only SHA-256 badge with >= 3 accepted SIM references and zero regressions.",
        warn: "Empty list is normal until a Compile Ready candidate reaches >= 3 wins and >= 85.0 score and is explicitly hardened.",
        controls: "Inline ? explainer on the Hardened Procedural Skills heading.",
        when: "Loads from local/global skill_registry manifests on every dashboard refresh."
      },
      {
        id: "story_table",
        chapter: "overview",
        tab: "executive",
        tabLabel: "1. Overview & Learning",
        targetEl: "exec-story-panel",
        title: "Recent Runs at a Glance (1-Line Story Table)",
        keywords: "recent runs at a glance story table export metrics csv model outcome work type follow-up fix score change plain-english summary",
        what: "A filterable, human-readable timeline summarizing every logged CRSI run in one scannable row with work type, outcome, score shift, and follow-up flags.",
        read: [
          "Run ID & Work Type: Chronological SIM-#### ID and inferred category (code, tests, eval, docs, mixed).",
          "Outcome Pill: Green Accepted (kept), Red Rejected (auto-undone), or Blue Baseline.",
          "Model & Topic / Problem ID: AI model name plus problem ID; an Amber 'follow-up fix' badge marks an accepted run that later needed rework.",
          "Score Change & Plain-English Summary: Shows baseline -> candidate score (0.00 -> 1.00) and the concise rationale/observed summary."
        ],
        good: "Steady stream of Green Accepted runs with clean score transitions (e.g., 1.00 -> 1.00 or upward jumps) and few Amber follow-up fix badges.",
        warn: "Clusters of Red Rejected runs or repeated Amber follow-up fix badges on the same Problem ID — pause and tighten specs or guardrails.",
        controls: "Model dropdown, Outcome dropdown, Work Type dropdown, instant keyword search, ⬇ Export Metrics CSV button, and inline ? explainer.",
        when: "Updates live after every crsi-run evaluate / worktree evaluate from sim_ledger.json."
      },
      {
        id: "active_guardrails",
        chapter: "overview",
        tab: "executive",
        tabLabel: "1. Overview & Learning",
        targetEl: "exec-rules-panel",
        title: "Active Do / Avoid Guardrails (crsi_rules.jsonl)",
        keywords: "active do avoid guardrails crsi_rules.jsonl priority salience scope this project all projects candidate contested exceptions when why",
        what: "Shows the structured conditional rules that steer AI agents before they edit files — ranked by status and salience priority so critical lessons stay top-of-mind.",
        read: [
          "Active Count Pill: Total non-archived guardrails active in this workspace plus approved global rules.",
          "Scope & Priority Badges: 'This Project' vs. 'All Projects' scope pill plus Priority (salience/decay score) and exception count when applicable.",
          "Status Pills: Green Active, Blue/Slate Candidate, or Amber Contested (needs review due to conflicting outcomes).",
          "4 Structured Fields: When (trigger condition), Do (verified safe action), Avoid (anti-pattern), and Why (evidence rationale)."
        ],
        good: "Concise, evidence-backed Green Active rules with high Priority and clear When/Do/Avoid phrasing.",
        warn: "Amber Contested rules or stale Candidates — resolve or supersede them in Tab 2 (Proof & Approvals -> Data & Privacy Controls).",
        controls: "Scrollable guardrail list + inline ? explainer.",
        when: "Reads .crsi_rules.jsonl / crsi_rules.jsonl and ~/.crsi/global_rules.jsonl whenever rules are proposed, approved, or updated."
      },
      {
        id: "short_takeaways",
        chapter: "overview",
        tab: "executive",
        tabLabel: "1. Overview & Learning",
        targetEl: "exec-gists-panel",
        title: "Short Takeaways (Gists)",
        keywords: "short takeaways gists confidence grounded note verified working idea needs answer open questions only seen recurrence concept tags csv md export",
        what: "Stores bite-sized (<=400 char) mental models, principles, preferences, and open questions distilled across chats so knowledge compounds without dumping raw transcripts.",
        read: [
          "Type & Confidence Badges: Kind pill (mental_model, principle, preference, decision) and epistemic confidence (Grounded Note, Verified, Working Idea, Needs Answer).",
          "Recurrence Counter ('seen N×'): Tracks how many times a takeaway was reinforced across sessions.",
          "Amber 'Open Question' Box: Highlights unresolved design or investigation questions when present.",
          "Concept Tags: Searchable monospace tags linking related takeaways across projects."
        ],
        good: "Compact, abstract takeaways with clear tags, rising 'seen N×' counts on core principles, and zero private paths.",
        warn: "Accumulating 'Needs Answer' items or stale Open Questions — tick 'Open Questions Only' to review and resolve them.",
        controls: "Search box, Type dropdown, Confidence dropdown, 'Open Questions Only' checkbox, ⬇ CSV & ⬇ MD export buttons, and inline ? explainer.",
        when: "Updates whenever crsi-sim gist add / revise / reinforce writes to ~/.crsi/gists.jsonl."
      }
    ];
