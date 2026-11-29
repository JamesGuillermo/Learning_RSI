# The Super Simple Guide (Explained Like You're 10!)

Take a deep breath — **you do not need to memorize all the files in this folder.**  
Think of this whole project like a **helpful robot kitchen** where you only push **1 or 2 buttons**, and the rest happens automatically behind the scenes.

---

## 1. The 10-Year-Old Story: "The Cookie Diary"

Imagine you and a robot helper are baking cookies in a kitchen.

- **Day 1:** You tell Robot A, *"Make the cookies sweeter!"* Robot A accidentally puts in **salt** instead of sugar. **Yuck!** You throw the dough away.
- **Day 2:** Robot A leaves, and **Robot B** shows up (this happens when you start a new chat, switch AI models, or open a different code editor like VS Code!).  
  If nobody wrote anything down yesterday, Robot B might put salt in **again** and ruin the cookies **again**!

### What we built fixes that in two simple steps:
1. **A Diary (`SIM_LEDGER.md` + `sim_ledger.json`)**  
   Every time an AI helper tries a fix, it writes down:
   - *What problem were we fixing?* (plus which tools, like `typescript`, `supabase`, or `apps_script`)
   - *Did it make things **better** (`Accepted`) or **worse** (`Rejected`)?*
   - Next time *any* AI helper shows up, it **reads the Diary first** so it never repeats a bad idea!
2. **An "Undo + Grade" Machine (`crsi-run`)**  
   - **Save Game:** Saves a backup copy of your file first.
   - **Try ONE small change:** Never changes 10 things at once.
   - **Take a Quiz (`eval`):** Runs a real check (Python test, Apps Script check, TypeScript/Firebase/Supabase check).
   - **Keep or Automatic Undo:** Keeps the change only if it passes and improves; otherwise puts your old file right back!

---

## 2. How It Fits ALL Your Real Projects

Whether you're working in **Google Sheets**, **TypeScript/Next.js**, **Firebase**, **Supabase**, **Convex**, **Vercel**, **Python**, or **Google Colab**:

- **Your "Plan-First" Habit Works Automatically:**  
  When you run `crsi-init .` inside *any* project folder, it creates a **`START_PROMPT.md`** file written in your exact style:
  > *Stage 1: Read the Diary and tell me your plan FIRST (no code yet) so I can check if it makes sense.*  
  > *Stage 2: After I approve, change ONE thing at a time, test it, keep or undo, and log what happened.*
- **Works in Any Code Editor:**  
  `crsi-init .` creates rule files for **Antigravity**, **VS Code (Copilot)**, **Cursor**, and **universal `AGENTS.md`**, and auto-detects what language/backend that folder uses!
- **Works for Friends Who Don't Code (`non_coder_pack/`):**  
  Friends who only use **Google Sheets + Gemini Web App** can open `non_coder_pack/README_NON_CODERS.md` and get started in 3 minutes with zero terminal commands.
- **Safe to Share & Switch Accounts:**  
  Your personal Google Drive IDs and emails live in your private home folder (`~/.crsi/profiles.json`), **not** inside your GitHub code — so you can switch accounts, set up a new work PC, or share anonymized stack lessons (`crsi-sync export-community`) with friends safely.

---

## 3. The Only 4 Commands You Ever Need

### On a brand-new PC (run once):
```bash
pip install -e . --no-deps --no-build-isolation
crsi-setup --install-antigravity
```

### In ANY project folder (run once per project):
```bash
crsi-init .                # or --ide antigravity / --ide vscode / --ide minimal for fewer files
```
That single command inspects your folder, detects your tools (`TypeScript`, `Firebase`, `Supabase`, `Convex`, `Apps Script`, `Python`, etc.), sets up your Diary (`SIM_LEDGER.md`), merges cleanly into any existing `AGENTS.md`, and writes your `START_PROMPT.md`.

### Whenever you open a fresh chat or switch AI models:
```bash
crsi-status
```
Gives the new AI a 1-page briefing: your recent Diary entries, failed ideas to avoid, any unfinished backup snapshot, lessons from your other projects, and which tools are installed on your PC.

### Whenever you want to WATCH AI live in a visual dashboard (like ComfyUI):
```bash
crsi-ui
```
Opens a free, local web app in your browser where you can watch the 6 safety steps light up live, click **Run Safety Check** or **Undo Pending Backup**, toggle **Simple Mode** / **Under-the-Hood**, or drag-and-drop a Diary file with zero terminal commands!

### When sharing safe lessons with friends:
```bash
crsi-sync export-community
```
This removes your private project names, emails, and file paths and outputs a clean `COMMUNITY_LESSONS.md` file you can share freely!

---

## 4. Your 3-Step "Try It Today" Checklist

1. **Peek at your example Diary** (`examples/workspace_triage_eval/`) or root `SIM_LEDGER.md` to see how scores went from `3/10` -> `10/10` even across different AI models.
2. **Pick ONE of your existing project folders** and run `crsi-init .` inside it (or run `crsi-status` when switching AI models).
3. **Use `non_coder_pack/`** whenever you want to help a friend automate a Google Sheet using only the Gemini Web App!
