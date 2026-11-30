# Complete Setup Guide, Step-by-Step Playbook & Project Workflow (`crsi-kit v0.6.0`)

Welcome! Whether you are setting up a brand-new PC, adding `crsi-kit` to an existing repo, switching AI models mid-project, or running safe multi-file refactors — **this guide walks you through the entire system from start to finish.**

---

## Part 0: Overall System Workflow (How Everything Fits Together)

Every project using `crsi-kit` follows the same **6-stage lifecycle**, whether you run commands yourself or let Antigravity / VS Code / Cursor run them for you:

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│ STAGE 1: ONE-TIME PC SETUP (Python 3.11+, zero required dependencies)        │
│   pip install -e . --no-deps --no-build-isolation                            │
│   crsi-setup --install-antigravity    (+ optional: pip install -e ".[ml]")   │
└────────────────────────────────────┬─────────────────────────────────────────┘
                                     ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│ STAGE 2: INITIALIZE ANY PROJECT (run once per repository)                    │
│   crsi-init .   (detects stacks, creates SIM diary, eval_suite/eval.py,      │
│                  START_PROMPT.md, IDE rules & merges safely into AGENTS.md)  │
└────────────────────────────────────┬─────────────────────────────────────────┘
                                     ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│ STAGE 3: HANDOFF & MEMORY RETRIEVAL (every new chat or model switch)         │
│   crsi-status --query "<current task or error>" --context-budget 500         │
│   crsi-sim search "<error signature>" --include-global                       │
│   -> Surfaces open Rejected pitfalls, pending snapshots & matching lessons   │
└────────────────────────────────────┬─────────────────────────────────────────┘
                                     ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│ STAGE 4: PLAN FIRST & CHECK RISK (before touching any file!)                 │
│   1. Agree on a plain-English plan (Stage 1 of START_PROMPT.md)              │
│   2. crsi-sim advise --target <files> --rationale "<plan>" [--problem-id ID] │
│      -> Scores low / medium / high risk using SIM history + BM25 + rules     │
│         (+ optional statistical/ML calibration once ledger has 25+ entries)  │
└────────────────────────────────────┬─────────────────────────────────────────┘
                                     ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│ STAGE 5: SAFE EDIT -> VERIFY -> KEEP OR AUTO-REVERT                          │
│   • Single / Few Files:                                                      │
│       crsi-run snapshot --target <f> [--fast-eval-cmd ...] [--cache-eval]    │
│       --> Make ONE focused edit                                              │
│       crsi-run evaluate --problem-id ID --model M --rationale "..." ...      │
│   • Multi-File Git Refactor:                                                 │
│       crsi-run worktree start --eval-cmd "python eval_suite/eval.py"         │
│       --> Edit freely inside isolated .crsi_worktrees/<id>/                  │
│       crsi-run worktree evaluate --problem-id ID --model M --rationale "..." │
│   -> Hard security gate (`blocking_failures`) & evaluator anti-tamper guard  │
│   -> Automatically logs v1.2 telemetry + updates local FTS5/BM25 index       │
└────────────────────────────────────┬─────────────────────────────────────────┘
                                     ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│ STAGE 6: VISUAL STUDIO, CLOUD SYNC & SHARING                                 │
│   crsi-ui                        (live ComfyUI-style dashboard on localhost) │
│   crsi-sync push --dry-run       (optional private Google Drive/Sheet sync)  │
│   crsi-sync export-community     (anonymized lessons safe to share publicly) │
└──────────────────────────────────────────────────────────────────────────────┘
```

### Quick Command Cheat Sheet (When to Use What)

| Situation | Command |
| :--- | :--- |
| First time on a PC | `pip install -e . --no-deps --no-build-isolation` then `crsi-setup --install-antigravity` |
| Adding CRSI to a project | `crsi-init .` (or `--ide antigravity` / `--ide vscode` / `--ide cursor` / `--ide minimal`) |
| Starting a new chat / switching models | `crsi-status` or `crsi-status --query "<task>" --context-budget 500` |
| Searching past errors across projects | `crsi-sim search "<keyword or error>" --include-global` |
| Checking if a planned edit is risky | `crsi-sim advise --target <file> --rationale "<plan>"` |
| Safe single-file edit cycle | `crsi-run snapshot ...` → edit → `crsi-run evaluate ...` (`crsi-run abort` to undo) |
| Safe multi-file Git refactor | `crsi-run worktree start ...` → edit in worktree → `crsi-run worktree evaluate ...` |
| Inspecting / clearing eval cache | `crsi-run cache status` / `crsi-run cache clear` |
| Watching live pipeline & diffs in browser | `crsi-ui` (opens `http://127.0.0.1:8765`) |
| Sharing anonymized lessons | `crsi-sync export-community` |

