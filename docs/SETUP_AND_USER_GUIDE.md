# LocalCortex (`crsi-kit` `v1.0.0`) — Complete PC Setup & User Guide (Feynman + 80/20 Edition)

> **Who this guide is for:** Anyone setting up `crsi-kit v1.0.0` on a fresh Windows, macOS, or Linux PC — solo builders, curious hobbyists, or developers using multiple projects across multiple machines.  
> **Zero-dependency guarantee:** Core `crsi-kit` runs on **100% Python 3.11+ standard library** (plus built-in SQLite). No paid APIs, no Docker required, no external CDNs.

---

## 1. The Pareto 80/20 Mental Model (Read This in 2 Minutes)

**20% of the commands deliver 80% of the real-world value.** You do **not** need to memorize 50 CLI flags:

| # | Command / Tool | Plain-English (Feynman) Meaning | Technical Term |
| :-: | :--- | :--- | :--- |
| **1** | `crsi-setup --install-mcp` | Plug `crsi-kit`'s local memory brain into your AI editor once so new chats orient themselves automatically. | Local `stdio` MCP Server Registration (`crsi-mcp`) |
| **2** | `crsi-init .` | Give this project a diary (`sim_ledger.json`), a local referee (`eval_suite/eval.py`), and a rule sheet (`AGENTS.md`). | Project Scaffolding & Harness Bootstrap |
| **3** | `crsi_orient` + `crsi_retrieve` *(or `crsi-status --query "<task>"`)* | Hand a fresh chat only the top matching rules and lessons — never a bloated full-history dump. | Sparse FTS5/BM25 Unified Retrieval + Trace Logging |
| **4** | `crsi-run snapshot` / `crsi-run worktree start` | Put a safety airbag under your edit. If the referee says something broke, undo it automatically and score which memories helped. | Fail-Closed Reversible Loop + SHA-256 Outcome Scoring |
| **5** | `crsi-ui` | Open a 100% local 6-tab browser Studio (`http://127.0.0.1:8765`) with a built-in **Visual Guide** tab and `?` explainers. | Self-Documenting Local Web Studio |

---

## 2. Step-by-Step PC Setup (Under 5 Minutes)

### Step 1 — Check Prerequisites
```bash
python --version   # Python 3.11, 3.12, or 3.13
git --version      # Git 2.30+
```

### Step 2 — Clone & Install Zero-Dependency Core
```bash
git clone https://github.com/JamesGuillermo/LocalCortex.git
cd LocalCortex
python -m pip install --no-deps --no-build-isolation -e .
```
*(Optional: install inside a `.venv` first, or add `pip install -e ".[ml]"` if you want opt-in `scikit-learn` risk calibration on 25+ entry ledgers.)*

### Step 3 — Connect Local MCP & Global Rules (One-Time per PC)
```bash
crsi-setup --install-mcp
```
This safely merges `crsi-mcp` into your `mcp_config.json` (with an automatic backup first) and refreshes the global `always_on` CRSI protocol rule.

### Step 4 — Verify Everything in 2 Seconds
```bash
python eval_suite/eval.py --fast-only --card
```
Expected: `VERDICT: PASS (3/3 checks, score=1.000)`.

### Step 5 — Initialize Your Own Project & Open `crsi-ui`
```bash
cd /path/to/your-project
crsi-init . --gitignore-convo-log
crsi-ui
```
Open the printed `http://127.0.0.1:8765/?token=...` URL in your browser and click the **Visual Guide** tab if you want a 1-minute annotated tour of every screen!

---

## 3. Using `crsi-kit` Across Multiple Project Folders

Think of `crsi-kit` as a **shared toolbox** installed once on your PC, while each project folder has its own private notebook:

```text
Your PC (install crsi-kit ONCE)
 ├── ~/.crsi/                      <-- SHARED PERSONAL BRAIN (never committed to Git)
 │    ├── lessons.jsonl            <-- Cross-project stack lessons
 │    ├── global_rules.jsonl       <-- Human-approved verified rules
 │    ├── gists.jsonl              <-- Short <=400-char takeaways across chats
 │    ├── conversations.jsonl      <-- Private Layer C Session Notes
 │    └── sessions/<repo_hash>/    <-- HMAC tamper-proof controller state per repo
 ├── Project_A/  --> run `crsi-init .` once (own sim_ledger.json + eval_suite/eval.py)
 ├── Project_B/  --> run `crsi-init .` once (own sim_ledger.json + eval_suite/eval.py)
 └── Non-Git folder --> `crsi_orient` or `crsi-status --global` (0 stray files created!)
```

Run multiple studios simultaneously on different ports if needed:
```bash
crsi-ui --project-dir /path/to/Project_A --port 8765
crsi-ui --project-dir /path/to/Project_B --port 8766
```

