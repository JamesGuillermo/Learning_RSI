# Start Here: The Super Simple Guide (LocalCortex / `crsi-kit v1.0.0`)

**Relax — you do NOT need to memorize 15 commands or understand every file in this folder.**  
Think of `crsi-kit` as a **safety seatbelt + memory notebook** for AI. *(Built by a tech-curious hobbyist — not a formal AI lab — to solve real daily AI-coding frustrations and shared openly under MIT in case it helps you too!)* Pick **one** path below, run 2–3 commands, and let your AI handle the rest behind the scenes.

---

## 1. Why Does This Exist? (The 30-Second Story)

Imagine baking cookies with a robot helper:
- **Day 1:** Robot A accidentally puts **salt** instead of sugar. You throw the bad dough away.
- **Day 2:** You open a **new chat** or **switch AI models** (Robot B shows up). Without a written notebook, Robot B puts salt in **again**!

**`crsi-kit` fixes that in three simple ways:**
1. **A Shared Brain (`crsi-mcp` + `SIM_LEDGER.md`):** Every time AI tries a change, it writes down what worked (`Accepted`) and what failed (`Rejected`) so the next chat or model pulls only the relevant lessons automatically.
2. **Automatic Save-Game & Undo (`crsi-run`):** Before editing, it saves a backup (or isolated Git worktree). After editing, it runs your safety check. If anything breaks, it **automatically puts your old files back**.
3. **Self-Documenting Local Dashboard (`crsi-ui`):** Opens a free local browser studio with a built-in **Visual Guide** tab and `?` explainers on every key panel so nothing feels mysterious.

---

## 2. Pick ONLY Your Path (Ignore Everything Else!)

### Path A — Non-Coder (Zero Terminal, Zero Code Editor)
*You only use Google Sheets and the Gemini Web App (`gemini.google.com`).*

Open **[non_coder_pack/README_NON_CODERS.md](non_coder_pack/README_NON_CODERS.md)** and do 3 clicks:
1. Import `non_coder_pack/SIM_Master_Ledger_Template.csv` into a Google Sheet.
2. Copy `non_coder_pack/GEMINI_WEB_START_PROMPT.md` into your Gemini chat (or save it as a Gem).
3. *(Optional)* Double-click `crsi_kit/ui_assets/index.html` in your browser and drag-and-drop your CSV to explore your progress chart + built-in **Visual Guide** offline (100% private, nothing uploaded).

---

### Path B — Using an AI Editor (Antigravity, VS Code, or Cursor)
*You only need **3 commands** — let your AI run everything else for you!*

**One-time PC setup (run once on a new computer, Python 3.11+):**
```bash
pip install -e . --no-deps --no-build-isolation
crsi-setup --install-mcp
```

**In any project folder (run once per project):**
```bash
crsi-init . --gitignore-convo-log
```

**Every time you start a new chat or switch AI models:**
1. Open **`START_PROMPT.md`** in your project folder and paste **Box 0** (or let `crsi-mcp` orient automatically).
2. Read the AI's 5-bullet summary, tell it your goal in plain English, and **approve one step at a time** — the AI runs the safety checks, backups, and Diary logging automatically!
3. Before closing the chat, paste **Box 2 (Session-End Checklist)** so your Diary is saved with your code.

*(Want to watch everything visually? Run `crsi-ui` anytime — or `crsi-ui --no-open` in WSL — to open the **Local Web Studio** at `http://127.0.0.1:8765`. It has **6 tabs**: **Overview & Learning**, **Proof & Approvals**, **Code Map**, **Session Notes**, **Full Controls & Memory**, and the built-in **Visual Guide**!)*

---

### Path C — Moving to Another Computer or Upgrading to `v1.0.0`
1. **Updating LocalCortex (`crsi-kit`, zero memory loss):** Pull `LocalCortex`, run `pip install -e . --no-deps --no-build-isolation`, run `crsi-setup --install-mcp`, then inside each project run `crsi-sim upgrade` — it backs up your Diary first and keeps 100% of past lessons & Learned Rules. Full walkthrough: **[docs/UPGRADE_GUIDE.md](docs/UPGRADE_GUIDE.md)**.
2. **Moving a project to another PC:** `git pull` brings `sim_ledger.json` and `SIM_LEDGER.md` automatically.
3. *(Optional)* Copy your cross-project memory too:
   - Old PC: `crsi-sync lessons export --out global_lessons.jsonl`
   - New PC: `crsi-sync lessons import --in global_lessons.jsonl`

---

## 3. How the Whole System Works (4 Simple Steps)

