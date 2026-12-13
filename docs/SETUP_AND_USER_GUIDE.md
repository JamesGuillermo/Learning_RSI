# `crsi-kit` — Complete PC Setup & User Guide (Feynman + Meta-Learning + Pareto 80/20 Edition)

> **Who this guide is for:** Anyone setting up `crsi-kit` on a fresh Windows, macOS, or Linux PC — whether you are a solo builder, a researcher, or the creator moving to another machine to test and gather real-world insights.
> **Zero-dependency guarantee:** Core `crsi-kit` runs on **100% Python 3.11+ standard library** (plus built-in SQLite). No paid APIs, no Docker required, no cloud lock-in.

---

## 1. The Pareto 80/20 Mental Model (Read This in 2 Minutes)

**Pareto Principle (80/20 Rule):** 20% of the commands and ideas in `crsi-kit` give you 80% of the real-world payoff. You do **not** need to memorize 50 CLI flags to get immediate value.

### The 5 Things That Deliver 80% of the Value

| # | Command | Plain-English (Feynman) Meaning | Technical Term |
| :-: | :--- | :--- | :--- |
| **1** | `crsi-init .` | Give this project a notebook (`sim_ledger.json`), a local referee (`eval_suite/eval.py`), and a rule sheet (`AGENTS.md`). | Project Scaffolding & Harness Bootstrap |
| **2** | `crsi-status --query "<task>" --context-budget 800` | Hand a new AI chat a 1-page cheat sheet of past wins, past mistakes, and active rules — instead of pasting 50,000 tokens of history. | Context-Budgeted BM25 Unified Memory Retrieval |
| **3** | `crsi-sim advise --target <file> --rationale "<plan>"` | Ask the system *"Have we already tried this and failed?"* **before** touching any file. | Pre-Edit Risk & Duplicate-Rejection Advisor |
| **4** | `crsi-run snapshot` / `crsi-run worktree start` | Put a safety net under your edit. If the referee says the edit broke something, undo it automatically and write down *why* so no AI repeats it. | Reversible Execution Loop (Proposer → Evaluator → Selector) |
| **5** | `crsi-ui` | Open a 100% local dashboard in your browser (`http://127.0.0.1:8765`) to see if your AI is actually learning, inspect diffs, and approve rules. | Local Web Studio (Executive Dashboard, Proof UI, Arch Map) |

---

## 2. Meta-Learning & Feynman Glossary (Every Technical Term Explained Simply)

**Meta-Learning ("Learning How to Learn"):** Instead of just asking an AI to fix one bug, you build a **feedback loop** that remembers *which strategies worked*, *which mistakes failed*, and *when a rule has an exception*.

Below is every major technical term in `crsi-kit`, explained with the **Feynman Technique** (as if teaching a smart friend in plain English first, followed by the exact technical definition):

### 1. CRSI (Continual Recursive Self-Improvement)
- **Feynman (Plain English):** Think of a chef keeping a recipe journal. Before changing a dish, the chef checks the journal for past flops, tries one small tweak, tastes it against a strict checklist, keeps the tweak only if it's better (or doesn't break anything), and writes down the result.
- **Technical:** An external closed-loop controller (`Proposer → Evaluator → Selector`) around stateless AI coding agents. It does **not** retrain LLM weights; it improves outcomes across sessions through structured external memory and fail-closed verification.

### 2. SIM (Self-Improvement Memory — `sim_ledger.json` & `SIM_LEDGER.md`)
- **Feynman (Plain English):** Your project's black-box flight recorder. Every attempt—whether it **Accepted** (worked) or **Rejected** (failed and auto-reverted)—is logged with what was tried, why, and what actually happened.
- **Technical:** Append-only JSON ledger (`schema v1.2`) storing structured episodes (`SIM-0001`, `SIM-0002`, ...) with `problem_id`, `verdict`, `baseline_score`, `candidate_score`, `failure_signatures`, `blocking_failures`, and `env_context`, auto-rendered to human-readable `SIM_LEDGER.md`.

### 3. Fail-Closed Evaluator Contract (`crsi.eval.v1`)
- **Feynman (Plain English):** A strict sports referee. If the referee's microphone cuts out, the scoreboard glitches, or a player tries to tamper with the rulebook mid-game, the play is automatically **rejected**—never assumed to be a win.
- **Technical:** Strict JSON evaluation schema (`crsi.eval.v1`) enforcing finite scores, explicit `passed`/`blocking_failures`, SHA-256 anti-tamper hashing of evaluator scripts and protected tests, and explicit `--allow-eval-change` opt-in when intentionally editing tests or evaluators.