---

## 4. When & How the Verified Memory Scoreboard Populates

New users often wonder: *"Why does the Verified Memory Scoreboard show `Unscored (null)` and `mcp_events_attached: false` at first?"*

**Because `crsi-kit` refuses to invent fake scores.** Here is the exact 4-step lifecycle:

1. **Initial state (`Unscored (null)`):** Every new rule and episode starts with `verified_score = null`, excluded from Fleet Avg/Median so new memories never skew real metrics.
2. **Retrieve before editing:** Your AI calls `crsi_retrieve` via `crsi-mcp` (writing a local trace line into `.crsi_local/retrieval_trace.jsonl`).
3. **Evaluate real tests via `crsi-run`:** When `crsi-run evaluate` or `crsi-run worktree evaluate` finishes, Python automatically attributes the real test pass/fail verdict to the retrieved memory IDs and appends a **SHA-256 hash-chained** entry to `.crsi_local/memory_outcomes.jsonl`. The badge flips to **`mcp_events_attached: true`** and live scores (`0–100` Wilson lower-bound) appear!
4. **Graduate to Living 2-Tier Skills (`crsi-sim skill`):** Recurring `Accepted`/`Rejected` ledger patterns auto-compile into portable **Tier-1 workflow skills** (`crsi_skills/workflows/`), while deterministic helpers graduate via isolated `unittest` + SHA-256 read-only locks into **Tier-2 hardened Python skills** (`crsi_skills/`). Use `crsi-sim taste show|set` for persistent cross-window preferences (`<= 200` tokens), `crsi-sim skill external --query "<topic>"` for reference-only external skill lookup, and `crsi-sim handoff save` for copy-paste next-window prompts.

---

## 5. Complete Dashboard Navigation Guide (`crsi-ui` — 6 Tabs, Dark & Light Themes)

<!-- V100_USER_GUIDE_SCREENSHOTS:START -->
**Live Verified Memory Scoreboard (`Overview & Learning` — Dark Theme)**
![CRSI Studio — Live Verified Memory Scoreboard](../screenshots_images/crsi_ui_overview_dark_v100.png)

**Built-In Visual Guide (`Visual Guide` Tab — Numbered Callouts &amp; Plain-English Examples)**
![CRSI Studio — Built-In Visual Guide](../screenshots_images/crsi_ui_visual_guide_dark_v100.png)

**Zero-Token Code Map (`Code Map` Tab — Live Python AST &amp; Plan Roadmap)**
![CRSI Studio — Code Map](../screenshots_images/crsi_ui_codemap_dark_v100.png)

**6-Node Safety Loop &amp; Pre-Edit Risk Check (`Full Controls &amp; Memory` Tab)**
![CRSI Studio — Full Controls and Safety Pipeline](../screenshots_images/crsi_ui_controls_or_proof_dark_v100.png)
<!-- V100_USER_GUIDE_SCREENSHOTS:END -->

### Top Bar Controls (Always Visible)
- **Everyday View / Developer Details:** Switch between calm plain-English summaries and deeper diff/JSON telemetry.
- **Hide Local Path (`?demo_header=1`):** Masks your local OS path in the top header (`workspace: ./ProjectName (privacy-safe header)`) so screenshots never expose personal usernames.
- **Dark Theme / Light Theme:** WCAG AA high-contrast palettes in both modes, 100% offline with zero external CDNs.
- **Inline `?` Explainers:** Click any **`?`** button next to a card header for an instant plain-English popup (*What am I looking at? · Good vs. Warning · When It Updates*) plus a 1-click jump straight into **Visual Guide**.

### The 6 Studio Tabs

| Tab | Plain-English Purpose | What You See & Do Inside |
| :--- | :--- | :--- |
| **1. Overview & Learning** | *"Is the project healthy, and which memories/skills actually help pass tests?"* | 5-line Quick Workspace Health Check, Live Learning Monitor (10-run pass/rollback & non-recurrence trends, honest `null` provider cost badges), **Verified Memory Scoreboard** (`mcp_events_attached`, SHA-256 chain, Wilson score bars), **Living Skills, Compile Queue, External Router & User Taste (Plan 13)** panel, Recent Runs table, Active Guardrails, and Short Takeaways (Gists). |
| **2. Proof & Approvals** | *"Show me auditable proof and let me approve shared rules."* | Auditable paired scorecards (counting timeouts as failures, never dropping runs), Human Approval Queue (`Approve` / `Reject` cross-project rules with a note), and 1-click Data Ownership (`Inspect` / `Export` / `Supersede` / `Delete`). |
| **3. Code Map** | *"If I edit this file, what else might break?"* | Zero-token live Python AST dependency diagram, Plan 0–12 progress roadmap, 4-color Pareto boundaries (`Leaf/Safe`, `Core Hub`, `Monolith >500L`, `Circular`), click-to-inspect blast radius, and SVG/HTML export. |
| **4. Session Notes** | *"Why did we make that decision last week?"* | Searchable Layer C human decision log (`Insight`, `Facts`, `80/20 Pareto`, `5W1H`, `thinking_effort`) across `This Project Only` or `All Projects`, kept completely outside AI prompt bloat. |
| **5. Full Controls & Memory** | *"Let me watch the live safety loop and check edit risk."* | Live 6-node safety pipeline via SSE, Step Inspector, live before/after file diffs, interactive **Pre-Edit Risk Check** (`/api/advise`), and BM25 search across local + global lessons. |
| **6. Visual Guide** | *"Explain every panel visually with examples!"* | Annotated tour of all 6 tabs with numbered callouts (`1–4`), plain-English meanings, **What Good vs. Warning Looks Like**, exact **When It Updates** triggers, and 1-click tab jump buttons. |

