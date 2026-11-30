# Real Self-Hosting & Cross-Model Transfer Results

## 1. Real Self-Hosting Evidence (`Learning_RSI` v0.7.0 → v0.8.0 Dogfooding Trace)

Starting in **v0.7.0 Phase 0** and continuing through every **v0.8.0** phase, every change to `crsi-kit` itself was routed through `crsi-run` (`snapshot` / `worktree`), guarded by native `eval_suite/eval.py`, and enforced by a strict Git `pre-commit` hook (`crsi-sim log-check --staged --strict`):

- **Real failures caught, auto-discarded, and logged (never hidden):**
  - `SIM-0008` (`Baseline`, `0.000`): Caught `unittest discover -s tests -t .` `ImportError` because `tests/` has no `__init__.py` — immediately switched to `PYTHONPATH=<cwd>` isolation without `-t .`.
  - `SIM-0010` (`Rejected`, `1.000 -> 0.000`): Caught worktree `PYTHONPATH` import leak + missing `shutil` import inside an isolated Git worktree; automatically discarded the worktree with **zero residue** in main (`SIM-0011`, `SIM-0012`).
  - `SIM-0025` (`Accepted`): Caught that root `.gitignore` excluded `sim_ledger.json` / `SIM_LEDGER.md`, blocking cross-device `git pull` memory transfer; fixed and enabled `test_hygiene.py` privacy scanning on the committed ledger.
  - `SIM-0034` (`Rejected`, `1.000 -> 0.667`): During v0.8.0 Phase 2, caught a wrong keyword argument (`force_python_fallback` vs `use_fts5`) in the new test; auto-discarded the worktree cleanly and passed on retry (`SIM-0035`).
  - `SIM-0036` (`Rejected`, `1.000 -> 0.667`): During v0.8.0 Phase 3, caught that putting the standalone English preposition `"on"` in `_POLARITY_AXES` caused a polarity false-negative on `"orders table"`; auto-discarded, refined to explicit `"turn on"` / `"switch on"` phrases, and passed cleanly (`SIM-0037`).
- **Real harness self-improvement:**
  - `SIM-0030` (`Accepted`, 198 ms Tier 1 `harness_eval`): Graduated 3 proven lessons (`SIM-0018`, `SIM-0023`, `SIM-0024`) into `Learning_RSI/AGENTS.md` via `crsi-sim promote` inside a guarded `crsi-run snapshot`.
- **Dogfooding coverage since Phase 0:** Verify anytime with `crsi-sim log-check --coverage` (`100.0%`).
- **Risk advisor & temporal ML holdout calibration:** Verify anytime with `crsi-sim calibrate`.

---

## 2. Live Human-Run Cross-Model Transfer Trial (Protocol in `PROTOCOL.md`)

_Status: Tooling ready (`python examples/real_transfer_trial/record_trial.py record|summary`). Fill in after executing live human-run Arms A / B / C across fresh chats (~1–2 hours) and real-project field trials (`templates/FIELD_TRIAL_LOG.md`)._

| Arm | Model | SIM Used? | Tasks Solved | Tokens | Attempts | Val Time (s) | Repeat Failures | Regressions | Cost / Verified Change |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Arm A** (Checkpoint) | `<model-A>` | Build ledger | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ |
| **Arm B** (Treatment) | `<model-B>` | Yes (`Box 0` + `crsi-status`) | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ |
| **Arm C** (Control) | `<model-B>` | No | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ |
