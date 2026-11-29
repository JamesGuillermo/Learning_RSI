# Google Drive + Docs + Slides Pipeline Kit

Convert structured notes or `SIM_LEDGER.md` into clean Google Docs (uploaded natively via `gdrive`) and density-guarded Google Slides outlines.

## 1. Local Guardrail Check
```powershell
python workflows/drive_docs_slides/eval.py
```

## 2. Upload or Update a Google Doc Directly via `gdrive`
Because `gdrive` supports native conversion, you can push any generated `.md` file straight into your `Antigravity_CRSI` folder (`<YOUR_DRIVE_FOLDER_ID>` from your local `crsi_cloud_config.json`):
```bash
gdrive mutate upload <local_summary.md> --mime-type "application/vnd.google-apps.document" --parent <YOUR_DRIVE_FOLDER_ID>
```
Or update an existing Doc in place (keeping its URL & permissions):
```powershell
gdrive mutate update <DOC_FILE_ID> <local_summary.md>
```
