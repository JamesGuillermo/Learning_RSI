# Google Colab (`.ipynb`) Automation & CRSI Kit

Write clean Python using `# %%` cell markers, test every cell locally via `eval.py`, build `.ipynb`, and push straight to Google Colab in Drive.

## 1. Test Locally Before Uploading to Colab
```powershell
python workflows/colab_notebooks/eval.py
```

## 2. Build `.ipynb` & Upload to `Antigravity_CRSI` in Drive
```bash
python workflows/colab_notebooks/notebook_builder.py workflows/colab_notebooks/starter_crsi_analysis.py --out .crsi_sync/starter_crsi_analysis.ipynb
gdrive mutate upload .crsi_sync/starter_crsi_analysis.ipynb --mime-type "application/vnd.google.colaboratory" --parent <YOUR_DRIVE_FOLDER_ID>
```

To update an existing Colab notebook in place (keeping its Colab URL):
```powershell
gdrive mutate update <COLAB_FILE_ID> .crsi_sync/starter_crsi_analysis.ipynb
```