### 4. Execution Trust Boundary (`host-argv` vs `--trusted-exec` vs `--sandbox`)
- **Feynman (Plain English):** Three levels of safety gloves when running test commands:
  - `host-argv` (default): Runs a single command directly without letting shell tricks (`;`, `&&`, `|`) sneak in.
  - `--trusted-exec`: Explicit opt-in when *you* trust the command (required on Windows for shell commands, with a loud banner reminding you there is no OS filesystem/network wall).
  - `--sandbox`: Requires a verified Linux `bubblewrap` (`bwrap`) OS sandbox and **fails closed** (refuses to run, never silently downgrades) if no sandbox is available.
- **Technical:** OS-honest execution policy (`crsi_kit/loop_cli.py` + `crsi_kit/sandbox_adapter.py`) with Win32 Job Object process-tree cleanup, bounded 4 MiB stdout/stderr capture, and tighten-only `pyproject.toml` `[tool.crsi]` precedence.

### 5. Snapshot vs. Isolated Git Worktree (`crsi-run`)
- **Feynman (Plain English):**
  - **Snapshot** (1–2 existing files): Photocopy the 1–2 files before editing. If tests fail, put the photocopies back.
  - **Git Worktree** (new files or 3+ files): Work in a temporary side-room copy of the repo. Only move the finished work into the main room if every test passes.
- **Technical:** HMAC-authenticated out-of-workspace controller session store (`~/.crsi/sessions/<repo_hash>/`), SHA-256 non-target drift detection, and transactional Git worktree promotion with crash-point recovery.

### 6. CoALA 4×3 Memory Architecture (Episodes, Rules, Gists & Layer C Journal)
- **Feynman (Plain English):** Human memory isn't one giant messy folder—it separates *events*, *habits*, *big-picture takeaways*, and *private notes*. `crsi-kit` does the exact same thing across 4 clean buckets:
  1. **Episodic Memory (`sim_ledger.json`):** Specific past runs (*"On Dec 12, edit X failed with error Y"*).
  2. **Procedural Conditional Rules (`crsi_rules.jsonl`):** Proven *When → Do / Avoid / Except* habits backed by real `SIM-XXXX` IDs. Rules also track **exceptions** so the AI doesn't over-apply a rule in the wrong situation.
  3. **Semantic Gists (`$CRSI_HOME/.crsi/gists.jsonl`):** Short (`<= 400` chars) abstract takeaways distilled at the end of a chat (Fuzzy-Trace Theory: keep the gist, drop the raw transcript bloat).
  4. **Layer C Conversation Journal (`$CRSI_HOME/.crsi/conversations.jsonl`):** A private, sanitized human backtracking log (5W1H + Pareto 80/20 + `thinking_effort`). **Never** auto-dumped into AI context (zero token bloat), and **never** committed to Git unless you explicitly choose to.
- **Technical:** Strict `project_private` / `global_candidate` / `global_verified` authority firewall (`crsi_kit/promotion_firewall.py`), SQLite FTS5/BM25 unified index (`.crsi_index.sqlite`, rebuildable from canonical JSON/JSONL files), and deterministic salience decay.

### 7. Local Web Studio (`crsi-ui`) — Live Learning Monitor, Proof UI & Architecture Map
- **Feynman (Plain English):** Your mission-control dashboard running 100% offline on your own PC:
  - **Executive Dashboard & Live Learning Monitor:** Plain-English health card showing whether the system is actually improving (separating Code vs. Docs, never faking missing numbers—unknown telemetry stays `null`).
  - **Proof UI & Human Approval Queue:** Inspect benchmark scorecards, audit evidence tiers, and approve/reject candidate rules before they become global habits.
  - **Architecture Map:** Zero-token live diagram of how your Python files connect, highlighting circular imports and blast radius.
- **Technical:** Stdlib `http.server` bound to `127.0.0.1` with per-session `X-CRSI-Token` authentication, Host/Origin/Fetch-Metadata CSRF & DNS-rebinding guards, zero external CDNs, and live SSE updates.

---

## 3. Step-by-Step PC Setup Guide (Fresh Machine — Windows, macOS, Linux)

Follow these exact steps to get `crsi-kit` running on a brand-new PC in **under 5 minutes**.

### Step 1 — Check Prerequisites

