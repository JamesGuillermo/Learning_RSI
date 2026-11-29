# Dual-Model CRSI Evaluation Template (Hydrogen + Flash)

Use this pattern inside Antigravity when you want **Gemini 4 Hydrogen (High)** to act as the Proposer/Selector while delegating fast batch testing or cross-model transfer checks to **`flash` / `flash_lite`** subagents.

## Prompt Template (Paste into Antigravity)

```text
Run a Dual-Model CRSI cycle on this project using the `crsi-sim-loop` skill:

1. As Proposer (Gemini 4 Hydrogen High), read `sim_ledger.json` and `SIM_LEDGER.md`, inspect current failures, and choose 1 `problem_id` (avoiding any prior `Rejected` approaches).
2. State `Target`, `Rationale`, and `Predicted_Outcome`, then snapshot with `python -m crsi_kit.loop_runner snapshot`.
3. Make 1 focused harness edit.
4. Delegate batch case execution / cross-model check to a `flash` subagent via `invoke_subagent` (passing only the target harness and test cases) AND run the deterministic Python evaluator (`eval.py`).
5. As Selector, run `python -m crsi_kit.loop_runner evaluate` to accept or auto-revert, log the result to `sim_ledger.json`, and summarize what transferred cleanly to `flash`.
```
