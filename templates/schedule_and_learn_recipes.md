# Antigravity `/learn`, `/schedule`, and `/plan` Recipes for CRSI

## 1. Graduate Proven Fixes (`/learn`)
After 2+ `Accepted` cycles in `sim_ledger.json` solve a recurring pattern:
- Type `/learn` in Antigravity chat and say:
  > "Review `Accepted` entries in `sim_ledger.json` (and `SIM_Master_Ledger`) and persist the proven guardrails into our project skill/rule without adding rules that were marked `Rejected`."

## 2. Recurring Health Check (`/schedule`)
To periodically verify your Workspace/Python evaluators haven't drifted:
- Type `/schedule` in Antigravity chat and say:
  > "Every Monday at 9:00 AM, run `python examples/workspace_triage_eval/eval.py` (or my active project's `eval_suite/eval.py`), compare against the latest `sim_ledger.json` score, and alert me if score drops."

## 3. Multi-Step Harness Refactor (`/plan`)
When fixing multiple `problem_id` items at once:
- Type `/plan` in Antigravity chat and say:
  > "Plan one CRSI cycle per `problem_id` in `sim_ledger.json`—each cycle modifying only one target file, running `loop_runner.py`, and logging both accepted and rejected edits."