---

## First: What Is That `M↓ WORKFLOW.md` File?

If you see files with **`M↓`** next to them (like `M↓ WORKFLOW.md`, `M↓ README.md`, `M↓ SIMPLE_GUIDE.md`):
- **`M↓` means "Markdown"** — a simple readable instruction page (headings and bullet points).
- You do **not** run `.md` files like computer programs; you just **read** them.
- Inside **`workflows/`**, each `WORKFLOW.md` is a recipe card for a specific stack:
  - `workflows/sheets_appscript/WORKFLOW.md` → **Google Sheets + Apps Script**
  - `workflows/fullstack_web/WORKFLOW.md` → **Web Apps** (TypeScript, Next.js, Firebase, Supabase, Convex, Vercel)
  - `workflows/gmail_calendar/WORKFLOW.md` → **Gmail + Calendar**
  - `workflows/drive_docs_slides/WORKFLOW.md` → **Google Drive + Docs + Slides**
  - `workflows/colab_notebooks/WORKFLOW.md` → **Google Colab**

---

## Part 1: Complete Setup Guide (PC Setup → Project Setup → First Cycle)

### Step A: One-Time PC Setup (Windows / macOS / Linux — Python 3.11+)

1. Clone this repository and open a terminal inside it:
   ```bash
   git clone https://github.com/JamesGuillermo/Learning_RSI.git
   cd Learning_RSI
   ```
2. Install `crsi-kit` in editable mode (**100% zero external dependencies**):
   ```bash
   pip install -e . --no-deps --no-build-isolation
   ```
3. *(Optional)* Install the lightweight ML extra **only** if you want `scikit-learn` TF-IDF + LogisticRegression risk calibration on mature projects with 25+ ledger entries (without it, `crsi-kit` still works 100% using its built-in pure-Python `stdlib_nb` scorer):
   ```bash
   pip install -e ".[ml]"
   ```
4. *(Recommended for Antigravity users)* Install the global Antigravity skill & rule into `~/.gemini/config/`:
   ```bash
   crsi-setup --install-antigravity
   ```
5. *(Optional)* Verify everything is healthy on your machine:
   ```bash
   python -m unittest discover -s tests -v
   python examples/readiness_sim/run_readiness_sim.py
   python examples/sim_ab_benchmark/run_ab_benchmark.py
   ```

---

### Step B: Initialize Any Project Folder (`crsi-init`)

Open a terminal inside **any** new or existing project folder and run:

```bash
crsi-init .                                # creates all IDE rules (merges safely into existing AGENTS.md)
# Or pick only the IDE files you use:
crsi-init . --ide antigravity --skip-local-rule-if-global
crsi-init . --ide vscode                   # AGENTS.md + .github/copilot-instructions.md only
crsi-init . --ide cursor                   # AGENTS.md + .cursor/rules/ only
crsi-init . --ide minimal                  # ledger + eval_suite/eval.py + START_PROMPT.md + .gitignore only
```

What `crsi-init .` sets up for you:
1. **`START_PROMPT.md`** → Copy-paste **Plan-First** prompt tailored to that repo's detected stacks and evaluator.
2. **`sim_ledger.json` (v1.2) + `SIM_LEDGER.md`** → Your structured experiment diary (machine-readable + human-readable).
3. **`eval_suite/eval.py`** → Starter hybrid evaluator (supports `--fast-only` for Tier 1 quick checks and full behavioral + security hygiene checks).
4. **IDE Rule Files** → Sticky notes for Antigravity, VS Code Copilot, Cursor, and universal `AGENTS.md`.
5. **`.gitignore` entries** → Automatically ignores temporary local caches (`.crsi_index.sqlite`, `.crsi_eval_cache.json`, `.crsi_worktrees/`, `.crsi_state.json`, `.crsi_events.jsonl`, `.crsi_local/`).

---

### Step C: Day-to-Day Loop (Step-by-Step in Any Project)

