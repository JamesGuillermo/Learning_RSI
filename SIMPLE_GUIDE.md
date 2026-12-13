# Start Here: The Super Simple Guide (`crsi-kit v0.9.2.1` · Horizon-1)

**Relax — you do NOT need to memorize 15 commands or understand every file in this folder.**  
Think of `crsi-kit` as a **safety seatbelt + memory notebook** for AI. *(Built by a tech-curious hobbyist — not a formal AI lab — to solve real daily AI-coding frustrations and shared openly in case it helps you too!)* You pick **one** path below, push 1 or 2 buttons, and let the AI handle the rest behind the scenes.

---

## 1. Why Does This Exist? (The 30-Second Story)

Imagine baking cookies with a robot helper:
- **Day 1:** Robot A accidentally puts **salt** instead of sugar. You throw the bad dough away.
- **Day 2:** You open a **new chat** or **switch AI models** (Robot B shows up). Without a written notebook, Robot B puts salt in **again**!

**`crsi-kit` fixes that in two simple ways:**
1. **A Shared Diary (`SIM_LEDGER.md` + `sim_ledger.json`)** — Every time AI tries a change, it writes down what worked (`Accepted`) and what failed (`Rejected`) so the next chat or model never repeats old mistakes.
2. **Automatic Save-Game & Undo (`crsi-run`)** — Before editing, it saves a backup. After editing, it runs a check. If the check passes, it keeps the edit. If anything breaks, it **automatically puts your old file back**.

---

## 2. Pick ONLY Your Path (Ignore Everything Else!)

### Path A — Non-Coder (Zero Terminal, Zero Code Editor)
*You only use Google Sheets and the Gemini Web App (`gemini.google.com`).*

Open **[non_coder_pack/README_NON_CODERS.md](non_coder_pack/README_NON_CODERS.md)** and do 3 clicks:
1. Import `non_coder_pack/SIM_Master_Ledger_Template.csv` into a Google Sheet.
2. Copy `non_coder_pack/GEMINI_WEB_START_PROMPT.md` into your Gemini chat (or save it as a Gem).
3. *(Optional)* Double-click `crsi_kit/ui_assets/index.html` in your browser and drag-and-drop your CSV to view your progress chart offline (100% private, nothing uploaded).

---

### Path B — Using an AI Editor (Antigravity, VS Code, or Cursor)
*You only need **2 steps** — let your AI run all the other commands for you!*

**One-time PC setup (run once on a new computer, Python 3.11+):**
```bash
pip install -e . --no-deps --no-build-isolation
crsi-setup --install-antigravity
```

**In any project folder (run once per project):**
```bash
crsi-init .
```

**Every time you start a new chat or switch AI models:**
1. Open **`START_PROMPT.md`** in your project folder.
2. Copy-paste **Box 0** into your AI chat and fill in 3 words about today's task.
3. Read the AI's 5-bullet summary, tell it your goal in plain English, and **approve one step at a time** — the AI runs the safety checks, backups, and Diary logging automatically!
4. Before closing the chat, paste **Box 2 (Session-End Checklist)** so your Diary is saved with your code.

*(Optional visual dashboard: run `crsi-ui` anytime — or `crsi-ui --no-open` in WSL — to open the **Local Web Studio** in your browser at `http://127.0.0.1:8765`, featuring 5 plain-English tabs: **Overview & Learning**, **Proof & Approvals**, **Code Map**, **Session Notes**, and **Full Controls & Memory**. Using `crsi-kit` across multiple project folders or outside Git? See **[docs/SETUP_AND_USER_GUIDE.md](docs/SETUP_AND_USER_GUIDE.md)**!)*

---

### Path C — Moving to Another Computer or Upgrading to a Newer Version
1. **Updating `crsi-kit` (zero memory loss):** Pull the latest `Learning_RSI` (`git pull && pip install -e . --no-deps --no-build-isolation`), then inside each project run `crsi-sim upgrade` — it automatically backs up your Diary, keeps 100% of past lessons & Learned Rules, and rebuilds disposable caches. Full walkthrough: **[docs/UPGRADE_GUIDE.md](docs/UPGRADE_GUIDE.md)**.
2. **Moving a project to another PC:** `git pull` brings `sim_ledger.json` and `SIM_LEDGER.md` automatically.
3. *(Optional)* Copy your cross-project memory too:
   - Old PC: `crsi-sync lessons export --out global_lessons.jsonl`
   - New PC: `crsi-sync lessons import --in global_lessons.jsonl`