```text
  1. REMEMBER   -->  AI calls crsi_orient / crsi_retrieve (or crsi-status) to avoid past mistakes.
  2. PLAN       -->  AI explains its plan in plain English. Nothing changes until you say Yes.
  3. TEST       -->  AI saves a backup, makes ONE small change, and runs your safety check.
  4. KEEP/UNDO  -->  Passed? Kept + scored + logged. Failed? Auto-undone + logged so nobody repeats it.
```

### When Does the Verified Memory Scoreboard Populate?
New rules and lessons start honestly **`Unscored (null)`** (`mcp_events_attached: false`)—`crsi-kit` never fakes scores. The first time your AI calls `crsi_retrieve` via `crsi-mcp` before running a `crsi-run` evaluation, Python records the real test outcome into a tamper-evident SHA-256 chain (`mcp_events_attached: true`) and computes a conservative `0–100` score. Once a pattern reaches `>= 3` verified wins, `>= 85.0`, and `0` regressions, it becomes **`Compile Ready`** and can graduate into a read-only **Hardened Skill**.

### Quick Check Commands (Living Skills, Taste & Handoff — Plan 13)
```bash
crsi-sim taste show                     # View your saved style & proof preferences (<= 200 tokens)
crsi-sim skill list --tier all          # List auto-compiled Tier-1 workflows & Tier-2 hardened skills
crsi-sim skill lifecycle                # Check active/dormant skill scores (verified skills never hard-delete)
crsi-sim skill external --query "grill" # Look up external skills by reference (zero copied code)
crsi-sim handoff show                   # Print the copy-paste baton prompt for your next chat window
```

---

## 4. "What Are All Those Extra Folders?" (Quick Decoder)

| File / Folder | Plain-English Meaning | Do You Touch It? |
| :--- | :--- | :---: |
| **`START_PROMPT.md`** | Your copy-paste starter prompts (Box 0, Box 1, Box 2) | **Yes — copy from here!** |
| **`SIM_LEDGER.md`** | Human-readable Diary table of what worked & what failed | **Read anytime** |
| **`sim_ledger.json`** | Machine-readable Diary (committed to Git so all PCs share it) | Automatic |
| **`crsi_rules.jsonl`** *(optional)* | Verified Conditional Rules (with explicit `exceptions`) backed by real SIM entries | Optional |
| **`~/.crsi/gists.jsonl`** *(optional)* | Short (`<=400`-char) takeaways shared across chats — even outside Git repos | Optional |
| **`CONVERSATION_LOG.md`** & **`~/.crsi/conversations.jsonl`** | Human Session Notes (Layer C): privacy-redacted summaries (`What?`, `Insight`, `Pareto 80/20`, 5W1H) never dumped into AI context | Read anytime (commit or gitignore) |
| **`AGENTS.md`** | Sticky notes on the wall so AI editors follow your rules | Automatic |
| **`eval_suite/eval.py`** | The automatic safety quiz for your project | Automatic |
| **`crsi_skills/`** | Living 2-tier skills: portable Tier-1 Markdown workflows (`workflows/`) + Tier-2 SHA-256 read-only Python helpers | Automatic / CLI |
| **`~/.crsi/user_taste.json`** | Your compact cross-window style, analogy, and verification preferences (`<= 200` tokens) | Via `crsi-sim taste` |
| **`.crsi_local/`** | Local retrieval traces, SHA-256 memory outcomes, handoff baton & upgrade backups (ignored by Git) | Never touch |
| **`.crsi_worktrees/`** | Temporary isolated Git workspace used during multi-file checks (auto-deleted when done) | Never touch |
| **`.crsi_index.sqlite` / `.crsi_events.jsonl`** | Disposable local search & live-UI caches (ignored by Git) | Never touch |

---

## Want More Detail?
- **Fresh PC Setup, Multi-Project & 6-Tab Studio Guide:** **[docs/SETUP_AND_USER_GUIDE.md](docs/SETUP_AND_USER_GUIDE.md)**
- **Visual 80/20 Feynman Guide + Interactive HTML:** **[docs/CRSI_80_20_FEYNMAN_GUIDE.md](docs/CRSI_80_20_FEYNMAN_GUIDE.md)** · **[docs/CRSI_80_20_FEYNMAN_GUIDE.html](docs/CRSI_80_20_FEYNMAN_GUIDE.html)**
- **Step-by-Step Recipes by Project Type:** **[STEP_BY_STEP_PLAYBOOK.md](STEP_BY_STEP_PLAYBOOK.md)**
- **Deep Technical Reference (CLI flags, schemas, math, MCP):** **[docs/TECHNICAL_REFERENCE.md](docs/TECHNICAL_REFERENCE.md)**
