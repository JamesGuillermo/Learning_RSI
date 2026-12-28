    /* === CRSI Studio Software User Manual — Tabs 2-5 Data & Inline ? Explainers (v1.0.1, <=450L) === */
    const MANUAL_ENTRIES_EXTRA = [
      {
        id: "living_skills",
        chapter: "overview",
        tab: "exec",
        tabLabel: "1. Overview & Learning",
        targetEl: "exec-skills-dashboard-panel",
        title: "Living Skills, Compile Queue, External Router & User Taste (Plan 13)",
        keywords: "living skills tier-1 workflow tier-2 hardened python act-r wilson lifecycle dormant reactivated quarantined compile queue external router user taste handoff plan 13",
        what: "Live console for 2-tier procedural skills, ACT-R/Wilson lifecycle states, compile queue, reference-only external SKILL.md pointers, and compact <=200-token user taste.",
        read: [
          "4 KPI Cards: 2-Tier Skills (T1 workflows / T2 hardened Python), Lifecycle States (active / dormant / quarantined), Compile Queue, and External Router count.",
          "Filterable Skills Table: Filter by All, Workflow, Hardened, Active, Dormant, Quarantined, or External; inspect ACT-R B_i, Wilson score, and plain-English why_state."
        ],
        good: "Active verified skills, 0 quarantined regressions, and compact <=200-token user taste.",
        warn: "Quarantined skills indicate a verified regression or SHA-256 mismatch; failed queue items show the exact unittest error.",
        controls: "Tier/state filter pills, search box, Refresh button, and inline ? explainer.",
        when: "Updates automatically after crsi-run evaluate or crsi-sim skill compile/harden/lifecycle."
      },
      {
        id: "proof_approvals",
        chapter: "proof",
        tab: "proof",
        tabLabel: "2. Proof & Approvals",
        targetEl: "proof-scorecard-panel",
        title: "1. Verified Scorecard (Honest Proof Summary)",
        keywords: "verified scorecard evidence strength not enough paired data ready for statistical proof observer jsonl anti-survivorship counted runs timed-out excluded unmatched pairs group arms pairwise p-value confidence range",
        what: "Auditable benchmark proof card separating early dev signals from statistically paired evidence, with anti-survivorship accounting so timed-out or failed runs can never be hidden.",
        read: [
          "Evidence Pills: Evidence Strength pill, label pill, and Amber 'Not Enough Paired Data for Final Proof' vs. Green 'Ready for Statistical Proof' suppression badge.",
          "4 Anti-Survivorship KPIs: Counted Runs (Blue), Timed-Out Runs (Amber — counted as failed, never dropped), Excluded Runs (Red), and Unmatched Pairs.",
          "Group (Arm) Table: Compares arms across Verified Solve, No Repeat Mistakes, Unfixed Breakage, Timed Out, Excluded, Real API Tok/USD (null when unmeasured), Est. Tokens, and Cost per Solved Task.",
          "Pairwise Comparison Table & Saved Lessons Summary: Shows matched pairs, Avg. Difference, Wins/Ties/Losses, p-Value, 95% Confidence Range, plus current ledger summary."
        ],
        good: "0 timeouts/exclusions, matched paired arms, Green Ready for Statistical Proof badge, and clean JSON/CSV/MD audit exports.",
        warn: "Amber 'Not Enough Paired Data' means do not claim statistical superiority yet; high Timed-Out or Excluded counts signal harness instability.",
        controls: "Optional observer .jsonl path input, Load Scorecard button, ⬇ JSON / ⬇ CSV / ⬇ MD export buttons, and inline ? explainer.",
        when: "Ledger summary updates every run; paired tables populate from local observer .jsonl logs via /api/proof/scorecard."
      },
      {
        id: "approval_queue",
        chapter: "proof",
        tab: "proof",
        tabLabel: "2. Proof & Approvals",
        targetEl: "proof-approval-panel",
        title: "2. Pending Cross-Project Lessons (Human Approval Queue)",
        keywords: "pending cross-project lessons approval queue approve reject review note global_verified unverified notes advisory only firewall",
        what: "A human-in-the-loop governance firewall ensuring project-level rules never leak into shared cross-project global memory without your explicit Approve/Reject decision.",
        read: [
          "Pending Rule Cards: Display rule ID, scope transition (This Project Only -> Shared Across Projects), provenance gate badges, and When/Do/Avoid text.",
          "Review Note Input + Approve / Reject Buttons: Record why you promoted or blocked a rule; Approve is enabled only when required provenance gates pass.",
          "Shared Across Projects (global_verified): Left list shows canonical rules currently shared across all your local CRSI repositories.",
          "Unverified Notes (Advisory Only): Right list shows quarantined lessons.jsonl notes explicitly tagged advisory-only and never auto-promoted."
        ],
        good: "0 stale pending items, every global_verified rule backed by verified SIM refs and an audit note.",
        warn: "Disabled Approve button means provenance/evidence gates are not yet met; never force-share unverified notes.",
        controls: "↻ Refresh Queue button, per-rule Review Note input, Approve & Reject buttons (CSRF-protected POST), and inline ? explainer.",
        when: "Updates whenever crsi-sim rules propose creates a global candidate or you click Approve/Reject. Stored in crsi_rules.jsonl and ~/.crsi/global_rules.jsonl."
      },
      {
        id: "data_ownership",
        chapter: "proof",
        tab: "proof",
        tabLabel: "2. Proof & Approvals",
        targetEl: "proof-ownership-panel",
        title: "3. Your Data & Privacy Controls (Inspect, Export, Replace, Delete)",
        keywords: "your data privacy controls ownership this project only shared across projects local_rules global_rules gists conversations inspect export replace supersede delete archive retract",
        what: "Full local data ownership console letting you inspect raw JSON, export backups, replace outdated items cleanly, or archive/delete/retract any saved memory record.",
        read: [
          "Scope Toggle: Switch between 'This Project Only' (project_private) and 'Shared Across Projects' (global_verified).",
          "Store Selector: Filter across All Stores, local_rules, global_rules, gists (Short Takeaways), and conversations (Session Notes).",
          "Row Actions: Inspect (opens safe JSON preview box), Export Copy (JSON), Replace (Supersede) outdated rule/takeaway, or Delete / Archive / Retract."
        ],
        good: "Clean, auditable records with outdated rules superseded rather than left conflicting, and easy one-click JSON backups.",
        warn: "Amber caveat banner explains any scope/store limitation (for example, offline viewer mode requires running crsi-ui locally for mutations).",
        controls: "Scope toggle, Store dropdown, ↻ Refresh, ⬇ Export Copy (JSON), per-record Inspect / Replace / Delete buttons, and inline ? explainer.",
        when: "Queries live local stores via /api/proof/ownership; edits apply atomically to crsi_rules.jsonl, ~/.crsi/global_rules.jsonl, ~/.crsi/gists.jsonl, or ~/.crsi/conversations.jsonl."
      },
      {
        id: "code_map",
        chapter: "codemap",
        tab: "arch",
        tabLabel: "3. Code Map",
        targetEl: "tab-pane-arch",
        title: "Zero-Token Code Map Header, 4 AST KPIs & Circular Alert",
        keywords: "code map ast scanned modules internal edges circular pairs live scan speed refresh export svg html active plan badge",
        what: "Parses Python source files directly via local AST in milliseconds (zero LLM tokens) to measure repo size, import density, and circular-dependency health.",
        read: [
          "Active Plan Badge: Shows the currently active plan and phase from docs/plans/ACTIVE_PLAN.json.",
          "4 AST KPIs: Scanned Modules (Blue — Python file count), Internal Edges (Green — direct internal imports), Circular Pairs (Amber — direct mutual cycles), and Live Scan Speed (Purple — ms).",
          "Circular Import Warning Banner: Appears automatically whenever mutual import cycles exist, listing the exact pairs to break."
        ],
        good: "0 Circular Pairs, fast (<150ms) local AST scan, and Active Plan badge synced to your current milestone.",
        warn: "Circular Pairs > 0 or Amber warning banner — inspect the Red/Dashed boxes in the Architecture Diagram below before adding new imports.",
        controls: "↻ Refresh Live Scan, ⬇ Export SVG, ⬇ Export HTML buttons, and inline ? explainer.",
        when: "Scans live files directly from disk whenever you open Code Map or click Refresh Live Scan (works on unpushed local branches)."
      },
      {
        id: "arch_plan_map",
        chapter: "codemap",
        tab: "arch",
        tabLabel: "3. Code Map",
        targetEl: "arch-plan-map-section",
        title: "1. Plan Progress Map (Roadmap Dependency Graph)",
        keywords: "plan progress map roadmap green done amber active next slate queued blocked dashed horizon-2 dependency arrows active_plan",
        what: "Auto-synced visual roadmap showing completed, active, queued, and Horizon-2 locked engineering plans along with their prerequisite arrows.",
        read: [
          "Green Box = Done: Plan completed and verified in the backlog.",
          "Amber Box = Active / Next: Currently in progress or next scheduled milestone.",
          "Slate Box = Queued / Blocked: Waiting on upstream prerequisite plans.",
          "Dashed Border = Horizon-2 Locked: Deferred until core prerequisites finish.",
          "Arrow (A ──▶ B): Plan B depends on Plan A finishing first."
        ],
        good: "Clean left-to-right progression of Green completed plans leading into a single clearly marked Amber active milestone.",
        warn: "Starting a Dashed Horizon-2 or Slate Blocked plan before its Green upstream dependencies are complete.",
        controls: "Horizontally scrollable SVG roadmap + inline ? explainer.",
        when: "Auto-synced live from docs/plans/ACTIVE_PLAN.json and docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md via /api/arch."
      },
      {
        id: "arch_diagram",
        chapter: "codemap",
        tab: "arch",
        tabLabel: "3. Code Map",
        targetEl: "arch-diagram-section",
        title: "2. Local Architecture Diagram (GitDiagram-Style)",
        keywords: "local architecture diagram leaf safe core hub monolith 500l circular arrows toggle clear selection amber arrow depends on green arrow used by blast radius",
        what: "Interactive module dependency map grouping files into subsystems with 4-color Pareto health borders and click-to-highlight blast radius arrows.",
        read: [
          "Green Box = Leaf / Safe: Clean boundary with low blast radius.",
          "Blue Box = Core Hub: High fan-in/fan-out central module — test thoroughly when editing.",
          "Amber Box = Monolith (>500L): File exceeding 500 lines and candidate for modular extraction.",
          "Red / Dashed Box = Circular: Part of a mutual import pair.",
          "Selection Arrows: Click any box to highlight Amber arrows (Depends on — upstream) and Green arrows (Used by — downstream blast radius)."
        ],
        good: "Mostly Green Leaf/Safe modules around tidy Blue Core Hubs, zero Red Circular boxes, and minimal Amber >500L monoliths.",
        warn: "Red Circular pairs or unexpected Green blast-radius fan-out when clicking a file you are about to modify.",
        controls: "Arrows toggle (All Dimmed / Selected Only), Clear Selection button, click-any-box selection, and inline ? explainer.",
        when: "Rendered live from local Python AST scan (/api/arch)."
      },
      {
        id: "arch_inspector",
        chapter: "codemap",
        tab: "arch",
        tabLabel: "3. Code Map",
        targetEl: "arch-inspector-section",
        title: "3 & 4. Module Inspector, Coupling Hotspots & Filterable Cards",
        keywords: "module inspector blast radius coupling hotspots interactive module cards filter pareto role fan-in fan-out",
        what: "Drills into any selected file's exact imports, reverse dependents (blast radius), top coupling hotspots across the repo, and searchable Pareto subsystem cards.",
        read: [
          "Module Inspector: Shows selected module path, line count, Pareto role badge, upstream 'Depends on' list, and downstream 'Used by (blast radius)' list.",
          "Coupling Hotspots: Summarizes scanned file/line totals, highest fan-in hubs, monolith candidates, and any circular pairs.",
          "Interactive Module Cards: Grouped into 4 Pareto subsystems; click any card to focus it in the diagram and inspector."
        ],
        good: "Checking Module Inspector before editing a Core Hub so you know which sibling tests and callers must be verified.",
        warn: "Editing a high fan-in hotspot without checking its downstream 'Used by' list.",
        controls: "Module name/role search input, Pareto Role dropdown (All / Circular / Monolith / Core Hub / Leaf / Safe), clickable module cards.",
        when: "Synced immediately with /api/arch live AST scan."
      },
      {
        id: "session_notes",
        chapter: "convo",
        tab: "convo",
        tabLabel: "4. Session Notes",
        targetEl: "convo-journal-panel",
        title: "Session Notes (Layer C Human Conversation Journal)",
        keywords: "session notes layer c logged turns thinking effort split 5w1h coverage linked sim gist project all projects md csv what insight facts 80/20 pareto",
        what: "A structured, human-readable memory of why design decisions were made — searchable on demand without auto-dumping raw chat transcripts into AI context.",
        read: [
          "4 Top KPIs: Logged Turns (Blue), Thinking Effort Split (Purple — high/medium/low), 5W1H Coverage % (Green), and Linked to SIM / Gist count (Amber).",
          "Scope Toggle & Exports: Switch between 'This Project Only' and 'All Projects', or export CONVERSATION_LOG.md / CSV.",
          "Turn Card Anatomy: Every card breaks down What? (prompt intent), Insight (core realization), Facts (concrete verified facts), 80/20 Pareto (highest-leverage takeaway), and 5W1H metadata + tags."
        ],
        good: "High 5W1H coverage, crisp 80/20 Pareto takeaways linked to SIM IDs/Gists, and fast keyword filtering.",
        warn: "0 logged turns when you want cross-session recall — log substantive turns via crsi-sim convo add --sync-md or MCP crsi_log_turn.",
        controls: "This Project Only / All Projects toggle, ⬇ MD & ⬇ CSV export buttons, search box, Thinking Effort dropdown, and inline ? explainer.",
        when: "Updates whenever crsi-sim convo add or crsi_log_turn writes to ~/.crsi/conversations.jsonl."
      },
      {
        id: "classic_pipeline",
        chapter: "classic",
        tab: "classic",
        tabLabel: "5. Full Controls & Memory",
        targetEl: "pipeline-heading",
        title: "Step-by-Step Safety Loop (6-Node Live Pipeline)",
        keywords: "step-by-step safety loop 6-node pipeline read saved lessons check past fails save sandbox copy live edit diff run safety check keep auto-undo idle running ok accepted warn rejected error aborted",
        what: "A ComfyUI-style 6-node live diagram tracing every stage of the CRSI airbag from reading prior lessons through snapshot, edit, evaluation, and keep/auto-undo.",
        read: [
          "The 6 Nodes: 1. Read Saved Lessons -> 2. Check Past Fails -> 3. Save Sandbox Copy -> 4. Make Focused Edit / Live Diff -> 5. Run Safety Check -> 6. Keep or Auto-Undo.",
          "Live Border & Badge Colors: Slate idle (waiting), Pulsing Blue running (active now), Green ok/accepted (verified pass), Amber warn (caution/pending), Red rejected/error (failed & auto-undone), Purple aborted (manual restore).",
          "Click or Keyboard-Select (Enter/Space) any node to load its full payload in the Step Inspector below."
        ],
        good: "Green borders flowing cleanly from Node 1 through Node 6 (accepted).",
        warn: "Amber warn on Node 2 (duplicate rejected idea) or Node 3 (pending sandbox), or Red rejected on Node 5/6 (edit safely reverted).",
        controls: "Clickable & keyboard-focusable nodes (1–6) + inline ? explainer.",
        when: "Streams live via SSE from .crsi_local/telemetry.jsonl during every crsi-run snapshot / worktree cycle."
      },
      {
        id: "classic_kpis_inspector",
        chapter: "classic",
        tab: "classic",
        tabLabel: "5. Full Controls & Memory",
        targetEl: "kpi-score",
        title: "4 Classic KPIs, Step Inspector & Safety Score Over Time",
        keywords: "latest check score kept passed auto-undone failed total logged runs step inspector safety score over time svg dots eval command",
        what: "Summarizes overall verification score and outcome totals alongside a clickable Step Inspector and chronological 0.0–1.0 Safety Score trajectory chart.",
        read: [
          "4 Classic KPIs: Latest Check Score (Blue, 0.0–1.0), Kept / Passed (Green), Auto-Undone / Failed (Red), and Total Logged Runs.",
          "Step Inspector: Explains the currently selected pipeline node, shows live file diffs (Node 4), manual-recovery warnings if any, and stdout/stderr + raw JSON in Developer Details mode.",
          "Safety Score Over Time SVG: Plots every scored run (0.0 to 1.0) with Green (Accepted), Red (Rejected), and Blue (Baseline) hoverable dots, plus the active eval command pill."
        ],
        good: "Latest Check Score at 1.000, climbing/stable Green dots, and clear evaluator command displayed.",
        warn: "Red dots dropping below baseline or Step Inspector warning of manual recovery required on non-target side effects.",
        controls: "Driven by selecting any node in the 6-Node Safety Loop and toggling Everyday View vs. Developer Details.",
        when: "Updates live on every SSE state push from sim_ledger.json and .crsi_local/telemetry.jsonl."
      },
      {
        id: "classic_dev_details",
        chapter: "classic",
        tab: "classic",
        tabLabel: "5. Full Controls & Memory",
        targetEl: "live-diff-container",
        title: "Developer Details Panels (Live File Diff & Developer Event Log)",
        keywords: "developer details live file diff before after green add red delete blue hunk developer event log telemetry",
        what: "Hidden in Everyday View and revealed when you click 'Developer Details' in the top bar — shows exact unified file diffs and raw timestamped pipeline events.",
        read: [
          "Live File Diff: Displays each modified file with (+added / -removed) counts, Green '+' added lines, Red '-' deleted lines, and Blue '@@' hunk headers.",
          "Developer Event Log: Reverse-chronological stream of timestamp, stage pill, and summary for every telemetry event emitted by crsi-run / crsi-mcp."
        ],
        good: "Small, focused single-concern diffs matching your stated plan and clean timestamped event progressions.",
        warn: "Unexpected files appearing in Live File Diff (scope creep) — narrow the edit or use a worktree.",
        controls: "Switch top-bar toggle to 'Developer Details' to show; 'Everyday View' to collapse cleanly.",
        when: "Streams live while a snapshot/worktree is open and persists the latest diff/events from .crsi_local/telemetry.jsonl."
      },
      {
        id: "risk_advisor",
        chapter: "classic",
        tab: "classic",
        tabLabel: "5. Full Controls & Memory",
        targetEl: "risk-advisor-panel",
        title: "Pre-Edit Risk Check (Risk Advisor)",
        keywords: "pre-edit risk check advisor target rationale problem low medium high risk pill experimental ml toggle",
        what: "Checks your planned file edits and rationale against prior Rejected entries, sensitive paths, and active Do/Avoid Guardrails BEFORE you touch code.",
        read: [
          "3 Input Fields: Target files (e.g., app.py), Planned change rationale, and optional Topic / Problem ID.",
          "Risk Level Pills: Green LOW (<0.35), Amber MEDIUM (0.35–0.64), or Red HIGH (>=0.65) with score, Why reasons, and Recommended safeguards.",
          "Experimental ML Toggle: Off by default until validated; when checked, blends local historical reject probability with rule/BM25 scoring."
        ],
        good: "Green LOW risk with zero matching prior Rejected approaches and clear guardrail checklist.",
        warn: "Amber MEDIUM or Red HIGH risk — read the listed prior Rejected SIM IDs and active rules before editing.",
        controls: "Target / Rationale / Problem inputs, Check Risk submit button, experimental ML checkbox, and inline ? explainer.",
        when: "Runs on submit via /api/advise (or offline heuristic preview in Offline Viewer) using sim_ledger.json and crsi_rules.jsonl."
      },
      {
        id: "saved_lessons",
        chapter: "classic",
        tab: "classic",
        tabLabel: "5. Full Controls & Memory",
        targetEl: "saved-lessons-panel",
        title: "Saved Lessons History (BM25 Searchable SIM Ledger)",
        keywords: "saved lessons history sim ledger bm25 search ranked verdict filter all kept accepted undone rejected failure signatures global",
        what: "Full searchable experiment ledger combining local project entries and cross-project matches using BM25 relevance ranking.",
        read: [
          "Search Mode Badge: Displays 'BM25 ranked · N hit(s)' when searching live on localhost.",
          "5 Table Columns: Run ID (+ Blue 'global' pill when from another repo), Topic (Problem ID), Outcome pill (Accepted / Rejected / Baseline), Score transition, and What Happened (rationale + failure signatures)."
        ],
        good: "Fast keyword lookup of prior fixes or error messages before designing a new change.",
        warn: "Ignoring prior Rejected hits returned for the same error or file path.",
        controls: "Instant BM25 search box (/api/search), Outcome filter buttons (All / Kept / Undone), and inline ? explainer.",
        when: "Queries sim_ledger.json and ~/.crsi/global_ledger.jsonl live on typing or filter change."
      },
      {
        id: "classic_pitfalls_tools",
        chapter: "classic",
        tab: "classic",
        tabLabel: "5. Full Controls & Memory",
        targetEl: "rejected-list",
        title: "Past Mistakes, Shared Lessons & Installed Tools",
        keywords: "past mistakes not to repeat rejected pitfalls shared lessons other projects installed tools machine notes",
        what: "Keeps every failed approach visibly pinned alongside matching lessons from your other local repositories and (in Developer Details) detected CLI tool versions.",
        read: [
          "Past Mistakes Not to Repeat: Red-bordered cards listing every Rejected entry's rationale and observed failure so failures are never buried.",
          "Shared Lessons from Your Other Projects: Blue-bordered cards automatically matched by stack tags across your local repos.",
          "Installed Tools & Machine Notes (Developer Details): Green pills for installed CLIs (python, git, node, ruff) + machine environment notes."
        ],
        good: "Past mistakes visibly audited before planning; shared stack lessons transferring cleanly across projects.",
        warn: "Missing required tool pills (e.g., node or ruff) when running full release gates.",
        controls: "Toggle 'Developer Details' to inspect Installed Tools & Machine Notes.",
        when: "Populated from sim_ledger.json, ~/.crsi/global_ledger.jsonl, and background CLI probe."
      }
    ];

    const MANUAL_INLINE_HELP = {
      health_card: {
        entryId: "health_card",
        title: "Quick Workspace Health Check",
        what: "5-line snapshot of VERDICT, Mode, Checks, Blocking gates, and Failures for your repo.",
        good: "Green PASS badge with Blocking: none after running ⚡ Run Fast Safety Check.",
        when: "Instant estimate on load; live Tier-1 check (--fast-only --card) on button click."
      },
      live_monitor: {
        entryId: "live_monitor",
        title: "Live Learning Monitor & Honesty Strip",
        what: "Descriptive dev_signal trends; unmeasured API tokens/USD stay strictly null (not_assessable).",
        good: "First-try rate rises, rework stays low, and unmeasured billing remains honestly null.",
        when: "Updates automatically after every crsi-run evaluate / worktree evaluate."
      },
      chart_first_try: {
        entryId: "chart_first_try",
        title: "Pass vs. Rollback Trend (10-Run Window)",
        what: "Solid Green line tracks rolling first-try passes; Dashed Red line tracks rollbacks (0%–100%).",
        good: "Green line rising toward 100% while Dashed Red drops toward 0%.",
        when: "Re-plotted automatically from sim_ledger.json on every run."
      },
      chart_recurrence: {
        entryId: "chart_recurrence",
        title: "Did Past Mistakes Come Back?",
        what: "Repeats bar (Green stayed fixed / Red came back), Status bar (Blue fixed / Amber open), plus bug-pattern rows.",
        good: "Green Stayed fixed and Blue Fixed bars with 0 repeats on resolved signatures.",
        when: "Computed from failure_signatures in sim_ledger.json."
      },
      chart_rework_avoid: {
        entryId: "chart_rework_avoid",
        title: "Avoided Repeat Mistakes vs. Follow-Up Fixes",
        what: "3 horizontal bars: Green Avoided Repeats, Amber Follow-Up Fixes, and Red Recent Rollbacks.",
        good: "Long Green bar with minimal Amber rework and Red rollback bars.",
        when: "Aligned directly with Proof & Approvals metrics from sim_ledger.json."
      },
      chart_attribution: {
        entryId: "chart_attribution",
        title: "What the System Remembers & Categories",
        what: "Observational inventory of guardrails/gists/lookups (no causal claim) plus Green/Red/Blue stacked bars by work type.",
        good: "Active guardrails consulted on edits and healthy acceptance across code and tests.",
        when: "Aggregated from sim_ledger.json, crsi_rules.jsonl, gists.jsonl, and .crsi_local/."
      },
      memory_scoreboard: {
        entryId: "memory_scoreboard",
        title: "Verified Memory Scoreboard (Code-Only)",
        what: "Scores retrieved memories 0–100 (Wilson lower-bound) strictly from real crsi-run test outcomes.",
        good: "mcp_events_attached: true, SHA-256 Chain OK, and memories climbing toward Compile Ready (>=85.0, n>=3).",
        when: "Updates after calling crsi_retrieve via crsi-mcp before crsi-run evaluate / worktree evaluate."
      },
      hardened_skills: {
        entryId: "hardened_skills",
        title: "Hardened Procedural Skills (0-Scan Tools)",
        what: "Read-only SHA-256 reusable skills graduated from Compile Ready memories (>=3 wins, >=85.0, 0 regressions).",
        good: "Green Read-Only SHA-256 badge with >=3 accepted SIM references.",
        when: "Populates when a ready candidate is hardened via skill_registry.harden_skill."
      },
      story_table: {
        entryId: "story_table",
        title: "Recent Runs at a Glance",
        what: "Filterable 7-column run log with work type, outcome, score shift, and Amber follow-up fix flags.",
        good: "Steady Green Accepted rows with few Amber follow-up fix badges.",
        when: "Updates automatically from sim_ledger.json; exportable via ⬇ Export Metrics CSV."
      },
      active_guardrails: {
        entryId: "active_guardrails",
        title: "Active Do / Avoid Guardrails",
        what: "Conditional When / Do / Avoid / Why rules ranked by status and salience Priority.",
        good: "Concise Green Active rules with zero unresolved Contested conflicts.",
        when: "Reads crsi_rules.jsonl and approved ~/.crsi/global_rules.jsonl."
      },
      short_takeaways: {
        entryId: "short_takeaways",
        title: "Short Takeaways (Gists)",
        what: "Bite-sized mental models, confidence levels, seen N× counts, concept tags, and Amber Open Questions.",
        good: "Clear, reusable <=400-char takeaways with Open Questions regularly resolved.",
        when: "Reads ~/.crsi/gists.jsonl; exportable to CSV or Markdown."
      },
      proof_approvals: {
        entryId: "proof_approvals",
        title: "Verified Scorecard (Honest Proof)",
        what: "Anti-survivorship benchmark counts, arm tables, and pairwise p-value / 95% CI comparisons.",
        good: "0 timeouts/exclusions and clean JSON/CSV/MD audit exports.",
        when: "Ledger summary updates every run; paired rows load from observer .jsonl logs."
      },
      approval_queue: {
        entryId: "approval_queue",
        title: "Pending Cross-Project Lessons",
        what: "Human Approve/Reject firewall separating project rules from shared global_verified memory.",
        good: "All pending candidates reviewed with an explicit audit note.",
        when: "Updates on crsi-sim rules propose or Approve/Reject clicks."
      },
      data_ownership: {
        entryId: "data_ownership",
        title: "Your Data & Privacy Controls",
        what: "Inspect safe JSON, Export backups, Replace (Supersede), or Delete/Archive/Retract any saved record.",
        good: "Clean local/global stores with outdated items superseded or archived.",
        when: "Queries and updates local/global JSONL stores directly in live mode."
      },
      code_map: {
        entryId: "code_map",
        title: "Zero-Token Code Map & AST KPIs",
        what: "Millisecond local Python AST scan measuring modules, import edges, and circular pairs (0 LLM tokens).",
        good: "0 Circular Pairs and fast (<150ms) live scan speed.",
        when: "Scans live from disk when opening Code Map or clicking Refresh Live Scan."
      },
      arch_plan_map: {
        entryId: "arch_plan_map",
        title: "Plan Progress Map",
        what: "Auto-synced roadmap: Green Done, Amber Active/Next, Slate Queued, Dashed Horizon-2, arrows A -> B.",
        good: "Clear Green completed chain leading into the active Amber milestone.",
        when: "Synced from ACTIVE_PLAN.json and master backlog."
      },
      arch_diagram: {
        entryId: "arch_diagram",
        title: "Local Architecture Diagram",
        what: "Green Leaf/Safe, Blue Core Hub, Amber Monolith >500L, Red Circular; click box for Amber Depends / Green Used-by arrows.",
        good: "Zero Red Circular boxes and inspected blast radius before core edits.",
        when: "Rendered live from local Python AST imports."
      },
      session_notes: {
        entryId: "session_notes",
        title: "Session Notes (Layer C)",
        what: "Structured What / Insight / Facts / 80-20 Pareto / 5W1H turns kept out of AI context bloat.",
        good: "High 5W1H coverage and concise 80/20 takeaways linked to SIM/Gists.",
        when: "Updates via crsi-sim convo add --sync-md or MCP crsi_log_turn."
      },
      classic_pipeline: {
        entryId: "classic_pipeline",
        title: "Step-by-Step Safety Loop (6 Nodes)",
        what: "Live 6-step snapshot/worktree airbag (idle, pulsing blue running, green ok, amber warn, red rejected, purple aborted).",
        good: "Green completion through Step 6 (Accepted) or clean automatic rollback.",
        when: "Streams live over SSE during every crsi-run session."
      },
      risk_advisor: {
        entryId: "risk_advisor",
        title: "Pre-Edit Risk Check",
        what: "Scores planned file edits (LOW / MEDIUM / HIGH) against past Rejections, sensitive paths, and active guardrails.",
        good: "Green LOW risk before editing; experimental ML stays opt-in.",
        when: "Runs on submit via /api/advise (or offline preview)."
      },
      saved_lessons: {
        entryId: "saved_lessons",
        title: "Saved Lessons History (BM25)",
        what: "Full BM25-ranked search across local and cross-project SIM ledger entries and failure signatures.",
        good: "Checking matching past hits before planning new fixes.",
        when: "Searches sim_ledger.json and ~/.crsi/global_ledger.jsonl live."
      },
      living_skills: {
        entryId: "living_skills",
        title: "Living 2-Tier Skills, Taste & External Router (Plan 13)",
        what: "Live table of Tier-1 workflows, Tier-2 hardened Python skills (ACT-R B_i + Wilson score + why_state), compile queue, external pointers, and user taste.",
        good: "Active verified skills, 0 quarantined regressions, and compact <=200-token user taste.",
        when: "Updates automatically after crsi-run evaluate or crsi-sim skill compile/harden/lifecycle."
      }
    };
