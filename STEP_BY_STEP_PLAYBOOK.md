# Complete Step-by-Step Playbook (Explained Like You're 10!)

Welcome! If you ran `crsi-init .` and thought *"Okay... now what do I click?!"* — **this guide is for you.**  
Zero confusing jargon. Just follow the exact steps below for whatever kind of work you're doing today.

---

## First: What Is That `M↓ WORKFLOW.md` File?

If you see files with **`M↓`** next to them (like `M↓ WORKFLOW.md`, `M↓ README.md`, `M↓ SIMPLE_GUIDE.md`):
- **`M↓` means "Markdown"** — a fancy name for a **simple instruction page** (like a clean notebook with headings and bullet points).
- You do **not** run `.md` files like computer programs. You just **read** them!
- Inside the **`workflows/`** folder, each `WORKFLOW.md` is just a **separate recipe card** for a different app:
  - `workflows/sheets_appscript/WORKFLOW.md` → Recipe card for **Google Sheets + Apps Script**
  - `workflows/fullstack_web/WORKFLOW.md` → Recipe card for **Web Apps** (TypeScript, Next.js, Firebase, Supabase, Convex, Vercel)
  - `workflows/gmail_calendar/WORKFLOW.md` → Recipe card for **Gmail + Calendar**
  - `workflows/drive_docs_slides/WORKFLOW.md` → Recipe card for **Google Drive + Docs + Slides**
  - `workflows/colab_notebooks/WORKFLOW.md` → Recipe card for **Google Colab**

You only need to look at the **one** recipe card that matches what you're working on today!

---

## Part 1: "I Just Ran `crsi-init .` — What Do I Do Next?"

Think of `crsi-init .` like opening a **brand-new school binder** inside your project folder. It put 4 helpful things inside your folder:

1. **`START_PROMPT.md`** → Your **Copy-Paste Message** to give AI so it plans first and never wastes your time.
2. **`SIM_LEDGER.md`** (and `sim_ledger.json`) → Your **Diary** where AI writes down what worked and what broke.
3. **`eval_suite/eval.py`** → Your **Automatic Quiz** that checks if your project still works after an edit.
4. **Rule files (`AGENTS.md`, `.agents/`, `.github/`, `.cursor/`)** → **Sticky Notes on the Wall** so Antigravity, VS Code Copilot, or Cursor automatically remember your rules.

### Follow These 4 Simple Steps Right After Running `crsi-init .`:

#### Step 1: Open `START_PROMPT.md`
Click on `START_PROMPT.md` in your new folder and copy **Box 1** (if you are using Antigravity, VS Code, or Cursor) or **Box 2** (if you are chatting on `gemini.google.com`).

#### Step 2: Paste It Into Your AI Chat + Add Your Goal (Plan First!)
Paste that message, then add what you actually want to build or fix—**and tell it to stop after giving you the plan!**

**Example you can copy:**
> *(Paste Box 1 from `START_PROMPT.md`)*
>
> **My Goal:** I want to turn this compliance checklist into an easy-to-fill Google Sheet with Apps Script automation. Give me a plain-English plan first — no code yet — so I can check if it makes sense for me.

#### Step 3: Approve One Small Step at a Time (Build + Auto-Test)
Once you read the AI's plan and like it, reply:
> **"I approve Step 1. Follow CRSI: snapshot first, make ONE small change, run the check, undo if it fails, and log what happened."**

- If you are in **Antigravity**, the AI will run `crsi-run snapshot` → make 1 edit → run `crsi-run evaluate` for you!
- If you want to run the check yourself in the terminal, it's just:
  ```bash
  # 0. Starting a new chat or switching models? Print a quick handoff briefing first:
  crsi-status

  # 1. Save a backup copy + check starting score (won't overwrite a pending snapshot)
  crsi-run snapshot --target <file_you_are_editing> --eval-cmd "python eval_suite/eval.py"

  # 2. Let AI (or you) make ONE small edit to that file (use `crsi-run abort` to undo anytime)

  # 3. Grade the edit (keeps verified edits, auto-undoes regressions, writes in your Diary!)
  #    Default `--gate auto` accepts non-regressing edits at 1.0 baseline, and requires strict > otherwise.
  crsi-run evaluate --problem-id "MY_FIX" --model "MyModel" --rationale "What we changed and why" --predicted "All checks pass"
  ```