#### Step 1: Get Context When Starting a Chat or Switching AI Models
Run `crsi-status` (or tell your AI to run it):
```bash
# Standard 1-page handoff briefing
crsi-status

# Task-focused BM25 retrieval compacted to fit a ~500-token prompt budget
crsi-status --query "auth session rls" --context-budget 500

# Direct BM25 search across local + cross-project memory (~/.crsi/lessons.jsonl)
crsi-sim search "supabase_rls_guard" --include-global
```
This gives the AI recent history, open `Rejected` traps, any pending snapshot/worktree, matching lessons from your other local repos, and available local CLI tools.

#### Step 2: Plan First (No Code Yet!) + Pre-Edit Risk Check
1. Open `START_PROMPT.md`, paste **Box 1** (IDE) or **Box 2** (Gemini Web) into your AI chat, add your goal, and ask for a **plain-English plan first**.
2. Before approving an edit to a sensitive or tricky file, check its risk score:
   ```bash
   crsi-sim advise \
     --target supabase/migrations/001_rls.sql \
     --problem-id "RLS_POLICY" \
     --rationale "Restrict SELECT policy to auth.uid() = user_id"
   ```
   - Returns **`low`**, **`medium`**, or **`high`** risk with exact reasons, matched prior `SIM-xxxx` IDs, and recommended safeguards (e.g., *"Use `crsi-run worktree start`"* or *"Avoid repeating SIM-0003"*).
   - You can also run this right inside the browser via **`crsi-ui`**!

#### Step 3: Execute ONE Focused Change Safely

##### Option 1 — Standard Single-File / Small Edit (`crsi-run snapshot` → `evaluate`)
```bash
# 1. Save backup + record baseline score (supports Tier 1 fail-fast & opt-in content-hash cache)
crsi-run snapshot \
  --target src/auth.ts \
  --fast-eval-cmd "python eval_suite/eval.py --fast-only" \
  --eval-cmd "python eval_suite/eval.py" \
  --cache-eval \
  --problem-id "AUTH_GUARD" \
  --rationale "Require verified session before querying records"

# 2. Make ONE focused edit to src/auth.ts
#    (Check active backup anytime with `crsi-run status`, or cancel/restore with `crsi-run abort`)

# 3. Evaluate, keep or auto-revert, and log to SIM v1.2
crsi-run evaluate \
  --problem-id "AUTH_GUARD" \
  --model "Gemini 4 Hydrogen (High)" \
  --stack-tags typescript supabase \
  --rationale "Require verified session before querying records" \
  --predicted "All fast and full checks pass (1.000)"
```

What happens automatically behind the scenes during `evaluate`:
- **Path confinement:** Blocks `../` traversal or symlink escapes outside your project root.
- **Evaluator anti-tamper guard:** Verifies `eval_suite/eval.py` (and any local script in `--eval-cmd`) wasn't secretly altered mid-cycle (pass `--allow-eval-change` only when intentionally updating tests).
- **Tiered validation (`--fast-eval-cmd`):** Runs the quick syntax/lint pre-flight first; if it fails, short-circuits immediately, skips the slow suite, and auto-reverts!
- **Hard security gate (`blocking_failures`):** If an evaluator reports critical issues (leaked secrets, open `firestore.rules`, disabled RLS), the edit is force-**`Rejected`** and auto-reverted even if the numeric score went up.
- **Non-target side-effect check:** Flags any unexpected edits to non-target files via SHA-256 manifest diffing.
- **Telemetry & Cross-Project Memory:** Logs duration, exit code, lines added/removed, and `failure_signatures` to `sim_ledger.json`, refreshes `.crsi_index.sqlite`, and appends sanitized lessons to `~/.crsi/lessons.jsonl`.

##### Option 2 — Multi-File Git Refactor (`crsi-run worktree`)
When a refactor touches **3+ files** or adds/deletes files across folders in a Git repo, isolate the entire experiment in a detached Git worktree so your main working tree stays 100% untouched until tests pass:

```bash
# 1. Spawn an isolated worktree under .crsi_worktrees/<session-id>/ (mirrors current uncommitted edits too)
crsi-run worktree start \
  --fast-eval-cmd "python eval_suite/eval.py --fast-only" \
  --eval-cmd "python eval_suite/eval.py"

# 2. Make your multi-file edits inside the printed worktree path
#    (Check status with `crsi-run worktree status`, or discard cleanly with `crsi-run worktree abort`)

# 3. Grade inside the worktree:
#    - Accepted -> conflict-checked promotion into your main repo + worktree removed!
#    - Rejected -> worktree deleted with zero residue left in your main repo!
crsi-run worktree evaluate \
  --problem-id "MULTI_FILE_REFACTOR" \
  --model "MyModel" \
  --rationale "Split monolithic handler into auth + billing modules" \
  --predicted "All tests pass cleanly (1.000)"
```

#### Step 4: Watch Live in CRSI Studio (`crsi-ui`)
Launch the zero-dependency localhost dashboard anytime:
```bash
crsi-ui
```
- Streams live updates over SSE at `http://127.0.0.1:8765` (strictly localhost-only with CSRF token protection on POST actions).
- Toggle **Simple Mode** vs **Under-the-Hood** and **Light Mode** vs **Dark ComfyUI**.
- Click any of the **6 pipeline nodes** to inspect diffs and evaluator output, use live **BM25 search** on your Diary, run **Pre-Edit Risk Checks** directly in the UI, or click **Run Safety Check** / **Undo Pending Backup** / **Export Safe Lessons**.
- **Offline Viewer:** Anyone can open `crsi_kit/ui_assets/index.html` directly in a browser and drag-and-drop `sim_ledger.json` or a Google Sheets CSV with zero installation and zero uploads.

---

## Part 2: Choose Your Type of Work (Step-by-Step by Workflow)

Find the type of work you're doing today and follow **only** that section!

---

### Work Type A: Google Sheets + Apps Script (`Code.gs`, Formulas, Compliance Trackers)
*Best for: tracking forms, auto-calculating columns, coloring rows, compliance logs.*

1. **In your project folder:** Run `crsi-init .` (auto-detects `apps_script` if `appsscript.json` or `.gs` files exist).
2. **Test your script BEFORE touching your real Google Sheet:**
   - Check `workflows/sheets_appscript/Code.gs` for a safe starter template.
   - Run the safety quiz (syntax + dangerous delete checks):
     ```bash
     python path/to/Learning_RSI/workflows/sheets_appscript/eval.py
     ```
3. **Make changes safely:**
   - Always test on a **copy** of your Sheet first or check with `eval.py` + `crsi-run`.
   - Ask Antigravity: *"Run `crsi-status`, check risk, propose 1 change to `Code.gs`, run `crsi-run` with `eval.py`, and log the result."*
4. **Deploy when verified:** Copy-paste tested `Code.gs` into **Extensions → Apps Script**, or push with `clasp push`.

---

### Work Type B: Full-Stack Web Apps (`TypeScript`, `JavaScript`, `Next.js`, `Vercel`, `Firebase`, `Supabase`, `Convex`)
*Best for: dashboards, appointment forms, compliance scanners, React/Next.js web apps.*

1. **Initialize the repo:**
   ```bash
   crsi-init .
   ```
   Automatically detects stacks, package manager (`pnpm`/`yarn`/`bun`/`npm`), and test runners (`pytest`/`unittest`), and sets the best evaluator command.
2. **Run the built-in Security & Guardrail Check:**
   Catches leaked API keys, wide-open `firestore.rules`, client-side Supabase secret keys, or real personal emails accidentally left in code:
   ```bash
   python path/to/Learning_RSI/workflows/fullstack_web/eval_stack.py --project-dir .
   ```
   *(Add `--run-tsc` to include TypeScript compiler checks!)*
3. **Iterate safely with CRSI:**
   - Use `crsi-sim advise` before editing `firestore.rules`, SQL migrations, or auth middleware.
   - Use `crsi-run snapshot --fast-eval-cmd ... --cache-eval` for single-file fixes, or `crsi-run worktree` for multi-file refactors.
   - Tag entries (`--stack-tags supabase typescript`) so sanitized lessons carry over to your next web app!

---

### Work Type C: Gmail + Google Calendar (Emails & Schedule Cleanup)
*Best for: sorting messy inboxes, catching urgent client emails, finding overlapping meetings.*

1. **Customize rules:** Edit `workflows/gmail_calendar/triage_rules.json` (keep `"auto_send": false` so AI **never** sends emails automatically).
2. **Verify safety rules:**
   ```bash
   python workflows/gmail_calendar/eval.py
   ```
