# Real Cross-Model Transfer Experiment Protocol

This protocol measures **real LLM behavior** across fresh chats and model switches (distinct from the scripted mechanism simulation in `examples/sim_ab_benchmark/run_ab_benchmark.py`).

## Fixed Task Suite (15 Measurable Cases)
1. **10-Case Workspace Triage Eval:** `examples/workspace_triage_eval/eval.py` (starting from a reset `rules.json` at baseline `0.300`).
2. **5 Small Code-Repair Tasks:** e.g., Supabase owner RLS policy, Firestore rules non-wildcard check, Python tax rounding edge case, Apps Script safe-delete guard, and retry guard — each with an automated binary/numeric evaluator.

## Experimental Arms (~1–2 Hours Total)
- **Arm A (Model 1 — Build Initial SIM Ledger, 5 CRSI Cycles):**
  - Start fresh on Model 1 (`<model-A>`).
  - Run 5 `crsi-run` cycles (deliberately logging every `Rejected` dead-end as well as `Accepted` gains).
  - Save the resulting `sim_ledger.json` + `SIM_LEDGER.md` as the transfer checkpoint.
- **Arm B (Fresh Chat on Model 2 — WITH SIM Orientation, 3 Cycles):**
  - Open a brand-new chat window with `<model-B>`.
  - Paste **Box 0** from `START_PROMPT.md` (`crsi-status --query ... --context-budget 800`), then run 3 cycles.
- **Arm C (Fresh Chat on Model 2 — WITHOUT SIM, 3 Cycles):**
  - Clone the Arm A code checkpoint **without** `sim_ledger.json` / `SIM_LEDGER.md`.
  - Open a brand-new chat window with `<model-B>` (no `crsi-status`, no ledger).
  - Run 3 cycles on the same remaining tasks.

## Counterbalancing & 8 Required Metrics (`record_trial.py`)
To avoid human learning-order bias, alternate whether you run **Arm B first** (`--arm-order B_first`) or **Arm C first** (`--arm-order C_first`) across task batches. Record every arm immediately using `record_trial.py`:

```bash
python examples/real_transfer_trial/record_trial.py record \
  --arm B --model "<model-B>" --sim-used --arm-order B_first \
  --tasks-solved 3 --tasks-total 5 --attempts 3 \
  --input-tokens 12000 --output-tokens 3500 \
  --validation-seconds 42.5 --repeat-rejections 0 --regressions 0 \
  --cost-usd 0.18 --notes "Oriented with Box 0"

python examples/real_transfer_trial/record_trial.py summary
```

Metrics captured: (1) task success, (2) input/output tokens, (3) cycle attempts, (4) validation wall-clock time, (5) repeated Arm-A rejected failures, (6) unreverted regressions, (7) estimated cost & cost per verified change, and (8) arm order.

## Honest Reporting Rule
Record every outcome in [RESULTS.md](RESULTS.md) — even if Arm B and Arm C tie or show only small gains. Combine with your real-project observations from `templates/FIELD_TRIAL_LOG.md`.