#### Step 4: Check Your Diary (`SIM_LEDGER.md`)
Open `SIM_LEDGER.md` in your folder anytime to see a neat table of every experiment (`Accepted` = kept, `Rejected` = automatically undone so nobody tries that mistake again!).

---

## Part 2: Choose Your Type of Work (Step-by-Step by Workflow)

Find the type of work you're doing today and follow **only** that section!

---

### Work Type A: Google Sheets + Apps Script (`Code.gs`, Formulas, Compliance Trackers)
*Best for: tracking forms, auto-calculating columns, coloring rows, compliance logs.*

1. **In your project folder:** Run `crsi-init .` (if you have `appsscript.json` or `.gs` files, it detects `apps_script` automatically!).
2. **Test your script BEFORE touching your real Google Sheet:**
   - Look at `workflows/sheets_appscript/Code.gs` for a safe starter template.
   - Run the safety quiz (checks for syntax errors and dangerous delete commands):
     ```bash
     python path/to/Learning_RSI/workflows/sheets_appscript/eval.py
     ```
3. **Make changes safely:**
   - Always test on a **copy** of your Sheet first or check with `eval.py` + `crsi-run`.
   - Ask Antigravity: *"Check `SIM_LEDGER.md` first, propose 1 change to `Code.gs`, run `eval.py`, and log the result."*
4. **Send to Google Sheets (when ready):** Copy-paste your tested `Code.gs` into **Extensions → Apps Script**, or push with `clasp push`.

---

### Work Type B: Full-Stack Web Apps (`TypeScript`, `JavaScript`, `Next.js`, `Vercel`, `Firebase`, `Supabase`, `Convex`)
*Best for: clinic dashboards, appointment forms, compliance scanners, React/Next.js web apps.*

1. **Initialize the repo:** Open your web project folder and run:
   ```bash
   crsi-init .
   ```
   It automatically detects `typescript`, `nextjs`, `vercel`, `firebase`, `supabase`, or `convex` and sets the best check command (like `npm run typecheck` or `npm test`).
2. **Run the built-in Safety Guardrail Check:**
   Run this against your web repo to catch leaked API keys, wide-open `firestore.rules`, client-side Supabase secret keys, or real personal emails accidentally left in test files:
   ```bash
   python path/to/Learning_RSI/workflows/fullstack_web/eval_stack.py --project-dir .
   ```
   *(Add `--run-tsc` if you also want it to check TypeScript errors!)*
3. **Fix bugs one by one with CRSI:**
   - Open `START_PROMPT.md` in that repo, paste it to your AI (in Antigravity, VS Code, or Cursor).
   - Every time you fix a tricky `supabase` RLS bug, `firebase` rule, or `vercel` config issue, tag it (`--stack-tags supabase typescript`) so your Diary remembers that exact lesson for your next web app too!

---

### Work Type C: Gmail + Google Calendar (Emails & Schedule Cleanup)
*Best for: sorting messy inboxes, catching urgent client/clinic emails, finding overlapping meetings.*

1. **Customize what "urgent" means to you:**
   Edit `workflows/gmail_calendar/triage_rules.json` (add your own urgent words, keep `"auto_send": false` so AI **never** sends emails behind your back!).
2. **Verify the safety rules still pass:**
   ```bash
   python workflows/gmail_calendar/eval.py
   ```
3. **Use it inside Antigravity:**
   Open `workflows/gmail_calendar/WORKFLOW.md` and paste the **Antigravity Daily Triage Prompt**. Antigravity will read your inbox & calendar, create **drafts only**, warn you about double-bookings, and wait for your okay before sending or moving anything.

---

### Work Type D: Google Drive + Docs + Slides (Reports, Notes, Presentations)
*Best for: turning messy notes into neat Google Docs or clean Slide decks.*