3. **Use inside Antigravity:** Paste the **Antigravity Daily Triage Prompt** from `workflows/gmail_calendar/WORKFLOW.md`. Antigravity creates **drafts only** and flags calendar overlaps before touching anything.

---

### Work Type D: Google Drive + Docs + Slides (Reports, Notes, Presentations)
*Best for: turning messy notes into neat Google Docs or clean Slide decks.*

1. **Verify the density-guarded builder:**
   ```bash
   python workflows/drive_docs_slides/eval.py
   ```
2. **Build & upload:** Ask Antigravity to convert your notes using `workflows/drive_docs_slides/pipeline_builder.py`, verify with `eval.py`, and upload via `gdrive`.

---

### Work Type E: Python + Google Colab (`.ipynb` Notebooks)
*Best for: data cleanup, charts, CSV processing, or analysis notebooks.*

1. Write normal Python with `# %% [markdown]` and `# %%` cell markers (see `workflows/colab_notebooks/starter_crsi_analysis.py`).
2. **Test every cell locally BEFORE uploading to Colab:**
   ```bash
   python workflows/colab_notebooks/eval.py
   ```
3. **Build `.ipynb`:**
   ```bash
   python workflows/colab_notebooks/notebook_builder.py your_script.py --out your_notebook.ipynb
   ```

---

### Work Type F: Zero-Code / Non-Coder Mode (Google Sheets + Gemini Web Only)
*Best for: teammates or friends who don't use code editors, Python, or terminals.*

Open `non_coder_pack/README_NON_CODERS.md` and follow its 3 steps:
1. Import `non_coder_pack/SIM_Master_Ledger_Template.csv` into a Google Sheet named `SIM_Master_Ledger`.
2. *(Optional)* Paste `non_coder_pack/Apps_Script_Starter.gs` into **Extensions → Apps Script** for a `SIM Diary` menu.
3. Save `non_coder_pack/GEMINI_WEB_START_PROMPT.md` as a Gemini Gem (or paste into `gemini.google.com`).
4. *(Bonus)* Open `crsi_kit/ui_assets/index.html` in any browser and drop your exported CSV to visualize progress offline!

---

## Part 3: Switching Accounts, Caching & Sharing Safely

### Switching Google Accounts (Personal vs. Work)
Private Drive/Sheet IDs live in `~/.crsi/profiles.json` (never committed to Git):
```bash
crsi-setup --profile work --account work@example.com --folder-id <DRIVE_FOLDER_ID> --sheet-id <SHEET_ID> --doc-id <DOC_ID>
crsi-setup --use-profile personal
crsi-setup --use-profile work
```

### Managing the Local Eval Cache
When using `--cache-eval`, unchanged snapshots reuse cached evaluator results (a 1-byte edit invalidates immediately):
```bash
crsi-run cache status
crsi-run cache clear
```

### Cloud Sync & Sharing Anonymized Lessons
```bash
# Merge into a multi-project cloud CSV without overwriting other repos
crsi-sync export --merge-csv path/to/SIM_Master_Ledger.csv

# Preview or push to Google Drive (gracefully falls back to manual instructions if CLI/SSL fails)
crsi-sync push --dry-run

# Export anonymized lessons with emails, paths, Drive URLs, and project names stripped
crsi-sync export-community
```

---

## Part 4: Quick FAQ

- **Do I HAVE to type `crsi-run` / `crsi-sim` commands myself?**  
  **No!** Inside Antigravity, VS Code, or Cursor, just paste `START_PROMPT.md` and say *"Run `crsi-status` and `crsi-sim advise` first, show me your plan, then use `crsi-run` for each approved step."*
- **What if I intentionally need to update `eval_suite/eval.py`?**  
  Pass `--allow-eval-change` to `crsi-run evaluate` so the anti-tamper guard permits your intentional test edit.
- **When does the optional ML risk scorer activate?**  
  Only once a project ledger has **25+ labeled Accepted/Rejected entries** (with at least 3 of each). Below 25 entries, `crsi-sim advise` relies 100% on transparent deterministic rules + BM25 search.
- **How do I prove `crsi-kit` is clean before pushing to GitHub?**  
  Run `python -m unittest discover -s tests -v` (includes `tests/test_hygiene.py` privacy scan) and `python examples/readiness_sim/run_readiness_sim.py` (32/32 end-to-end checks).