---

## 3. How the Whole System Works (4 Simple Steps)

```text
  1. REMEMBER   -->  AI reads your Diary first (Box 0 / crsi-status) so it avoids past mistakes.
  2. PLAN       -->  AI explains its plan in plain English. Nothing changes until you say Yes.
  3. TEST       -->  AI saves a backup, makes ONE small change, and runs your safety check.
  4. KEEP/UNDO  -->  Passed? Kept + logged. Failed? Auto-undone + logged so nobody repeats it.
```

---

## 4. "What Are All Those Extra Folders?" (Quick Decoder)

You don't need to touch most folders! Here is what they mean so nothing looks scary:

| File / Folder | Plain-English Meaning | Do You Touch It? |
| :--- | :--- | :---: |
| **`START_PROMPT.md`** | Your copy-paste starter prompts (Box 0, Box 1, Box 2) | **Yes — copy from here!** |
| **`SIM_LEDGER.md`** | Human-readable Diary table of what worked & what failed | **Read anytime** |
| **`sim_ledger.json`** | Machine-readable Diary (committed to Git so all PCs share it) | Automatic |
| **`crsi_rules.jsonl`** *(optional)* | Verified Conditional Rules (with explicit `exceptions`) distilled from real SIM entries | Optional |
| **`~/.crsi/gists.jsonl`** *(optional)* | Short (`<=400`-char) exploratory mental models & curiosities shared across chats — even outside Git repos | Optional |
| **`CONVERSATION_LOG.md`** & **`~/.crsi/conversations.jsonl`** | Human Conversation Journal (Layer C): privacy-redacted turn summaries (`What?`, `Insight`, `Pareto 80/20`, 5W1H) for human backtracking (never dumped into AI context) | Read anytime (commit or gitignore — your choice) |
| **`AGENTS.md`** | Sticky notes on the wall so AI editors follow your rules (start a fresh chat after `crsi-init` / `crsi-sim upgrade --refresh-templates` so your IDE loads updated rules) | Automatic |
| **`eval_suite/eval.py`** | The automatic safety quiz for your project | Automatic |
| **`.crsi_worktrees/`** | Temporary isolated Git workspace used during multi-file checks (auto-deleted when done; isolates project files, not an OS security sandbox — if your editor highlights it red, close old tabs pointing inside it) | Never touch |
| **`.crsi_index.sqlite` / `.crsi_events.jsonl`** | Disposable local search & live-UI caches (ignored by Git) | Never touch |

---

## Want More Detail?
- **Complete PC Setup, Multi-Project & Dashboard Navigation Guide (Feynman + 80/20):** Step-by-step setup on Windows/macOS/Linux, using `crsi-kit` across multiple project folders, and a tab-by-tab tour of `crsi-ui` → **[docs/SETUP_AND_USER_GUIDE.md](docs/SETUP_AND_USER_GUIDE.md)**.
- **Current Horizon-1 Progress & Freeze Status:** Honest plan-by-plan status (`200` SIM entries, `477` tests, Plans 0–11) → **[docs/HORIZON1_PROGRESS_SNAPSHOT.md](docs/HORIZON1_PROGRESS_SNAPSHOT.md)**.
- **Visual 80/20 Feynman Guide:** Plain-English mental model + interactive offline walkthrough → **[docs/CRSI_80_20_FEYNMAN_GUIDE.md](docs/CRSI_80_20_FEYNMAN_GUIDE.md)** (or open `docs/CRSI_80_20_FEYNMAN_GUIDE.html`).
- **Step-by-step instructions by project type** (Google Sheets, Web Apps, Gmail, Drive/Docs/Slides, Colab) → open **[STEP_BY_STEP_PLAYBOOK.md](STEP_BY_STEP_PLAYBOOK.md)**.
- **See the 3-second mechanism simulation:** `python examples/sim_ab_benchmark/run_ab_benchmark.py` (scripted offline check showing how the duplicate guard and auto-revert stop repeat failures `11 -> 0`).
