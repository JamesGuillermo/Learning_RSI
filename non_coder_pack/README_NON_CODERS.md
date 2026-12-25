# 3-Minute Non-Coder Setup Guide (Google Sheets + Gemini Web App · `v1.0.0`)

No Python, no terminal, and no coding editor required! Follow these 3 easy steps to give **Gemini Web** a real memory notebook so it stops repeating old mistakes.

---

## Step 1: Create Your `SIM_Master_Ledger` Google Sheet (1 Minute)
1. Open [Google Sheets](https://sheets.google.com) and create a **New blank spreadsheet**.
2. Name it **`SIM_Master_Ledger`**.
3. Click **File -> Import -> Upload** and upload `SIM_Master_Ledger_Template.csv` from this folder (choose **Replace spreadsheet**).

## Step 2: Add the Automatic Diary Helper (1 Minute, Optional)
1. Inside your `SIM_Master_Ledger` Sheet, click **Extensions -> Apps Script**.
2. Delete the empty placeholder function and paste the contents of `Apps_Script_Starter.gs` from this folder.
3. Click **Save** (`Ctrl+S`), then refresh your Google Sheet tab.
4. You will see a new **`SIM Diary`** menu at the top to auto-color `Accepted` (green) and `Rejected` (red) rows!

## Step 3: Save Your Gemini Web Prompt (1 Minute)
1. Open [Gemini](https://gemini.google.com) -> **Gem manager -> New Gem** (or just start a new chat).
2. Copy the prompt inside `GEMINI_WEB_START_PROMPT.md` into the Gem instructions (or paste it as your first message).
3. Whenever you start a project (like automating a form or compliance tracker), attach or paste rows from your `SIM_Master_Ledger` Sheet so Gemini learns from every past project without repeating old mistakes!

## Optional Bonus: Offline Visual Studio + Built-In Visual Guide (Zero Install!)
Want to see your Diary as a clean visual dashboard right inside your browser (100% private, zero external CDNs, nothing uploaded)?
1. Export your `SIM_Master_Ledger` Google Sheet via **File -> Download -> Comma Separated Values (.csv)**.
2. Double-click `crsi_kit/ui_assets/index.html` in your browser and drag-and-drop your `.csv` file into the drop zone.
3. Click the **Visual Guide** tab (or any **`?`** button) inside the page for an annotated plain-English tour of every chart and badge!
