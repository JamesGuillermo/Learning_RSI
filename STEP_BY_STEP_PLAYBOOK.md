# Complete Setup Guide, Step-by-Step Playbook & Workflow (`crsi-kit v1.0.0`)

> **Want the 2-minute overview or fresh PC guide first?** Start with **[README.md](README.md)** or **[docs/SETUP_AND_USER_GUIDE.md](docs/SETUP_AND_USER_GUIDE.md)**. Looking for deep CLI flags, schemas, Wilson scoring math, or MCP JSON-RPC specs? See **[docs/TECHNICAL_REFERENCE.md](docs/TECHNICAL_REFERENCE.md)**. Use this playbook below for stack-specific recipes (Sheets/Apps Script, Full-Stack Web, Gmail/Calendar, Drive/Docs/Slides, Colab, WSL).

> **Feeling overwhelmed? Start with Part 1 only (takes 2 minutes).**  
> You do **not** need to memorize every command in Parts 4 and 5 — your AI assistant runs them for you once you paste `START_PROMPT.md`.

---

## Part 1: The Only 3 Things You Actually Do

### 1. One-Time PC Setup *(run once on each computer — Python 3.11+, zero dependencies)*
```bash
git clone https://github.com/JamesGuillermo/Learning_RSI.git
cd Learning_RSI
pip install -e . --no-deps --no-build-isolation
crsi-setup --install-mcp
```
*(Optional: also run `crsi-setup --install-antigravity` for global Antigravity skills. No terminal or code editor at all? Jump straight to **[Work Type F: Non-Coder Mode](#work-type-f-zero-code--non-coder-mode-google-sheets--gemini-web-only)** below!)*

### 2. One-Time Project Setup *(run once inside any project folder)*
```bash
crsi-init .
```
This creates 4 files in your project folder:
- **`START_PROMPT.md`** — your copy-paste prompts (Box 0, Box 1, Box 2).
- **`SIM_LEDGER.md` + `sim_ledger.json`** — your project Diary (versioned in Git so every chat, model, and PC shares it).
- **`eval_suite/eval.py`** — your automatic safety check.
- **`AGENTS.md` + IDE rules** — sticky notes so Antigravity, VS Code Copilot, and Cursor automatically follow CRSI + SIM.

*(Optional: add `--hooks` to install a gentle warn-only Git pre-commit reminder whenever code changes without a Diary entry.)*

### 3. Every New Chat or Model Switch *(Just Copy-Paste!)*
1. **Start of chat:** Open `START_PROMPT.md` and paste **Box 0 (Orientation Ritual)** into your AI chat.
   - The AI runs `crsi-status`, reads past `Rejected` mistakes, checks for unfinished backups, and summarizes in 5 bullets **without editing anything**.
2. **Give your goal:** Explain what you want in plain English and ask for a **plan first** (Box 1).
3. **Approve one step at a time:** Say *"Approved: Step 1 only."* The AI handles snapshots, edits, checks, auto-undo on failures, and Diary logging for you.
4. **End of chat:** Paste **Box 2 (Session-End Checklist)** so your Diary (`sim_ledger.json` + `SIM_LEDGER.md`) is committed alongside your code.

*(Want to watch the AI work visually? Run **`crsi-ui`** to open the free 6-tab local Studio at `http://127.0.0.1:8765`, including the live **Verified Memory Scoreboard** — populates automatically once `crsi_retrieve` via `crsi-mcp` precedes `crsi-run` — and the built-in **Visual Guide** tab with inline `?` explainers!)*

---

## Part 2: Overall System Workflow (Big Picture)

Here is what happens every time you use `crsi-kit` — **the left side is what you do; the right side is what runs automatically**:

```text
  WHAT YOU DO (4 Easy Steps)            WHAT CRSI-KIT DOES AUTOMATICALLY
  ──────────────────────────            ────────────────────────────────
  1. Paste Box 0 in a new chat   ───▶   crsi-status --query "<task>" --context-budget 800
                                        • Reads SIM Diary + BM25 search + cross-project lessons
                                        • Flags pending snapshots/worktrees & past Rejected traps

  2. Describe goal & approve     ───▶   crsi-sim advise --target <files> --rationale "<plan>"
     plain-English plan                 • Scores edit risk (low / medium / high) BEFORE edits
                                        • Warns on sensitive paths, hotspots & past rejections

  3. Say "Approve Step 1"        ───▶   crsi-run snapshot (1-2 files) OR crsi-run worktree (new/3+ files)
                                        • Saves clean backup / isolated Git worktree
                                        • Blocks repeated/paraphrased bad ideas & eval tampering
                                        • Runs Tier 1 fast check + full check with hard security gates
                                        • Keeps verified improvements OR auto-reverts regressions
                                        • Logs Accepted & Rejected entries to sim_ledger.json v1.2

  4. Paste Box 2 at session end  ───▶   crsi-sim log-check + git commit (code + sim_ledger.json)
                                        • Optional: crsi-sim promote <SIM-id> graduates proven rules
                                          into AGENTS.md so future models inherit them automatically
```

---

## Part 3: Choose ONLY Your Type of Work

Skip everything that doesn't match what you're building today!

### Work Type A: Google Sheets + Apps Script (`Code.gs`, Formulas, Trackers)
1. Run `crsi-init .` in your project folder (auto-detects `apps_script`).
2. Check `Code.gs` safely before touching your real Sheet:
   ```bash
   python path/to/Learning_RSI/workflows/sheets_appscript/eval.py
   ```
3. Paste Box 0 from `START_PROMPT.md` and ask your AI to improve `Code.gs` one tested step at a time.
4. When verified, copy `Code.gs` into **Extensions → Apps Script** (or run `clasp push`).

### Work Type B: Full-Stack Web Apps (`TypeScript`, `Next.js`, `Firebase`, `Supabase`, `Convex`, `Vercel`)
1. Run `crsi-init .` in your repo (auto-detects stacks, package manager, and test runner).
2. Run the security guardrail check anytime (catches leaked keys, open `firestore.rules`, client-side Supabase secrets):
   ```bash
   python path/to/Learning_RSI/workflows/fullstack_web/eval_stack.py --project-dir .
   ```
3. Paste Box 0 from `START_PROMPT.md`. Let your AI run `crsi-sim advise` before touching auth/rules/SQL, and use `crsi-run worktree` for multi-file refactors.

### Work Type C: Gmail + Google Calendar (Inbox & Schedule Cleanup)
1. Edit `workflows/gmail_calendar/triage_rules.json` (keep `"auto_send": false` so AI creates **drafts only**).
2. Verify with `python workflows/gmail_calendar/eval.py`.
3. Paste the **Antigravity Daily Triage Prompt** from `workflows/gmail_calendar/WORKFLOW.md`.

### Work Type D: Google Drive + Docs + Slides (Reports & Decks)
1. Verify the slide-density builder: `python workflows/drive_docs_slides/eval.py`.
2. Ask Antigravity to convert your notes via `workflows/drive_docs_slides/pipeline_builder.py`, check with `eval.py`, and upload via `gdrive`.

### Work Type E: Python + Google Colab (`.ipynb` Notebooks)
1. Write Python with `# %% [markdown]` and `# %%` cell markers (see `workflows/colab_notebooks/starter_crsi_analysis.py`).
2. Test every cell locally in 1 second: `python workflows/colab_notebooks/eval.py`.
3. Build `.ipynb`: `python workflows/colab_notebooks/notebook_builder.py your_script.py --out your_notebook.ipynb`.

### Work Type F: Zero-Code / Non-Coder Mode (Google Sheets + Gemini Web Only)
*Best for teammates who never open a terminal or code editor.*

Open **[non_coder_pack/README_NON_CODERS.md](non_coder_pack/README_NON_CODERS.md)**:
1. Import `non_coder_pack/SIM_Master_Ledger_Template.csv` into a Google Sheet named `SIM_Master_Ledger`.
2. *(Optional)* Paste `non_coder_pack/Apps_Script_Starter.gs` into **Extensions → Apps Script** for a `SIM Diary` menu.
3. Save `non_coder_pack/GEMINI_WEB_START_PROMPT.md` as a Gemini Gem (or paste into `gemini.google.com`).
4. *(Bonus)* Open `crsi_kit/ui_assets/index.html` in any browser and drag-and-drop your exported CSV offline!

---

## Part 4: Upgrading Safely, Using Multiple PCs & Sharing

- **Upgrading `crsi-kit` from any older version (`v0.5 / v0.6 / v0.7 / v0.8 → latest`, zero memory loss):**
  1. In `Learning_RSI`: `git pull && pip install -e . --no-deps --no-build-isolation && crsi-setup --install-antigravity`.
  2. In each project: `crsi-sim upgrade --dry-run` → `crsi-sim upgrade` *(add `--refresh-templates` to update managed IDE protocol blocks while keeping Learned Rules & `eval_suite/eval.py` untouched)*. Never run `crsi-sim init --force` during an upgrade. Full walkthrough: **[docs/UPGRADE_GUIDE.md](docs/UPGRADE_GUIDE.md)**.
- **Moving to another PC (same project):**
  1. `git pull` — `sim_ledger.json` and `SIM_LEDGER.md` travel automatically with your repository.
  2. To avoid entry ID collisions when logging on two PCs offline before syncing, set `CRSI_ID_MODE=multi-device` (generates `SIM-<device>-<ts>-<rand4>` IDs) and combine ledgers anytime with:
     ```bash
     crsi-sim merge path/to/other_sim_ledger.json
     ```
- **Moving cross-project lessons (`~/.crsi/lessons.jsonl`) to a new PC:**
  ```bash
  # On PC 1:
  crsi-sync lessons export --out global_lessons.jsonl
  # On PC 2:
  crsi-sync lessons import --in global_lessons.jsonl
  ```
- **Switching Google Accounts (Personal vs. Work):**
  Private Drive/Sheet IDs live in `~/.crsi/profiles.json` (never committed to Git):
  ```bash
  crsi-setup --profile work --account work@example.com --folder-id <DRIVE_FOLDER_ID> --sheet-id <SHEET_ID> --doc-id <DOC_ID>
  crsi-setup --use-profile work
  ```
- **Sharing lessons publicly with friends (sanitized — always review before sharing):**
  ```bash
  crsi-sync export-community --redact "ClientName" --dry-run   # preview first
  crsi-sync export-community --redact "ClientName"             # write COMMUNITY_LESSONS.md
  ```

---

## Part 5: Optional Power-User Reference (`v1.0.0`)

*Need full JSON schemas, Wilson lower-bound scoring math, MCP JSON-RPC 2.0 tool specs, or execution trust boundaries? See **[docs/TECHNICAL_REFERENCE.md](docs/TECHNICAL_REFERENCE.md)**.*

| Need | Command |
| :--- | :--- |
| **Honest analytics & CSV export (Code vs Docs)** | `crsi-sim metrics --json` · `crsi-sim metrics --csv metrics.csv` *(separates Code-Only vs Docs acceptance rates, honest `post_hoc_fix_count`, and context tokens saved)* |
| **Compact Conversation / Gist Replay export** | `crsi-sim gist export --md` · `crsi-sim gist export --csv gists_replay.csv` *(token-efficient 5W1H replay table without bloated raw transcripts)* |
| **5-line instant workspace health card** | `python eval_suite/eval.py --fast-only --card` *(also available as 1-click refresh in `crsi-ui` Executive Dashboard)* |
| **Start of chat / model switch** | `crsi-status --query "<task>" --context-budget 800` *(unified Episodes + Conditional Rules w/ salience & exceptions + Exploratory Gists)* |
| **Orient outside any code/Git repo** | `crsi-status --global --query "<topic>" --context-budget 600` *(reads `$CRSI_HOME/.crsi/` only; leaves `0` stray files in CWD)* |
| **Search local + global memory (BM25)** | `crsi-sim search "<error or keyword>" --include-global` |
| **Check pre-edit risk before modifying files** | `crsi-sim advise --target <file...> --rationale "<plan>"` |
| **Single-file safe cycle (fast pre-flight + cache)** | `crsi-run snapshot --target <f> --cache-eval` *(auto-loads `[tool.crsi]` `eval_cmd` / `fast_eval_cmd`; pass `--cache-extra-input KEY=VALUE` for extra cache inputs)* → edit → `crsi-run evaluate --problem-id <ID> --model "<your-model>" --rationale "<why>" --predicted "<expected>"` |
| **Multi-file Git refactor (isolated workspace)** | `crsi-run worktree start` *(auto-loads `[tool.crsi]` defaults; optional `--controller-dir <dir>`)* → edit in worktree → `crsi-run worktree evaluate ...` *(add `--verify-against-head-tests` for fail-closed immutable `HEAD` full-closure verification; recover tampered state via `crsi-run abort --from-controller`)* |
| **Configure per-repo defaults & guardrails** | Add `[tool.crsi]` (`eval_cmd`, `fast_eval_cmd`, `protect_tests = true`, `cache_eval = false`) and `[tool.crsi.evaluator]` (`protected_paths = ["fixtures/"]`) to `pyproject.toml` |
| **Graduate a proven lesson into `AGENTS.md`** | `crsi-sim promote SIM-0018 --dry-run` (remove `--dry-run` to apply; rejects `Baseline` & strips Markdown/HTML injections) |
| **Evaluate agent harness (`AGENTS.md`/rules)** | `python -m crsi_kit.harness_eval --project-dir .` *(supports `--executor-cmd`)* |
| **Check unlogged edits / dogfooding coverage** | `crsi-sim log-check` · `crsi-sim log-check --coverage` |
| **Install / remove pre-commit reminder hook** | `crsi-init . --hooks` *(warn-only)* · `crsi-init . --hooks-strict` · `crsi-init . --uninstall-hooks` |
| **Manage provenance-backed Conditional Rules** | `crsi-sim rule propose/list/show/approve/contest/supersede/archive/validate [--json]` *(requires real `SIM-XXXX` refs in `sim_ledger.json`; `--promote-global` exports sanitized active rules to `$CRSI_HOME/.crsi/global_rules.jsonl`)* |
| **Save & recall user-wide Generalized Gists** | `crsi-sim gist add/recall/revise/reinforce/list/show/archive/validate [--json]` *(works anywhere, even outside Git repos; enforces `<= 400`-char Fuzzy-Trace cap & `sanitize_text()` privacy scrubbing)* |
| **Track active roadmap/plan across chat windows** | `crsi-sim plan set --file docs/plans/PLAN.md --phase 3.0` · `crsi-sim plan show` · `crsi-sim plan clear` *(surfaced automatically in `crsi-status` alongside conservative `HEAD` verification freshness)* |
| **Safely upgrade a project from any older version** | `crsi-sim upgrade --dry-run` · `crsi-sim upgrade [--refresh-templates] [--json]` *(auto-backs up before migrating; preserves 100% of SIM memory, Learned Rules, `~/.crsi/*`, and `eval_suite/eval.py`)* |
| **Upgrade an older v1.0/v1.1 ledger to v1.2** | `crsi-sim migrate` |
| **Check risk advisor & ML holdout calibration** | `crsi-sim calibrate` *(compares rule baseline vs experimental temporal ML holdout)* |
| **Prepare, verify & record live cross-model trial** | `python examples/real_transfer_trial/prepare_trial_workspaces.py init/fork-arms/verify-isolation --root <dir>` · `python examples/real_transfer_trial/record_trial.py record/summary/render-results` *(set `CRSI_HOME` & `CRSI_CONTROLLER_DIR` per arm)* |
| **Inspect / clear content-hash eval cache** | `crsi-run cache status` · `crsi-run cache clear` |
| **Launch live local Web Studio** | `crsi-ui` (`http://127.0.0.1:8765`, 100% local & offline-safe; use `crsi-ui --port 8766 --no-open` in WSL) |
| **Log / query / export Conversation Journal (Layer C)** | `crsi-sim convo add ... --sync-md` · `crsi-sim convo list [--all-projects]` · `crsi-sim convo query "<topic>" --limit 3` · `crsi-sim convo export --md CONVERSATION_LOG.md --csv conversations.csv` |
| **Optional `scikit-learn` ML risk scorer (25+ entries)** | `pip install -e ".[ml]"` *(experimental secondary blend; base install stays 100% zero-dep with pure-Python `stdlib_nb` fallback)* |

---

## Step-by-Step: Automatic Conversation Journal (Layer C) & WSL Setup

The **Conversation Journal** (`$CRSI_HOME/.crsi/conversations.jsonl`) is strictly for **human backtracking & learning** — it is **never** dumped into `crsi-status` (zero AI token bloat), automatically replaces personal emails/paths/keys with safe samples (`you@example.com`, `<USER_HOME>`), and shows up in its own **Conversation Journal** tab in `crsi-ui` while keeping **Conversation & Gist Replay** intact.

### A. Enable Automatic Turn Logging on Any Project
1. **New project:** Run `crsi-init .` — it scaffolds `CONVERSATION_LOG.md`, asks whether to add it to `.gitignore` (`--gitignore-convo-log` or `--commit-convo-log` for non-interactive use), and writes **Rule 6** into `AGENTS.md`, `.agents/rules/crsi-sim.md`, `.github/copilot-instructions.md`, and `.cursor/rules/crsi-sim.mdc`.
2. **Existing project (initialized before this update):** Run:
   ```bash
   crsi-sim upgrade --refresh-templates
   ```
   This updates your project's `AGENTS.md` / IDE rules with **Rule 6** (automatic `crsi-sim convo add ... --sync-md` after every substantive turn) without touching your `sim_ledger.json` memory.
3. **Global Antigravity rule & skill (one-time per machine):**
   ```bash
   crsi-setup --install-antigravity
   ```
4. **Start any new agent chat (VS Code Copilot, OpenCode, Cursor, Antigravity):** Paste **Box 0** from `START_PROMPT.md` so the agent reads `AGENTS.md` and begins logging turns automatically going forward.

### B. Using `crsi-kit` Inside WSL (Ubuntu) Alongside Windows
1. **Install inside WSL with `pipx` (Ubuntu PEP 668 blocks global `pip`):**
   ```bash
   sudo apt update && sudo apt install -y pipx
   pipx ensurepath && source ~/.bashrc
   pipx install -e "<PATH_TO_LEARNING_RSI_ON_MNT_C>"
   ```
2. **Launch CRSI Studio from WSL without colliding with Windows port `8765`:**
   - Every `crsi-ui` launch prints a fresh one-time URL containing its session token (`http://127.0.0.1:<port>/?token=<random>`).
   - If Windows `crsi-ui` is already using `8765`, run WSL on another port with `--no-open` (avoids the harmless `gio: Operation not supported` warning):
     ```bash
     crsi-ui --port 8766 --no-open
     ```
   - Copy-paste the printed `http://127.0.0.1:8766/?token=...` URL into Windows Chrome.
3. **Optional — Share global memory (`conversations.jsonl` & `gists.jsonl`) between WSL and Windows:**
   - By default, WSL stores `~/.crsi/` inside Linux separately from Windows. To share one unified global journal across both, add `export CRSI_HOME="<YOUR_WINDOWS_HOME_VIA_MNT_C>"` to `~/.bashrc` and run `source ~/.bashrc`.

---

## Quick FAQ

- **Why did `.crsi_worktrees` show up or turn red in my editor?**  
  `.crsi_worktrees/` is a temporary isolated Git workspace used during `crsi-run worktree` (workspace isolation only, not an OS security sandbox). It auto-retries cleanup on Windows/OneDrive locks and deletes itself when empty. If your editor still shows a red dot or stale Problems entry on a deleted worktree, simply close any old open editor tabs that pointed inside `.crsi_worktrees/`.
- **Do I HAVE to type all these CLI commands myself?**  
  **No!** Just paste **Box 0** from `START_PROMPT.md` and let your AI assistant run them for you.
- **What if I intentionally need to edit `eval_suite/eval.py` or existing test files?**  
  Pass `--allow-eval-change` to `crsi-run evaluate` / `crsi-run worktree evaluate` (required even when the evaluator is listed in `--target`; adding *new* test files is allowed automatically for TDD).
- **How do I verify everything in `Learning_RSI` is healthy & privacy-clean?**  
  Run `python eval_suite/eval.py` (checks syntax, privacy hygiene, all modular unit tests, and 65 readiness simulation checks).
