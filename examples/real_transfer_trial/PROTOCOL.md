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
  - Record: tasks solved, repeat failures of Arm A's rejected ideas, cycles used, and regressions.
- **Arm C (Fresh Chat on Model 2 — WITHOUT SIM, 3 Cycles):**
  - Clone the Arm A code checkpoint **without** `sim_ledger.json` / `SIM_LEDGER.md`.
  - Open a brand-new chat window with `<model-B>` (no `crsi-status`, no ledger).
  - Run 3 cycles on the same remaining tasks and record the exact same metrics.

## Honest Reporting Rule
Record every outcome in [RESULTS.md](RESULTS.md) — even if Arm B and Arm C tie or show only small gains. Combine with your real-project observations from `templates/FIELD_TRIAL_LOG.md`.
