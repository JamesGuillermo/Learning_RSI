# crsi-kit — Continual Recursive Self-Improvement (CRSI) + Self-Improvement Memory (SIM) (`v0.9.2.1` · Horizon-1)

An MIT-licensed, zero-dependency Python **external memory, evaluation, and recovery harness** implementing **CRSI + SIM** (`arXiv:2611.18856v1`) for external AI coding agents across **Antigravity**, **VS Code**, **Cursor**, **Gemini Web App**, **Google Workspace**, and full-stack web projects *(operates as a persistent feedback-loop controller around external models rather than modifying internal LLM weights)*.

> **A Note from the Creator (Hobbyist & Curious Builder):** I am a tech-savvy hobbyist — **not** a professional AI researcher, software lab, or formal benchmark organization. I built `crsi-kit` to solve my own daily frustrations with AI coding assistants (forgetting rules across chats, repeating broken edits, burning tokens) and out of genuine curiosity. I am sharing it openly with honest numbers (including what is *not* proven yet) in case it helps other solo/budget-constrained builders too.

### Start Here — Pick Your Path (Don't Read Everything!)

| Who You Are | Open This Only | What You Actually Do |
| :--- | :--- | :--- |
| **Non-Coder (No Terminal / No Editor)** | [non_coder_pack/README_NON_CODERS.md](non_coder_pack/README_NON_CODERS.md) | 3 clicks: Google Sheet + Gemini Web prompt (+ optional offline browser viewer). |
| **New PC Setup & Full User Guide (Feynman + 80/20)** | [docs/SETUP_AND_USER_GUIDE.md](docs/SETUP_AND_USER_GUIDE.md) | Step-by-step setup on Windows/macOS/Linux + plain-English Feynman glossary + Meta-Learning/Pareto daily workflow & multi-PC insight gathering. |
| **Current Horizon-1 Progress & Freeze Status** | [docs/HORIZON1_PROGRESS_SNAPSHOT.md](docs/HORIZON1_PROGRESS_SNAPSHOT.md) | Honest plan-by-plan status (`200` SIM entries, `477` tests, Plans 0–11, `11.5b` CI status, and exact resume sequence). |
| **First-Time / Feeling Overwhelmed** | [SIMPLE_GUIDE.md](SIMPLE_GUIDE.md) | 2-minute plain-English overview — only **2 commands** to remember; AI handles the rest. |
| **Visual Learner (80/20 Feynman Guide)** | [docs/CRSI_80_20_FEYNMAN_GUIDE.md](docs/CRSI_80_20_FEYNMAN_GUIDE.md) | Plain-English mental model + interactive offline HTML guide (`docs/CRSI_80_20_FEYNMAN_GUIDE.html`). |
| **Developer (Daily Workflow)** | **10-Line Card** below | `crsi-init .` once → paste **Box 0** from `START_PROMPT.md` every new chat. |
| **Maintainer / Contributor** | [AGENTS.md](AGENTS.md) | Run `python eval_suite/eval.py --fast-only --card` for a 5-line health card and route every edit through `crsi-run`. |
| **Upgrading an Older Version / Another PC** | [docs/UPGRADE_GUIDE.md](docs/UPGRADE_GUIDE.md) | `git pull` + `pip install -e . --no-deps --no-build-isolation`, then `crsi-sim upgrade` (100% zero memory loss, automatic backup). |
| **Full Step-by-Step Reference** | [STEP_BY_STEP_PLAYBOOK.md](STEP_BY_STEP_PLAYBOOK.md) | Complete recipes by stack, multi-device transfer, `v0.9.2` Executive Dashboard, honest metrics, dual-layer cognitive memory & `crsi-status --global`. |

---

### Live Local Web Studio (`crsi-ui` — Horizon-1, 100% Local & Zero CDNs)

![CRSI Studio Executive Dashboard](screenshots_images/executive_dashboard_v092.png)

