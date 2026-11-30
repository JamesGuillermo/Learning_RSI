# Real Self-Hosting & Cross-Model Transfer Results

## 1. Real Self-Hosting Evidence (`Learning_RSI` v0.7.0 Dogfooding Trace)

Starting in **v0.7.0 Phase 0**, every change to `crsi-kit` itself was routed through `crsi-run` (`snapshot` / `worktree`), guarded by native `eval_suite/eval.py`, and enforced by a strict Git `pre-commit` hook (`crsi-sim log-check --staged --strict`):

- **Real failures caught and logged (not hidden):**
  - `SIM-0008` (`Baseline`, `0.000`): Caught `unittest discover -s tests -t .` `ImportError` because `tests/` has no `__init__.py` — immediately switched to `PYTHONPATH=<cwd>` isolation without `-t .`.
  - `SIM-0010` (`Rejected`, `1.000 -> 0.000`): Caught worktree `PYTHONPATH` import leak + missing `shutil` import inside an isolated Git worktree; automatically discarded the worktree with **zero residue** in main and logged the failure before retrying cleanly (`SIM-0011`, `SIM-0012`).
  - `SIM-0025` (`Accepted`): Caught that root `.gitignore` excluded `sim_ledger.json` / `SIM_LEDGER.md`, blocking cross-device `git pull` memory transfer; fixed and enabled `test_hygiene.py` privacy scanning on the committed ledger.
- **Real harness self-improvement:**
  - `SIM-0030` (`Accepted`, 198 ms Tier 1 `harness_eval`): Graduated 3 proven lessons (`SIM-0018`, `SIM-0023`, `SIM-0024`) into `Learning_RSI/AGENTS.md` via `crsi-sim promote` inside a guarded `crsi-run snapshot`.
- **Dogfooding coverage since Phase 0:** Verify anytime with `crsi-sim log-check --coverage` (target: `100.0%`).
- **Risk advisor calibration:** Verify anytime with `crsi-sim calibrate`.

---

## 2. Live Human-Run Cross-Model Transfer Trial (Protocol in `PROTOCOL.md`)

_Status: Ready to run. Fill in after executing Arms A / B / C across fresh chats (~1–2 hours) and real-project field trials (`templates/FIELD_TRIAL_LOG.md`)._

| Arm | Model | SIM Used? | Tasks Solved | Repeated Arm-A Failures | Unreverted Regressions | Notes |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **Arm A** (Checkpoint) | `<model-A>` | Build ledger | _TBD_ | _TBD_ | _TBD_ | 5 cycles building initial ledger |
| **Arm B** (Treatment) | `<model-B>` | Yes (`Box 0` + `crsi-status`) | _TBD_ | _TBD_ | _TBD_ | 3 cycles in fresh chat |
| **Arm C** (Control) | `<model-B>` | No | _TBD_ | _TBD_ | _TBD_ | 3 cycles in fresh chat without ledger |
