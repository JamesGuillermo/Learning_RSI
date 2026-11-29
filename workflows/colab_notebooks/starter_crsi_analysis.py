# %% [markdown]
# # CRSI SIM Ledger Analytics (Colab + Local Compatible)
# Runs both locally in Python and in Google Colab to summarize acceptance rates and score deltas.

# %%
import json
from pathlib import Path

SAMPLE_LEDGER = {
    "project": "ColabDemo",
    "entries": [
        {"id": "SIM-0001", "problem_id": "BASELINE", "verdict": "Baseline", "score_delta": 0.0},
        {"id": "SIM-0002", "problem_id": "PARSE_FIX", "verdict": "Rejected", "score_delta": -0.1},
        {"id": "SIM-0003", "problem_id": "PARSE_FIX", "verdict": "Accepted", "score_delta": 0.25},
    ],
}

ledger_file = Path("sim_ledger.json")
data = json.loads(ledger_file.read_text(encoding="utf-8")) if ledger_file.exists() else SAMPLE_LEDGER
entries = data.get("entries", [])

# %%
accepted = [e for e in entries if e.get("verdict") == "Accepted"]
rejected = [e for e in entries if e.get("verdict") == "Rejected"]
net_gain = sum(float(e.get("score_delta") or 0.0) for e in accepted)

summary = {
    "project": data.get("project", "Unknown"),
    "total_entries": len(entries),
    "accepted": len(accepted),
    "rejected": len(rejected),
    "net_accepted_gain": round(net_gain, 4),
}
print(json.dumps(summary, indent=2))
