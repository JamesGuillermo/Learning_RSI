# Reproducible Baseline Capture — Commit `6d9c898` (Phase 0.1)

> **Plan Reference:** `docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md` — Plan 0, Phase `0.1` (`[READ-ONLY]`)
> **Evidence Tier:** `mechanism_test` (local deterministic unit/self-eval/readiness/lint baseline; not a live LLM benchmark)
> **Capture Date:** `2026-12-12` (`+08:00`)

---

## 1. Environment & Repository State

| Field | Value |
| :--- | :--- |
| **Runtime Baseline Commit** | `6d9c898` — `release(v0.9.2.1): align roadmap/PLAN_05A with Layer C, update docs, and track CONVERSATION_LOG & diagrams (SIM-0115)` |
| **Current `HEAD` at Run Time** | `ea63fb4` — `docs: add Plan 05 LCOS master execution backlog` (parent `6d9c898`; docs-only diff limited to `docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md` and `docs/plans/ACTIVE_PLAN.json`; zero runtime code, test, or dependency changes) |
| **Branch** | `main` |
| **Package Version** | `crsi-kit 0.9.2.1` |
| **OS / Platform** | `Windows-11-10.0.26300-SP0` |
| **Python Version** | `Python 3.13.5` |
| **Additional Local Tools** | `ruff 0.17.6`, `node v22.17.1` |
| **Missing Local Tools** | `pytest` (not installed), `coverage` (not installed), `gh` (not installed) |
| **Host Isolation Env Vars** | `CRSI_HOME` = unset, `CRSI_CONTROLLER_DIR` = unset in host shell. Subprocess isolation is enforced inside individual unit tests (`TemporaryDirectory` + env overrides) and `eval_suite/eval.py` (prepends repo root to `PYTHONPATH` and sets `CI=true`). |
| **Ledger Snapshot (`crsi-status`)** | `sim_ledger.json`: `115` entries (`95` Accepted, `17` Rejected, `3` Baseline); no pending snapshot or worktree. |

---

## 2. Local Baseline Check Results (Verified)

All commands were executed sequentially from the repository root with zero runtime code modifications.

| Check | Exact Command | Exit Code | Duration (Wall) | Result / Counts | Status |
| :--- | :--- | :---: | :---: | :--- | :---: |
| **Unit Tests (`unittest`)** | `python -m unittest discover -s tests -v` | `0` | `101.16s` (`99.466s` unittest) | `193` tests run: `193` passed, `0` failed, `0` errors, `0` skipped | **PASS** |
| **Self-Eval (Fast / Tier 1)** | `python eval_suite/eval.py --fast-only` | `0` | `3.85s` | `3/3` checks (`score=1.000`): `py_compile` (32 files), `module_size_ratchet` (31 modules, cap=500), `privacy_hygiene` (3.2s) | **PASS** |
| **Self-Eval (Full / Tier 2)** | `python eval_suite/eval.py` | `0` | `42.82s` | `5/5` checks (`score=1.000`): `py_compile` (32 files), `module_size_ratchet` (31 modules), `privacy_hygiene` (0.7s), `unit_tests` (39 modules in 41.8s, `workers=5`), `readiness_sim` (39.6s) | **PASS** |
| **Readiness Simulation** | `python examples/readiness_sim/run_readiness_sim.py` | `0` | `26.75s` | `65/65` checks passed (`score=1.000`) | **PASS** |
| **Lint (`ruff`)** | `ruff check crsi_kit eval_suite tests examples` | `0` | `0.12s` | `All checks passed!` | **PASS** |
| **Harness Eval** | `python -m crsi_kit.harness_eval --project-dir .` | `0` | `0.16s` | `6/6` harness checks passed (`score=1.000`) | **PASS** |

---

## 3. Unrun / Unverified Checks (Explicitly `UNVERIFIED`)

Per the Execution Contract, checks that could not be executed locally are marked `UNVERIFIED` (never inferred or marked "pass"):

| Check | Command / CI Job | Status | Reason |
| :--- | :--- | :---: | :--- |
| **`pytest` runner** | `pytest` | **UNVERIFIED** | `No module named pytest` in local Python 3.13.5 environment (CI uses `python -m unittest discover -s tests -v`, not `pytest`). |
| **Coverage (`>=75%`)** | `coverage run -m unittest discover -s tests && coverage report -m --include="crsi_kit/*" --fail-under=75` | **UNVERIFIED** | `No module named coverage` in local Python 3.13.5 environment (Phase 0.1 forbids installing dependencies). |
| **Optional `[ml]` Job** | `ubuntu-latest / Optional ML (scikit-learn)` | **UNVERIFIED** | Not run locally (zero-dependency base environment). |
| **GitHub Actions CI (`6d9c898`)** | `.github/workflows/ci.yml` (`ubuntu-latest` + `windows-latest`, Python `3.11`/`3.12`/`3.13`, `optional-ml`, `lint-and-coverage`) | **UNVERIFIED** | `gh` CLI not installed locally; human must inspect the GitHub Actions tab for commit `6d9c898` and append any mismatch below. |
| **Additional CI Scripts** | `examples/sim_ab_benchmark/run_ab_benchmark.py`, `examples/cognitive_transfer_bench/*`, `examples/workspace_triage_eval/eval.py`, `workflows/*/eval*.py` | **UNVERIFIED** | Not executed in this Phase 0.1 capture (outside core unit/eval/readiness/lint checks). |

---

## 4. Comparison Notes vs. `README.md` & CI Claims (For Human Review)

- **Test Suite & Evaluator:** Local Windows Python 3.13.5 passed all `193` `unittest` cases, `65/65` readiness simulation checks, `5/5` full self-eval checks (`42.82s` vs `~68s` cited in `README.md`), `6/6` harness checks, and `ruff` lint (`0` warnings/errors).
- **Ledger Count Minor Delta:** `sim_ledger.json` has `115` entries (after `SIM-0115` in `6d9c898`), whereas `README.md` currently cites `114` ledger entries.
- **Agent Rule Consistency Check (Step 2):** Reviewed `AGENTS.md` and `.agents/rules/crsi-sim.md`; neither contradicts the Plan 05 Execution Contract (no auto-advance rule, no edit-without-plan rule).
- **Human Follow-Up Required:** Open the GitHub repository **Actions** tab to confirm whether commit `6d9c898` passed across all matrix jobs (`ubuntu-latest` + `windows-latest` on Python 3.11/3.12/3.13, `optional-ml`, and `lint-and-coverage`), and record any mismatch here before starting Phase `0.2`.

### GitHub Actions Manual Verification (Human To Fill In)

- Commit `6d9c898` CI status: `UNVERIFIED` _(pending human check in GitHub Actions tab)_
- Mismatches observed: `none recorded yet`