Open your terminal (**PowerShell** on Windows, **Terminal** on macOS/Linux) and verify Python `3.11+` and Git:

```bash
python --version   # Must be Python 3.11, 3.12, or 3.13
git --version      # Any modern Git (2.30+)
```

> **Windows tip:** If `python` isn't found, install Python 3.12 or 3.13 from [python.org](https://www.python.org/downloads/) and check **"Add python.exe to PATH"** during setup.

### Step 2 — Clone the Repository

Choose a clean folder on your PC (avoid deeply nested cloud-sync paths if you want fastest Git worktree speed, though OneDrive works too):

```bash
git clone https://github.com/JamesGuillermo/Learning_RSI.git
cd Learning_RSI
```

### Step 3 — Install `crsi-kit` in Zero-Dependency Editable Mode

Recommended: create and activate a virtual environment first (or install into your user Python):

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --no-deps --no-build-isolation -e .
```

**macOS / Linux (bash/zsh):**
```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --no-deps --no-build-isolation -e .
```

*(Optional — only if you want `scikit-learn` ML risk calibration on ledgers with 25+ entries: `python -m pip install -e ".[ml]"`)*

### Step 4 — Verify Your Installation (30-Second Health Check)

Run these commands to confirm every CLI entry point and fast self-check works on your PC:

```bash
crsi-status --help
crsi-run --help
crsi-sim --help
crsi-ui --help
python eval_suite/eval.py --fast-only --card
```

You should see:
`VERDICT: PASS (3/3 checks, score=1.000)`

### Step 5 — Launch the Local Web Studio (`crsi-ui`)

See the live dashboard on your own machine immediately:

```bash
crsi-ui
```

Open the printed `http://127.0.0.1:8765/?token=...` link in your browser. Explore:
- **Executive Dashboard** (plain-English Live Learning Monitor & Code vs. Docs metrics)
- **Proof & Approval** (auditable scorecards & rule promotion queue)
- **Architecture Map** (zero-token live dependency graph of the codebase)
- **Conversation Journal** (Layer C human backtracking view)

Press `Ctrl+C` in the terminal to stop the server when done.

### Step 6 — Use `crsi-kit` on Your *Own* Project (On Any PC)

Navigate to any existing or new project folder and initialize it once:

```bash
cd /path/to/your-project
crsi-init . --gitignore-convo-log
```

*(Optional: If you use Antigravity IDE globally, run `crsi-setup --install-antigravity` once per PC.)*