---

## 6. Daily 80/20 Workflow & Quick Troubleshooting

**Daily loop (4 habits):**
1. Start every new chat by pasting **Box 0** from `START_PROMPT.md` (calls `crsi_orient` + `crsi_retrieve`).
2. Review the AI's plain-English plan + `crsi_advise` risk check before saying `"Go"`.
3. Let your AI run `crsi-run snapshot` (1–2 files) or `crsi-run worktree start` (new / 3+ files) → `evaluate [--auto-commit]`.
4. Commit `sim_ledger.json` + `SIM_LEDGER.md` alongside code (or pass `--auto-commit` for scoped `git commit --only`), and distill 1–2 short gists at session end.

**Parallel agent windows (disjoint worktrees + scoped auto-commit):**
```bash
# Window A
crsi-run worktree start --session track-a --owned-paths src/player/ --eval-cmd "python eval_suite/eval.py"
crsi-run worktree evaluate --session track-a --auto-commit --problem-id TRACK_A --model "<model>" --rationale "..." --predicted "..."

# Window B (simultaneously, same repo)
crsi-run worktree start --session track-b --owned-paths src/enemies/ --eval-cmd "python eval_suite/eval.py"
crsi-run worktree evaluate --session track-b --auto-commit --problem-id TRACK_B --model "<model>" --rationale "..." --predicted "..."
```
*(Each session gets its own detached worktree, HMAC controller record, overlap/scope enforcement, and scoped `git commit --only` that never touches unrelated staged files or pushes.)*

**Plan 13 Living Skills, Taste & Handoff quick checks (`< 15s`):**
```bash
crsi-sim taste show                     # Compact cross-window style & verification rules (<= 200 tokens)
crsi-sim skill list --tier all          # Tier-1 workflows (crsi_skills/workflows/) + Tier-2 hardened skills
crsi-sim skill lifecycle                # ACT-R activation + Wilson utility + why_state explanations
crsi-sim skill external --query "grill" # Reference-only external SKILL.md router (zero copied code)
crsi-sim handoff show                   # Copy-paste next-window baton prompt (.crsi_local/handoff.json)
```

| Symptom | Plain-English Cause | Exact Fix |
| :--- | :--- | :--- |
| Scoreboard says `Unscored (null)` & `mcp_events_attached: false` | No `crsi_retrieve` + `crsi-run` cycle has run yet in this project. | Run `crsi-setup --install-mcp`, then call `crsi_retrieve` before a `crsi-run` cycle. |
| Windows PowerShell errors on `&&` | Windows PowerShell 5.1 uses `;` instead of `&&`. | Use `;` or run commands one by one. |
| `ExecutionPolicyError` on shell eval commands | Default `host-argv` blocks shell metacharacters (`&&`, `\|`, `;`). | Use a direct `argv` command (`python eval_suite/eval.py`) or pass `--trusted-exec`. |
| `test_tampered` / `evaluator_tampered` | You intentionally modified an evaluator or protected test during a run. | Pass `--allow-eval-change` to `crsi-run evaluate` / `worktree evaluate`. |
| `Run Safety Check` shows red Step 5 next to green Step 6 (`Accepted`) | **Run Safety Check** is a standalone Studio check; Step 6 shows the last completed `crsi-run` cycle. Heavy parallel tests can also occasionally flake on Windows while `crsi-ui` polls. | Check the `[failed: ...]` label in Step 5 or run `python eval_suite/eval.py --fast-only --card` / re-run the single failed test module to confirm. |
| Need full CLI flags, math, or schemas | Moved out of beginner guides to keep them calm. | Open **[TECHNICAL_REFERENCE.md](TECHNICAL_REFERENCE.md)** or **[GLOSSARY.md](GLOSSARY.md)**. |
