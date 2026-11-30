# The Super Simple Guide (`crsi-kit v0.6.0` — Explained Like You're 10!)

Take a deep breath — **you do not need to memorize all the files in this folder.**  
Think of this whole system like a **helpful robot kitchen** where you push **1 or 2 buttons**, and the safety checks, backups, diary search, and risk warnings happen automatically behind the scenes.

---

## 1. The 10-Year-Old Story: "The Cookie Diary"

Imagine you and a robot helper are baking cookies in a kitchen.

- **Day 1:** You tell Robot A, *"Make the cookies sweeter!"* Robot A accidentally puts in **salt** instead of sugar. **Yuck!** You throw the dough away.
- **Day 2:** Robot A leaves, and **Robot B** shows up (this happens whenever you start a new chat, switch AI models, or open a different editor like VS Code or Cursor).  
  If nobody wrote anything down yesterday, Robot B might put salt in **again** and ruin the cookies **again**!

### What `crsi-kit v0.6.0` gives every project:
1. **A Searchable Diary (`SIM_LEDGER.md` + `sim_ledger.json` v1.2 + BM25 Search)**  
   Every time an AI helper tries a fix, it records *what problem it fixed*, *whether it worked (`Accepted`) or failed (`Rejected`)*, *how long it took*, and *exact error signatures*. Even if your diary grows to hundreds of entries, built-in local **BM25 search** (`crsi-sim search` / `crsi-status --query`) finds the exact past mistakes that matter right now — and shares sanitized stack lessons across your other projects automatically!
2. **A Pre-Edit Risk Checker (`crsi-sim advise` & Web Studio)**  
   *Before* AI touches a sensitive file (like `firestore.rules`, SQL migrations, or auth code), it scores the plan (`low` / `medium` / `high` risk), flags matching past `Rejected` entries, and tells you which safeguards to use. Once a project reaches **25+ diary entries**, it also blends in historical probability scoring (zero-dependency pure Python by default, or optional `scikit-learn` with `pip install -e ".[ml]"`).
3. **An "Undo + Grade + Isolate" Safety Machine (`crsi-run`)**  
   - **Save Game:** Saves a backup copy of your target file(s) first (or opens a completely isolated **Git worktree** for big multi-file edits).
   - **Try ONE focused change:** Blocks repeating already-rejected ideas and blocks tampering with your test scripts.
   - **Fast + Full Quiz (`eval`):** Optional fail-fast Tier 1 check (`--fast-eval-cmd`), content-hash caching (`--cache-eval`), `CI=true` non-interactive mode, timeout protection, and hard security gates (`blocking_failures`).
   - **Keep or Automatic Undo:** Keeps verified improvements; automatically puts your old file right back (or discards the worktree) if anything regresses!

---

## 2. Overall Workflow in Any Project (At a Glance)

```text
1. One-Time PC Setup   -->  pip install -e . --no-deps --no-build-isolation && crsi-setup --install-antigravity
2. Initialize Project  -->  crsi-init .                   (creates Diary, eval_suite/eval.py, START_PROMPT.md, IDE rules)
3. Start/Switch Chat   -->  crsi-status --query "<task>" --context-budget 500   (compact handoff + past mistakes)
4. Check Plan Risk     -->  crsi-sim advise --target <file> --rationale "<plan>" (optional pre-edit safety check)
5. Safe Edit Cycle     -->  Single file: crsi-run snapshot -> edit 1 thing -> crsi-run evaluate
                            Multi-file:  crsi-run worktree start -> edit -> crsi-run worktree evaluate
6. Watch Live / Share  -->  crsi-ui  (live 6-node dashboard)  |  crsi-sync export-community (share safe lessons)
```

---

## 3. How It Fits ALL Your Real Projects

Whether you're working in **Google Sheets**, **TypeScript/Next.js**, **Firebase**, **Supabase**, **Convex**, **Vercel**, **Python**, or **Google Colab**:

- **Your "Plan-First" Habit Works Automatically:**  
  `crsi-init .` writes a **`START_PROMPT.md`** file in your exact style:
  > *Stage 1: Read the Diary and tell me your plan FIRST (no code yet) so I can check if it makes sense.*  
  > *Stage 2: After I approve, check risk, change ONE thing at a time, test it, keep or undo, and log what happened.*
- **Works in Any Code Editor:**  
  `crsi-init .` supports **Antigravity**, **VS Code (Copilot)**, **Cursor**, and **universal `AGENTS.md`**, safely merging into existing rule files without overwriting your custom notes.
- **Works for Friends Who Don't Code (`non_coder_pack/`):**  
  Friends who only use **Google Sheets + Gemini Web App** can open `non_coder_pack/README_NON_CODERS.md` and get started in 3 minutes with zero terminal commands — or drag-and-drop their ledger into `crsi_kit/ui_assets/index.html` offline!
- **Safe to Share & Switch Accounts:**  
  Your personal Google Drive IDs and emails live in your private home folder (`~/.crsi/profiles.json`), **not** inside your GitHub code — so you can switch accounts, set up a new work PC, or share anonymized stack lessons (`crsi-sync export-community`) safely.

---

## 4. The Core Commands You'll Actually Use

### On a brand-new PC (Python 3.11+, run once):
```bash
pip install -e . --no-deps --no-build-isolation
crsi-setup --install-antigravity

# Optional: only if you want scikit-learn ML risk calibration on mature 25+ entry ledgers
# pip install -e ".[ml]"
```

### In ANY project folder (run once per project):
```bash
crsi-init .                # or --ide antigravity / --ide vscode / --ide minimal for fewer files
```

### Whenever you open a fresh chat or switch AI models:
```bash
crsi-status
crsi-status --query "auth rls" --context-budget 500   # focused BM25 handoff within ~500 tokens
```

### Before touching a risky or tricky file:
```bash
crsi-sim advise --target firestore.rules --rationale "Restrict writes to document owner"
```

### Whenever you want to WATCH AI live in a visual dashboard (like ComfyUI):
```bash
crsi-ui
```
Opens a free, local web app at `http://127.0.0.1:8765` where you can watch the 6 safety steps light up live, search your Diary with BM25, run **Pre-Edit Risk Checks**, click **Run Safety Check** or **Undo Pending Backup**, toggle **Simple Mode** / **Under-the-Hood**, or drag-and-drop a Diary file offline!

### When sharing safe lessons with friends:
```bash
crsi-sync export-community
```

---

## 5. Your 3-Step "Try It Today" Checklist

1. **See the mechanism simulation in 3 seconds:** Run `python examples/sim_ab_benchmark/run_ab_benchmark.py` (scripted offline simulation verifying how the duplicate guard and auto-revert stop repeat failures `11 -> 0`).
2. **Pick ONE of your existing project folders** and run `crsi-init .` inside it, then open `START_PROMPT.md` or launch `crsi-ui`.
3. **Want detailed instructions for every workflow?** Open [STEP_BY_STEP_PLAYBOOK.md](STEP_BY_STEP_PLAYBOOK.md) for the complete end-to-end guide!