What `crsi-init .` creates safely (non-destructively):
- `sim_ledger.json` + `SIM_LEDGER.md` (your project's SIM diary)
- `eval_suite/eval.py` (starter local evaluator tailored to your detected stack)
- `START_PROMPT.md` (copy-paste **Box 0** at the start of every new AI chat!)
- `AGENTS.md` (teaches your AI coding agent the mandatory CRSI+SIM loop)

---

## 4. Using `crsi-kit` Across Multiple Project Folders (One Install, Unlimited Projects)

**Feynman Mental Model:** Think of `crsi-kit` like a **shared toolbox** installed once in your garage, while each project folder is its own **workbench** with its own private notebook.

```text
Your PC (install crsi-kit ONCE via pip install -e . --no-deps --no-build-isolation)
 │
 ├── ~/.crsi/                           <-- SHARED PERSONAL BRAIN (never committed to Git)
 │    ├── lessons.jsonl                 <-- Cross-project stack lessons (global_candidate)
 │    ├── global_rules.jsonl            <-- Human-approved verified rules (global_verified)
 │    ├── gists.jsonl                   <-- Short <=400-char takeaways across all chats
 │    ├── conversations.jsonl           <-- Private Layer C Session Notes (All Projects)
 │    └── sessions/<repo_hash>/         <-- Tamper-proof controller state per project
 │
 ├── Project_A/ (e.g. Web App)          <-- Run `crsi-init .` once inside Project_A
 │    ├── sim_ledger.json + SIM_LEDGER.md
 │    ├── eval_suite/eval.py            <-- Project A's own referee
 │    └── AGENTS.md + START_PROMPT.md
 │
 ├── Project_B/ (e.g. Python CLI)       <-- Run `crsi-init .` once inside Project_B
 │    ├── sim_ledger.json + SIM_LEDGER.md
 │    ├── eval_suite/eval.py            <-- Project B's own referee
 │    └── AGENTS.md + START_PROMPT.md
 │
 └── Project_C/ (e.g. Research Notes)   <-- Even outside Git: `crsi-status --global`
```

### Step-by-Step: Adding a 2nd, 3rd, or 10th Project Folder

1. **Do NOT reinstall `crsi-kit`.** Once installed on your PC (Step 3 above), `crsi-init`, `crsi-status`, `crsi-sim`, `crsi-run`, and `crsi-ui` work from **any** folder.
2. **Initialize each new project folder once:**
   ```bash
   cd /path/to/Project_B
   crsi-init . --gitignore-convo-log
   ```
3. **Use `crsi-status` with cross-project memory:**
   - Inside `Project_B`, running `crsi-status --query "<task>" --context-budget 800` automatically reads `Project_B`'s own `sim_ledger.json` **plus** relevant cross-project lessons, global rules, and gists from `~/.crsi/`!
   - Working in a non-Git folder (e.g., brainstorming or research)? Run `crsi-status --global --query "<topic>"` — it searches your personal `~/.crsi/` brain and leaves **0 stray files** in that folder.
4. **Open the Dashboard for a specific project folder:**
   ```bash
   # Option A: cd into the folder and run crsi-ui
   cd /path/to/Project_B
   crsi-ui

   # Option B: point directly from anywhere (or run 2 dashboards on different ports!)
   crsi-ui --project-dir /path/to/Project_A --port 8765
   crsi-ui --project-dir /path/to/Project_B --port 8766
   ```
5. **Keep two projects safely locked:** Each project gets its own isolated session lock and out-of-workspace HMAC controller directory (`~/.crsi/sessions/<repo_hash>/`), so running `crsi-run` in `Project_A` never interferes with `Project_B`.

---

## 5. Complete Dashboard Navigation Guide (`crsi-ui` — Local Web Studio)

Run `crsi-ui` inside any initialized project folder and open the printed `http://127.0.0.1:8765/?token=...` URL. Everything runs **100% locally** with zero external CDNs.

### Top Bar Controls (Always Visible)
- **Theme Toggle (Light / Dark):** Switch between Dark ComfyUI Studio theme and Light mode anytime.
- **View Complexity (Plain English / Technical):** Toggle between calm Feynman plain-English cards and deeper technical telemetry.
- **Session Token Security (`?token=...`):** Every read/write API call requires your per-session `X-CRSI-Token` (blocking unauthorized local websites from reading your dashboard).

### The 5 Studio Tabs (Exact Names & When to Use Each)

| Tab Name | Plain-English Purpose (Feynman) | What You See & Do Inside |
| :--- | :--- | :--- |
| **1. Overview & Learning** *(Executive Dashboard)* | *"Is my AI actually getting better, or just repeating mistakes?"* | **Default landing tab.** Shows the **Live Learning Monitor** (5-line Health Card, **Code-Only** vs. **Docs** Acceptance Rate, Repeat Rejections, Honest Post-Hoc Fixes, Context Tokens Saved, pure-SVG trend charts, and Active Conditional Rules). Unknown metrics stay honestly `null` (never faked as `0`). |
| **2. Proof & Approvals** *(Proof & Governance)* | *"Show me the receipts, and let me approve new global habits."* | **Auditable Scorecards** (inspect `mechanism_test`, `held_out_repeated_runs`, and `paired_human_trial` results with raw `numerator/denominator` counts) + **Human Approval Queue** (review candidate rules with their `SIM-XXXX` provenance and click **Approve** or **Reject** before anything enters `global_verified`). |
| **3. Code Map** *(Architecture Map)* | *"If I edit this file, what else could break?"* | **Zero-token live AST diagram** of your Python modules grouped by subsystem, showing directed import arrows, **Circular** warnings, **Leaf / Safe** badges, and **blast radius** (`Depends on` / `Used by`). Export offline SVG or standalone HTML snapshots with 1 click. |
| **4. Session Notes** *(Conversation Journal — Layer C)* | *"What did I decide last Tuesday, and why?"* | Human-readable backtracking view of your sanitized Layer C turns (`What?`, `Insight`, `Pareto 80/20`, `5W1H`, and `thinking_effort`). Switch between **`This Project`** and **`All Projects`**, search by keyword, or export to Markdown/CSV. |
| **5. Full Controls & Memory** *(Pipeline Classic)* | *"Let me inspect the live safety pipeline, diffs, and raw memory."* | The classic **6-node ComfyUI safety pipeline** (live SSE updates during `crsi-run`), **Before/After File Diffs**, **BM25 Memory Search** across local + global entries, and the interactive **Pre-Edit Risk Advisor** (`/api/advise`). |

---

## 6. The Daily 80/20 Workflow (How to Actually Use It Day-to-Day)

Once set up, your daily workflow is just **4 habits**:

1. **Start of every new AI chat (or model switch):**
   Paste **Box 0** from `START_PROMPT.md` (or ask your AI to run `crsi-status --query "<your task>" --context-budget 800`).
2. **Before any code change:**
   Have the AI share a plain-English plan, run `crsi-sim advise --target <files> --rationale "<plan>"`, and wait for your `"Approved"`.
3. **During the edit (guarded loop):**
   - For **1–2 existing files**: `crsi-run snapshot --target <file> --trusted-exec --eval-cmd "<your eval>"` → edit → `crsi-run evaluate ...`
   - For **new or 3+ files**: `crsi-run worktree start --trusted-exec --eval-cmd "<your eval>"` → edit inside worktree → `crsi-run worktree evaluate ...`
4. **End of session (capture the learning):**
   - Commit `sim_ledger.json` + `SIM_LEDGER.md` alongside your code.
   - Distill 1–2 short takeaways via `crsi-sim gist add --kind principle --source-mode chat_distill --summary "..."`.
   - Keep `CONVERSATION_LOG.md` local (gitignored) for your own backtracking.

---

## 7. Gathering Real-World Insights Across Multiple PCs

Because `crsi-kit` is currently in **Horizon-1 Dogfooding & Real-World Testing** (see [docs/HORIZON1_PROGRESS_SNAPSHOT.md](HORIZON1_PROGRESS_SNAPSHOT.md)), using it on another PC is one of the highest-leverage ways to discover real UX friction and improvements!

### What to Observe & Log While Using It on Another PC
1. **Setup friction:** Did any command fail or feel confusing on a fresh OS/Python version?
2. **False-positive / noisy warnings:** Did `crsi-sim advise` or `crsi-status` surface unhelpful rules or miss an obvious past mistake?
3. **Web Studio clarity:** In `crsi-ui`, is every chart, badge, and metric immediately understandable without reading code?
4. **Real task speed & reliability:** Did the snapshot/worktree loop catch a real regression, or did it slow you down unnecessarily?

### How to Record Insights Cleanly
- **Quick personal takeaway (works even outside Git repos):**
  ```bash
  crsi-sim gist add --kind research_note --source-mode manual --summary "On PC-2: <what worked or felt clunky>" --concepts ux dogfooding
  ```
- **Detailed turn-by-turn reflection (private, local Layer C):**
  ```bash
  crsi-sim convo add --prompt "PC-2 dogfooding session" --insight "<key finding>" --facts "<what happened>" --pareto "<highest-leverage improvement>" --thinking-effort medium --sync-md
  ```
- **Isolating experiments (never pollute your real `~/.crsi/`):**
  Set `CRSI_HOME=/tmp/test_crsi_home` (or `$env:CRSI_HOME = "$env:TEMP\test_crsi_home"` on Windows PowerShell) whenever testing experimental runs.

---

## 8. Quick Troubleshooting

| Symptom | Plain-English Cause | Exact Fix |
| :--- | :--- | :--- |
| Windows PowerShell errors on `&&` | Windows PowerShell 5.1 does not support `&&` chaining. | Use `;` instead of `&&` (or run commands one by one). |
| `ExecutionPolicyError` on Windows `crsi-run` | Windows has no `bwrap` OS sandbox; shell commands require explicit opt-in. | Pass `--trusted-exec` to `crsi-run snapshot` / `crsi-run worktree start`. |
| `test_tampered` / `evaluator_tampered` | You intentionally edited a test file or `eval_suite/eval.py` during a `crsi-run` cycle. | Pass `--allow-eval-change` to `crsi-run evaluate` / `crsi-run worktree evaluate`. |
| AI agent doesn't follow CRSI rules after `crsi-init` | The IDE only reads updated `AGENTS.md` when a **new chat** starts. | Open a fresh chat window and paste **Box 0** from `START_PROMPT.md`. |
| Need to upgrade an older clone on another PC | New code + ledger schema updates. | Run `git pull`, `python -m pip install --no-deps --no-build-isolation -e .`, and `crsi-sim upgrade` (see [docs/UPGRADE_GUIDE.md](UPGRADE_GUIDE.md)). |