1. **Why this helps:** Prevents giant walls of text on slides (keeps slides clean with `<= 5` bullets per slide) and builds tidy Markdown Docs.
2. **Check the safety builder:**
   ```bash
   python workflows/drive_docs_slides/eval.py
   ```
3. **Ask Antigravity to build & upload:**
   Tell Antigravity: *"Turn my notes into a Doc/Slides outline using `workflows/drive_docs_slides/pipeline_builder.py`, verify it with `eval.py`, and upload the Doc to my Drive folder using `gdrive`."*

---

### Work Type E: Python + Google Colab (`.ipynb` Notebooks)
*Best for: data cleanup, charts, CSV processing, or analysis notebooks.*

1. **Write normal Python with `# %%` markers** (like `workflows/colab_notebooks/starter_crsi_analysis.py`):
   - `# %% [markdown]` = a text heading cell
   - `# %%` = a Python code cell
2. **Test every cell locally in 1 second BEFORE uploading to Colab:**
   ```bash
   python workflows/colab_notebooks/eval.py
   ```
   This builds the `.ipynb` file and runs all code cells on your computer so you catch crashes immediately without waiting for Colab!
3. **Build & upload to Google Drive (opens right in Colab):**
   ```bash
   python workflows/colab_notebooks/notebook_builder.py your_script.py --out your_notebook.ipynb
   ```
   Then upload `your_notebook.ipynb` to Google Drive (or ask Antigravity to upload it via `gdrive`).

---

### Work Type F: Zero-Code / Non-Coder Mode (Google Sheets + Gemini Web Only)
*Best for: friends who don't use VS Code, Antigravity, Python, or terminals at all.*

Open `non_coder_pack/README_NON_CODERS.md` and follow its 3 steps:
1. Import `non_coder_pack/SIM_Master_Ledger_Template.csv` into a new Google Sheet named `SIM_Master_Ledger`.
2. *(Optional)* Paste `non_coder_pack/Apps_Script_Starter.gs` into **Extensions → Apps Script** to get a `SIM Diary` menu.
3. Save `non_coder_pack/GEMINI_WEB_START_PROMPT.md` as a Gemini Gem or paste it at the start of any `gemini.google.com` chat along with your Sheet rows.

---

## Part 3: New Computer, Switching Accounts, or Sharing With Friends

### Setting Up a Brand-New Work PC (Windows / Mac / Linux)
1. Clone or copy this repository.
2. Run inside the repository folder:
   ```bash
   pip install -e . --no-deps --no-build-isolation
   crsi-setup --install-antigravity
   ```
3. Done! `crsi-ui`, `crsi-status`, `crsi-init`, `crsi-run`, `crsi-sim`, `crsi-sync`, and `crsi-setup` now work in every folder.

### Switching Google Accounts (Personal vs. Work)
Your private account IDs live safely in `~/.crsi/profiles.json` (never inside GitHub!):
```bash
# Save a profile for a new account
crsi-setup --profile work --account work@example.com --folder-id <DRIVE_FOLDER_ID> --sheet-id <SHEET_ID> --doc-id <DOC_ID>

# Switch between accounts anytime
crsi-setup --use-profile personal
crsi-setup --use-profile work
```

### Sharing Lessons Safely With Friends (Without Leaking Private Info!)
Run:
```bash
crsi-sync export-community
```
This creates `.crsi_sync/COMMUNITY_LESSONS.md` with **all** emails, home paths, Drive URLs, and project names removed—so you can share helpful coding/Workspace lessons safely!

---

## Part 4: Quick FAQ (If You Ever Feel Stuck)

- **Do I HAVE to type `crsi-run` commands myself?**  
  **No!** If you are inside Antigravity, just tell Antigravity: *"Read `START_PROMPT.md` and run the `crsi-run` checks for me."* You only review the plan and approve changes.
- **What if I just want to brainstorm and NOT edit code yet?**  
  Use Stage 1 of `START_PROMPT.md` (*"Give me the plan first, no code yet"*). Nothing gets modified until you say yes.
- **How do I make sure I didn't accidentally put private info before pushing to GitHub?**  
  Run `python -m unittest discover -s tests -v`. If it says `OK`, your publishable files passed the privacy hygiene check!
