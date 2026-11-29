# Google Sheets + Apps Script (`clasp`) Workflow Kit

Use this kit to safely build, test, and deploy Apps Script (`Code.gs`) automations with CRSI + SIM protection.

## 1. Local Guardrail Check (Before Touching Drive)
```powershell
python workflows/sheets_appscript/eval.py
```

## 2. Run a CRSI Cycle on `Code.gs`
```powershell
python -m crsi_kit.loop_runner snapshot --target workflows/sheets_appscript/Code.gs --eval-cmd "python workflows/sheets_appscript/eval.py"
# Edit workflows/sheets_appscript/Code.gs (1 focused change)
python -m crsi_kit.loop_runner evaluate --problem-id APPSCRIPT_RULE --model "Gemini 4 Hydrogen (High)" --rationale "<why>" --predicted "All checks pass"
```

## 3. Attach to Your `SIM_Master_Ledger` Sheet via `clasp` (Optional)
1. Open your `SIM_Master_Ledger` Sheet -> **Extensions -> Apps Script**, copy its **Script ID** from Project Settings, or run `clasp login` once in PowerShell.
2. In a staging folder (or here), bind with:
   ```powershell
   clasp clone <SCRIPT_ID>
   ```
3. Push validated `Code.gs` and `appsscript.json`:
   ```powershell
   clasp push
   ```