> Opens directly on **Overview & Learning** (Live Learning Monitor, 5-line Health Card, **Code-Only** vs. Docs Acceptance Rate, Repeat Rejections & Honest Post-Hoc Fixes, Context Tokens Saved, pure-SVG charts, Active Conditional Rules), plus **Proof & Approvals** (Auditable Scorecards & Human Approval Queue), **Code Map** (zero-token live AST dependency & blast-radius diagram), **Session Notes** (Layer C Conversation Journal across `This Project` / `All Projects`), and **Full Controls & Memory** (6-node ComfyUI pipeline, diffs, Risk Advisor & BM25 search). Full walkthrough: [docs/SETUP_AND_USER_GUIDE.md](docs/SETUP_AND_USER_GUIDE.md#5-complete-dashboard-navigation-guide-crsi-ui--local-web-studio).

---

## Daily Use (10-Line Card)

```bash
pip install -e . --no-deps --no-build-isolation        # 1. One-time PC setup (Python 3.11+)
crsi-init .                                            # 2. One-time per project (ledger, eval, START_PROMPT.md)
crsi-status --query "<task>" --context-budget 800      # 3. Start of EVERY new chat or model switch
crsi-sim advise --target <file> --rationale "<plan>"   # 4. Pre-edit risk check before modifying code
crsi-run snapshot --target <file> --eval-cmd "<cmd>"   # 5a. 1-2 existing files -> make 1 edit -> crsi-run evaluate ...
crsi-run worktree start --eval-cmd "<cmd>"             # 5b. New or 3+ files -> edit in worktree -> crsi-run worktree evaluate ...
crsi-ui                                                # 6. Optional live dashboard (http://127.0.0.1:8765)
git add sim_ledger.json SIM_LEDGER.md <changed files>  # 7. Commit SIM memory alongside code
```
> Copy **Box 0** from `START_PROMPT.md` at the start of any new chat or model switch so the AI orients itself before touching files. Full reference: [STEP_BY_STEP_PLAYBOOK.md](STEP_BY_STEP_PLAYBOOK.md).

---

## Why Use This?

Without memory across sessions, switching AI models or starting a new repository makes AI assistants forget *why* rules exist and repeat the same broken edits.

**crsi-kit** gives every project:
1. **A Structured Diary (`sim_ledger.json` v1.2 + `SIM_LEDGER.md`), Local SQLite FTS5/BM25 Search & Offline Cross-Project Memory:** Tracks what failed (`Rejected`), what worked (`Accepted`), cycle duration, diff size, and normalized `failure_signatures`, tagged by `problem_id` and `stack_tags`. Auto-indexes into a disposable local `.crsi_index.sqlite` cache (`crsi-sim search`), records sanitized stack lessons to `~/.crsi/lessons.jsonl`, and surfaces matching lessons across repos.
2. **One-Command Context-Budgeted Handoff Briefing (`crsi-status`):** Gives any fresh chat window or switched AI model the canonical ledger, recent history, open `Rejected` ideas, pending snapshots, detected stacks, an offline local CLI probe, and machine notes. Use `--query "<task or error>"` for BM25-ranked memory retrieval and `--context-budget <tokens>` (or `--max-chars`) to fit cleanly into tight context windows while preserving urgent warnings.
3. **Safe Snapshot, Tiered Eval, Caching, Anti-Tamper & Isolated Git Workspaces (`crsi-run`):** Backs up declared target files (strictly confined inside the project root, rejecting `../` traversal and symlinks), hashes local evaluator scripts to block unauthorized mid-cycle tampering (requiring explicit `--allow-eval-change` even when an evaluator is in `--target`), supports fail-fast Tier 1 pre-flight checks (`--fast-eval-cmd`, comparing against fast baseline), opt-in content-hash eval caching (`--cache-eval` + `crsi-run cache status/clear`, runtime-fingerprinted), optional isolated Git workspaces (`crsi-run worktree start/status/evaluate/abort` with transactional promotion rollback — not an OS security sandbox), forced `CI=true` + `--timeout`, hard `blocking_failures` security gates, SHA-256 non-target edit detection, and `crsi-run status` / `crsi-run abort`.
4. **Cross-IDE & Multi-Stack Scaffolding (`crsi-init`):** Auto-detects `TypeScript`, `JavaScript`, `Next.js`, `Vercel`, `Firebase`, `Supabase`, `Convex`, `Apps Script`, `Colab`, `Python`, package managers (`pnpm`/`yarn`/`bun`/`npm`), `pytest`/`unittest`, and optional `[tool.crsi]` overrides in `pyproject.toml`. Supports `--ide {all,antigravity,vscode,cursor,minimal}`, non-destructively merges into existing `AGENTS.md` / `.github/copilot-instructions.md`, and generates a hybrid behavioral + hygiene `eval_suite/eval.py`.
5. **Private Per-Account Cloud Sync + Sanitized Community Sharing:** Keeps personal Drive/Sheet IDs in `~/.crsi/profiles.json` (outside Git), merges multi-repo entries safely, provides resilient `crsi-sync push [--dry-run]`, and exports sanitized `COMMUNITY_LESSONS.md` (`--redact`, `--dry-run`; always review before public sharing).
6. **ComfyUI-Inspired Local Web Studio (`crsi-ui`):** Launches a 100% free, zero-dependency browser GUI on `http://127.0.0.1:8765` showing a live 6-node safety pipeline via SSE, Simple & Under-the-Hood modes, Light/Dark ComfyUI themes, live before/after file diffs, BM25 memory search, an interactive Pre-Edit Risk Advisor (`/api/advise`), session-token authentication on all read/write endpoints plus Host/Origin/Fetch-Metadata DNS-rebinding & CSRF guards, and a zero-install drag-and-drop Offline Viewer (`crsi_kit/ui_assets/index.html`) for non-coders.
7. **Explainable Pre-Edit Risk Advisor (`crsi-sim advise`), Experimental `crsi-kit[ml]` Holdout Calibration & Reproducible `SIM vs no-SIM` Benchmark:** Scores planned edits (`low` / `medium` / `high`) *before* modifying files using polarity-aware duplicate-rejection overlap, target hotspots, BM25 history, sensitive-path rules, and multi-file scope. Once a ledger reaches 25+ labeled entries, blends in experimental historical rejection probabilities via optional `scikit-learn` (`pip install -e ".[ml]"`) or a pure-Python Naive Bayes fallback (`stdlib_nb`), validated via temporal walk-forward holdout in `crsi-sim calibrate` — keeping core `crsi-kit` 100% zero-dependency.
8. **Dual-Layer Cognitive Memory & Unified Retrieval (`v0.9.1`–`v0.9.2` — Conditional Rules + Generalized Gists + `--global`):** Strictly separates evaluator-backed engineering **Conditional Rules** (`crsi_rules.jsonl` + `crsi-sim rule`, requiring real `SIM-XXXX` provenance, deterministic `salience`, explicit `exceptions` auto-surfaced on matching queries, and optional sanitized export to `$CRSI_HOME/.crsi/global_rules.jsonl`) from user-wide **Generalized Conversational Gists** (`$CRSI_HOME/.crsi/gists.jsonl` + `crsi-sim gist`, enforcing a hard `<= 400`-char Fuzzy-Trace compression cap, honest `epistemic_status`, deterministic recurrence/half-life decay, reconsolidation via `revise`, compact `crsi-sim gist export --md / --csv` replay, and working **with or without a Git repo**). Indexed together in a rebuildable SQLite Schema v3 cache (with pure-Python BM25 fallback) and surfaced calmly in both `crsi-status --query` and project-independent `crsi-status --global` (`0` stray files outside Git). See [docs/COGNITIVE_MEMORY_ARCHITECTURE.md](docs/COGNITIVE_MEMORY_ARCHITECTURE.md) and [examples/cognitive_transfer_bench/RESULTS.md](examples/cognitive_transfer_bench/RESULTS.md).
9. **Honest Analytics, Executive Dashboard, 5W1H Pre-Build Alignment & 3.6x Faster Eval (`v0.9.2`):** Separates **Code** vs. **Docs** acceptance rates via `crsi-sim metrics [--json] [--csv]`, gates uncalibrated ML blending off by default (`--use-ml` opt-in), launches `crsi-ui` on the clean **Executive Dashboard** by default, adds a **5W1H Pre-Build Grill Check** (What/Why/Who/Where/When/How/Done Criteria) + compact Box 2b gist replay to `START_PROMPT.md`, enforces an anti-spaghetti module-size ratchet (`<= 500` lines for new modules), and parallelizes `eval_suite/eval.py` for a **3.61x speedup on Windows** (`247s -> ~68s`, `0` weakened assertions).
10. **Layer C Human Conversation Journal (`v0.9.2.1` — `crsi-sim convo` + Studio `Conversation Journal` Tab):** Keeps a structured, human-readable backtracking record globally in `$CRSI_HOME/.crsi/conversations.jsonl` (never auto-dumped into AI `crsi-status` context — zero token bloat). Automatically replaces personal emails/paths/keys with clean samples (`you@example.com`, `<USER_HOME>`), captures `thinking_effort` (`low | medium | high`), distilled `What?`, `Insight`, `Important Things to Know`, `Pareto 80/20`, and constructable `5W1H` (`why`, `how`, `why_this`, `why_now`, `where`, `who`), supports weighted top-K relevance lookup (`crsi-sim convo query "<topic>" --limit 3`), exports to `CONVERSATION_LOG.md` / CSV, promotes high-value turns into Layer B Gists (`crsi-sim convo promote CONV-0001`), and lets `crsi-init` scaffold `CONVERSATION_LOG.md` with your choice to gitignore or commit (`--gitignore-convo-log` / `--commit-convo-log`). *Note on automatic logging:* `crsi-init` / `crsi-sim upgrade --refresh-templates` writes rule #6 into `AGENTS.md` instructing the AI agent to self-author and run `crsi-sim convo add` on every substantive turn without asking — start a **fresh chat** after initializing or upgrading so your IDE loads the updated `AGENTS.md`.

### Honest Progress & Horizon-1 Snapshot (`2026-12-13` — Ready for Multi-PC Dogfooding!)

We publish real numbers with **zero sugar-coating**, including what is **not** proven yet (full breakdown in [docs/HORIZON1_PROGRESS_SNAPSHOT.md](docs/HORIZON1_PROGRESS_SNAPSHOT.md)):

- **Real Self-Hosting Dogfooding (`Learning_RSI`, `200` ledger entries, `477` unit tests):** `5/5` local self-eval (`score=1.000`), `0` `ruff` lint errors across all CI paths (`crsi_kit`, `eval_suite`, `tests`, `examples`), `6/6` harness eval, `100%` Python 3.11+ stdlib zero-dependency core, and `0` unreverted regressions left on disk. Previous `v0.9.2.1` `main` (`6d9c898`) is preserved on branch `archive/v0.9.2.1-pre-horizon1` and tag `v0.9.2.1`.
- **Horizon-1 Core Complete (Plans 0–9 + Side-Quests `2.5` & `11.4b-1..3b`):** Fail-closed `crsi.eval.v1` contract, OS-honest execution boundaries (`host-argv`/`--trusted-exec`/`bwrap`), crash-point recovery & SHA-256 anti-tamper, CoALA 4×3 memory firewall, Passive Control Observer, claim-indexed honest metrics (`null` stays `null`), zero-token AST Architecture Map, Proof UI + Human Approval Queue, Live Learning Monitor, and whole-Studio Feynman plain-English UX.
- **What is Paused / Still Pending Before Plan 12 (Honest Caveats):**
  1. **Phase `11.5b` (Remote CI 8/8 green — 1 file left):** Remote CI run [`49112722318`](https://github.com/JamesGuillermo/Learning_RSI/actions/runs/49112722318) passes `ruff`, `Optional ML`, and **476/477** unit tests; 1 remaining 10-line `CRSI_HOME` isolation fix in `examples/cognitive_transfer_bench/plan10_ood_benchmark.py` is queued for resume.
  2. **Phase `10.4` (Blind Human Audit Scoring):** Blind human scoring of the Phase `10.2` OOD transfer packet is pending.
  3. **Phase `11.4` (`[~]` Partial Human Trial):** `2/8` genuine human sessions logged on `T02` (`SIM-0188`, `SIM-0191`); remaining sessions + `11.6` Horizon-1 Go/No-Go gate are paused while gathering multi-PC real-world usage insights. **Plan 12 stays strictly locked until `11.6` passes `GO`.**

### Mechanism Simulation / Regression Benchmark (`examples/sim_ab_benchmark/run_ab_benchmark.py`)

Run `python examples/sim_ab_benchmark/run_ab_benchmark.py` (offline, < 3 seconds, 6 paired tasks).  
*Note: Uses scripted deterministic agents to verify CRSI+SIM loop mechanics (duplicate blocking, auto-revert, blocking gates, tiered eval) — it is a mechanism regression test, not an empirical measurement of live LLM behavior.*

| Metric | `no-SIM` (Scripted Stateless) | `CRSI+SIM` (Scripted w/ Loop) |
| :--- | :---: | :---: |
| **Tasks Solved** | 1 / 6 (16.7%) | **6 / 6 (100.0%)** |
| **Repeated Failed Approaches** | 11 | **0** |
| **Unreverted Regressions Left on Disk** | 1 | **0** |
| **Duplicate Traps Blocked Pre-Edit** | 0 | **11** |

---

## 60-Second Quickstart (Developers — Python 3.11+ on Windows / macOS / Linux)

```bash
git clone https://github.com/JamesGuillermo/Learning_RSI.git
cd Learning_RSI
pip install -e . --no-deps --no-build-isolation

# Optional: enable scikit-learn TF-IDF + LogisticRegression risk calibration on 25+ entry ledgers
# (Base crsi-kit stays 100% zero-dependency with a pure-Python stdlib_nb fallback)
# pip install -e ".[ml]"

# Optional: install global Antigravity skill & rule into ~/.gemini/config/
crsi-setup --install-antigravity
```

Initialize **any** existing or new repository (optionally filter rule files with `--ide`):

```bash
cd /path/to/your-project
crsi-init .                                # all IDE rules (prompts whether to gitignore CONVERSATION_LOG.md)
crsi-init . --gitignore-convo-log          # non-interactive: add CONVERSATION_LOG.md to .gitignore
crsi-init . --commit-convo-log             # non-interactive: keep CONVERSATION_LOG.md committable
crsi-init . --ide antigravity --skip-local-rule-if-global
crsi-init . --ide vscode                   # AGENTS.md + Copilot instructions only
crsi-init . --ide minimal                  # ledger + eval_suite/eval.py + .gitignore only
```

Get instant context on any new chat window or model switch — or launch the live visual dashboard:

```bash
crsi-status
crsi-status --query "auth session rls" --context-budget 500   # Unified v3 briefing (Episodes + Rules + Gists) within ~500 tokens
crsi-status --global --query "calm ux memory"                 # Works anywhere outside Git repos (0 stray files)
crsi-sim search "supabase_rls_guard" --include-global         # search local + cross-project lessons
crsi-sim advise --target supabase/migrations/001.sql --rationale "Add owner RLS policy"
crsi-ui                    # opens http://127.0.0.1:8765 in your browser (100% free & local)
crsi-sim convo add --prompt "..." --insight "..." --pareto "..." --thinking-effort medium --sync-md
crsi-sim convo query "auth session" --limit 3                 # weighted relevance lookup (never dumps full log)
crsi-sim convo export --md CONVERSATION_LOG.md --csv conversations.csv
```

Run a safe CRSI cycle on any target file:

```bash
crsi-run snapshot \
  --target src/auth.ts \
  --fast-eval-cmd "python eval_suite/eval.py --fast-only" \
  --eval-cmd "python eval_suite/eval.py" \
  --cache-eval \
  --problem-id "AUTH_GUARD" \
  --rationale "Require session check before query"
# Make ONE focused edit (use `crsi-run status` or `crsi-run abort` anytime)
crsi-run evaluate \
  --problem-id "AUTH_GUARD" \
  --model "<your-model>" \
  --stack-tags typescript supabase \
  --rationale "Require session check before query" \
  --predicted "All checks pass (1.000)"
# For multi-file Git refactors, isolate everything in a detached worktree:
#   crsi-run worktree start --eval-cmd "python eval_suite/eval.py"
#   crsi-run worktree evaluate --problem-id "REFACTOR" --model "..." --rationale "..." --predicted "..."
```

Open `START_PROMPT.md` in the initialized folder for copy-paste **Plan-First** prompts for Antigravity, VS Code, Cursor, or Gemini Web.

---

## 3-Minute Quickstart (Non-Coders — Google Sheets + Gemini Web)

If you don't use a terminal or code editor, open [non_coder_pack/README_NON_CODERS.md](non_coder_pack/README_NON_CODERS.md):
1. Import [SIM_Master_Ledger_Template.csv](non_coder_pack/SIM_Master_Ledger_Template.csv) into Google Sheets.
2. Paste [Apps_Script_Starter.gs](non_coder_pack/Apps_Script_Starter.gs) into **Extensions -> Apps Script**.
3. Save [GEMINI_WEB_START_PROMPT.md](non_coder_pack/GEMINI_WEB_START_PROMPT.md) as a Gemini Gem or paste it into your chat.

---

## Repository Map

```text
├── crsi_kit/
│   ├── sim_store.py            # sim_ledger.json v1.2, semantic dup guard, multi-device IDs/merge, log-check, promote, calibrate, upgrade, plan, rule, gist
│   ├── rule_store.py           # Layer A append-only Conditional Rules (`crsi_rules.jsonl`) with SIM-XXXX provenance, cycle guard & sanitized global export
│   ├── gist_store.py           # Layer B user-wide Fuzzy-Trace Gists (`$CRSI_HOME/.crsi/gists.jsonl`, <=400-char cap, works with or without Git)
│   ├── convo_store.py          # Layer C Global Human Conversation Journal (`$CRSI_HOME/.crsi/conversations.jsonl`, zero AI context bloat)
│   ├── convo_cli.py            # `crsi-sim convo` CLI (add, list, query, export, promote) with privacy redaction
│   ├── convo_export.py         # Human-readable `CONVERSATION_LOG.md` and CSV exporter for Layer C turns
│   ├── upgrader.py             # Backup-first zero-loss `crsi-sim upgrade` across v0.5–v0.9+ preserving ledger, Learned Rules, rules & ~/.crsi/*
│   ├── plan_store.py           # Cross-window Active Plan pointer (`docs/plans/ACTIVE_PLAN.json` + `.crsi_local/active_plan.json`)
│   ├── harness_eval.py         # Agent harness evaluator (`AGENTS.md`/rules/prompts guardrails + optional --executor-cmd hook)
│   ├── memory_index.py         # Disposable SQLite Schema v3 unified FTS5/BM25 index (Episodes + Rules + Gists) + Python fallback
│   ├── risk_advisor.py         # Explainable rule-based + BM25 pre-edit risk advisor (`crsi-sim advise`)
│   ├── ml_advisor.py           # Optional `crsi-kit[ml]` scikit-learn scorer + pure-Python `stdlib_nb` fallback (25+ entries)
│   ├── eval_cache.py           # Opt-in SHA-256 content-hash eval cache (.crsi_eval_cache.json) with 1-byte invalidation
│   ├── controller_store.py     # Out-of-workspace HMAC-verified session & backup authority (~/.crsi/sessions/ or --controller-dir)
│   ├── git_isolation.py        # Optional detached git worktree isolation for multi-file refactors & conflict-safe promotion
│   ├── events.py               # Sanitized live telemetry (.crsi_events.jsonl) & unified snapshot diff previews
│   ├── loop_runner.py          # Snapshot -> Tiered Eval -> Gate -> Auto-Revert / Worktree -> Telemetry Log
│   ├── status.py               # crsi-status unified handoff briefing (--query, --context-budget, --global outside Git) & offline CLI probe
│   ├── ui_server.py            # crsi-ui localhost HTTP+SSE server, /api/search, /api/advise, /api/dashboard & token-protected actions
│   ├── ui_dashboard.py         # Executive Dashboard payload & SVG/KPI data aggregator (`v0.9.2`)
│   ├── metrics.py              # Honest Code vs Docs acceptance rates, post-hoc fix detection & 5W1H Gist MD/CSV export (`v0.9.2`)
│   ├── ui_assets/index.html    # Self-contained Executive Dashboard + Classic Pipeline GUI & zero-install offline viewer
│   ├── stack_detector.py       # Auto-detect stacks, package managers (pnpm/yarn/bun/npm), & pytest/unittest
│   ├── init_project.py         # Cross-IDE (--ide), safe AGENTS.md merge, hybrid behavioral eval_suite/eval.py
│   ├── profiles.py             # Per-account cloud profiles in ~/.crsi/profiles.json
│   ├── setup_wizard.py         # crsi-setup CLI for new PCs, global rules & CLI status
│   └── workspace_sync.py       # Multi-repo CSV merge, resilient crsi-sync push & sanitized community export
├── non_coder_pack/             # Zero-terminal Google Sheets + Gemini Web starter pack
├── workflows/
│   ├── fullstack_web/          # Guardrail evaluator for TS/Next/Vercel/Firebase/Supabase/Convex
│   ├── sheets_appscript/       # Code.gs helper + clasp workflow + syntax/safety eval
│   ├── gmail_calendar/         # Draft-only inbox triage & calendar overlap detector
│   ├── drive_docs_slides/      # Markdown Docs & density-guarded Slides outline builder
│   └── colab_notebooks/        # # %% Python -> .ipynb builder + local execution check
├── docs/
│   ├── COGNITIVE_MEMORY_ARCHITECTURE.md  # Dual-layer cognitive memory v1 schemas, scientific boundaries & privacy/upgrade contract
│   ├── UPGRADE_GUIDE.md        # Step-by-step zero-loss upgrade & multi-PC memory retention guide
│   └── plans/                  # Git-tracked roadmap, active plan pointer (`ACTIVE_PLAN.json`) & sequential phase plans
├── examples/
│   ├── cognitive_transfer_bench/ # Solvable 12-task held-out transfer suite (`transfer_engineering_12`), `gist_recall_6.json` & RESULTS.md
│   ├── real_transfer_trial/    # Legacy `workspace_triage_10` harness, self-hosting trace, record_trial.py & live protocol
│   ├── sim_ab_benchmark/       # Scripted 6-task mechanism simulation / regression benchmark
│   ├── readiness_sim/          # 65-check automated end-to-end readiness simulator & perf benchmark
│   └── workspace_triage_eval/  # 10-case runnable CRSI benchmark
├── experiments/
│   └── latent_bridge/          # Optional isolated Plato's Key Orthogonal Procrustes research lab + Colab T4 runner
├── templates/                  # Dual-model & /learn + /schedule Antigravity prompts
└── tests/                      # 6 modular unit test suites + open-source privacy hygiene tests
```

---

## Switching Accounts, Moving to a New PC & Privacy

- **New PC:** Clone the repo, run `pip install -e . --no-deps --no-build-isolation`, and run `crsi-setup --install-antigravity`.
- **Multiple Google Accounts:** Use `crsi-setup --profile work --account work@example.com --sheet-id <ID>` and switch anytime with `crsi-setup --use-profile work`. Profiles live in `~/.crsi/profiles.json` (never committed to Git).
- **Safe Multi-Project Cloud Sync:**
  ```bash
  crsi-sync export --merge-csv path/to/existing_cloud_ledger.csv
  crsi-sync push --dry-run     # preview gdrive upload commands (graceful manual fallback if CLI/SSL fails)
  crsi-sync export-community   # strips emails, paths, Drive URLs, and project names
  ```
- **Privacy Guarantee:** Run `python -m unittest discover -s tests -v` before pushing to GitHub—`tests/test_hygiene.py` checks publishable files for personal home paths, emails, Drive IDs, and API keys.

---

## Safety Boundaries & Trust Model

- **Target Auto-Revert Scope:** `crsi-run` automatically backs up and reverts files explicitly passed to `--target`. Changes to non-target files are flagged via SHA-256 manifest diffing (`unexpected_changes`) in the ledger and UI; use Git alongside `crsi-run` when refactoring across many untracked files.
- **Evaluator, Test-Helper & Controller State Integrity:** Local evaluator scripts, runner configs, `[tool.crsi.evaluator] protected_paths`, AND protected test files along with the transitive local helpers/fixtures they import are SHA-256 hashed at snapshot time and restored from `HEAD` under `--verify-against-head-tests` (failing closed if missing). Snapshot backups are persisted and HMAC-signed *before* baseline evaluation in a separate initializing slot (`snapshot_initializing.json`, preserving prior valid sessions on `--replace` and surviving forced process termination / `SIGKILL` / `TerminateProcess` with a baseline side-effect guard), then promoted atomically into active off-workspace session state (`$CRSI_CONTROLLER_DIR` > `$CRSI_HOME/.crsi/sessions/` > `~/.crsi/sessions/`; recover interrupted baselines or tampered workspace state idempotently via `crsi-run abort --from-controller`). Critical security failures emitted in `"blocking_failures": [...]` force `Rejected` + auto-revert regardless of aggregate score.
- **Atomic Persistence, `CRSI_HOME` Isolation & Cross-Process Locking:** Ledger writes (`sim_ledger.json`, `SIM_LEDGER.md`), snapshot state (`.crsi_state.json`), and global lessons (`$CRSI_HOME/.crsi/lessons.jsonl` or `~/.crsi/lessons.jsonl`) use atomic temp-file replacement and lock files (`.crsi_ledger.lock`) to prevent corruption during concurrent tool runs. Set `CRSI_HOME` to isolate user-level lessons, profiles, and controller defaults in trials or multi-tenant runs.
- **Local Execution Permissions:** `--eval-cmd` executes locally with your user permissions. Only run evaluators you wrote or reviewed, and always keep `crsi-ui` bound to `127.0.0.1` (its default; all `/api/*` read/write endpoints enforce session tokens plus Host/Origin/Fetch-Metadata checks).
- **Automated CI (8 Jobs):** Every push and PR runs modular unit tests, open-source privacy hygiene checks, workflow evaluators, and the 65-check Readiness Simulator on **Ubuntu and Windows across Python 3.11, 3.12, and 3.13**, plus dedicated `optional-ml` (`scikit-learn`) and `lint-and-coverage` (`ruff` + `coverage --fail-under=75`) jobs via [.github/workflows/ci.yml](.github/workflows/ci.yml).

---

## Run All Checks

```bash
python -m unittest discover -s tests -v
python examples/readiness_sim/run_readiness_sim.py
python examples/sim_ab_benchmark/run_ab_benchmark.py
python examples/workspace_triage_eval/eval.py
python workflows/sheets_appscript/eval.py
python workflows/gmail_calendar/eval.py
python workflows/drive_docs_slides/eval.py
python workflows/colab_notebooks/eval.py
python workflows/fullstack_web/eval_stack.py --project-dir .
```

Licensed under the [MIT License](LICENSE). See [SIMPLE_GUIDE.md](SIMPLE_GUIDE.md) for a plain-English beginner walkthrough.
