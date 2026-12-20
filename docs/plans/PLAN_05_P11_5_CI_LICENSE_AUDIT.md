# Plan 11, Phase 11.5 — CI, License & Supply-Chain Audit Report

- **Phase:** Plan 11, Phase `11.5` + `11.5b` (`[VERIFICATION]`) — **Status: `[x]` Complete (`8/8` Remote CI Green)** (`2026-12-20`, commit `38e09c8`, run [`50567972536`](https://github.com/JamesGuillermo/Learning_RSI/actions/runs/50567972536): `151/151` `ruff` cleanup `SIM-0199`, Linux `bwrap` + `plan10_independent_replication` `CRSI_HOME` `SIM-0200`, `plan10_ood_benchmark` `CRSI_HOME` `SIM-0201`, Python 3.11 PEP 701 f-string `SIM-0202`, static PEP 701 guard + `RULE-0005`/`RULE-0006` `SIM-0203`, `AGENTS.md` Plan 8 byte budget trim `SIM-0204`)
- **Evidence Tier:** `mechanism_test`
- **Verification Suite:** `tests/test_plan11_ci_license_supply_chain_audit.py` (6/6 passing, paired with `tests/test_hygiene.py`, `tests/test_plan8_no_prose_audit.py`, and full `eval_suite/eval.py`)
- **Production / Config Files Modified:** `.github/workflows/ci.yml`, `_crsi_build.py` (`2 / <=3` scope cap)

---

## 1. GitHub Actions CI & Supply-Chain Audit

### 1.1 Hardening Applied in `.github/workflows/ci.yml`

| # | Control | Before | After | Result |
| --- | --- | --- | --- | --- |
| 1 | Least-privilege token permissions | Omitted (inherited repo default) | Top-level `permissions: { contents: read }` (zero `write` / `id-token` / `packages` scopes) | **PASS** |
| 2 | Third-party Action pinning | Floating major tags (`@v4`, `@v5`) | Pinned to verified dereferenced 40-char commit SHAs (verified via GitHub `/git/commits/<sha>` API) | **PASS** |
| 3 | Job timeout caps | Omitted | `timeout-minutes: 20` (`test`), `15` (`optional-ml`), `15` (`lint-and-coverage`) | **PASS** |
| 4 | OS / Python matrix | `ubuntu-latest`, `windows-latest` × Python `3.11`, `3.12`, `3.13` | Preserved unchanged | **PASS** |
| 5 | Zero-dependency core install | `python -m pip install --no-deps --no-build-isolation -e .` | Preserved unchanged | **PASS** |

Verified dereferenced commit SHAs pinned in `.github/workflows/ci.yml`:
- `actions/checkout@11d5960a326750d5838078e36cf38b85af677262` (`# v4` — commit `backport fixes to releases-v4 (#2524)`)
- `actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065` (`# v5` — commit `Bump ts-jest from 29.1.2 to 29.3.2 (#1081)`)
- `actions/setup-node@49933ea5288caeca8642d1e84afbd3f7d6820020` (`# v4` — commit `Bump @action/cache from 4.0.2 to 4.0.3 (#1262)`)

### 1.2 Remote CI Freshness vs. Local Reproduction (Honest Status)

| Target / Environment | Status | Evidence |
| --- | --- | --- |
| Remote GitHub Actions (`origin/main` @ `6d9c898`) | **PASS (STALE)** | Run `48008644085` passed 8/8 jobs (`ubuntu-latest`/`windows-latest` × Python `3.11`/`3.12`/`3.13`, `optional-ml`, `lint-and-coverage`). |
| Remote GitHub Actions (Horizon-1 `HEAD` @ `38e09c8`) | **`PASS (8/8)`** | Run [`50567972536`](https://github.com/JamesGuillermo/Learning_RSI/actions/runs/50567972536): `ubuntu-latest` & `windows-latest` × Python `3.11`/`3.12`/`3.13`, `Lint (ruff) & Coverage`, and `Optional ML (scikit-learn)` all **`success`** (`478` tests, `0` ruff errors). |
| Local Windows / Python `3.13.5` — `test` job steps | **PASS** | Full `unittest` suite, `eval_suite/eval.py` (`5/5`, `score=1.000`), `harness_eval` (`6/6`), `readiness_sim`, `sim_ab_benchmark`, `eval_condition_c_vs_b`, `eval_gist_recall`, `workspace_triage_eval`, all 5 workflow evaluators, and `crsi-status`/`crsi-run`/`crsi-ui --help` all exited `0`. |
| Local Windows / Python `3.13.5` — `lint-and-coverage` (`ruff`) | **PASS (Phase `11.5b`)** | `ruff check crsi_kit eval_suite tests examples` exited `0` (`All checks passed!`) after resolving all 151 errors across 17 files (`SIM-0199`). |
| Local Windows / Python `3.13.5` — `optional-ml` & `coverage` | **`UNVERIFIED`** | `scikit-learn` and `coverage` are not installed in the base zero-dep local Python environment; verified in CI on `ubuntu-latest` once pushed. |

### 1.3 CI-Blocking `ruff` Lint Cleanup (Resolved in Phase `11.5b` — `SIM-0199`)

All **151 errors** (`63 E702`, `46 F401`, `37 E701`, `3 E401`, `1 F541`, `1 E731`) across 17 files were resolved without weakening any test, `ruff` rule, or `module_size_ratchet` cap:
- Preserved backward-compatibility re-exports via explicit `X as X` in `crsi_kit/eval_contract.py` (16) and `crsi_kit/loop_runner.py` (15), removing only genuinely unused imports.
- Preserved tight line budgets: `crsi_kit/controller_store.py` (`732 / 732` lines via `contextlib.suppress`), `crsi_kit/arch_graph.py` (`294 / < 300` lines), and `examples/real_transfer_trial/plan11_human_trial.py` (`442 / < 450` lines) — diagnosing and fixing `SIM-0198` line-budget rejections cleanly.
- Verified `ruff check crsi_kit eval_suite tests examples` exits `0` (`All checks passed!`), `python eval_suite/eval.py` passes `5/5` (`score=1.000`), and `python -m crsi_kit.harness_eval --project-dir .` passes `6/6` (`score=1.000`).

---

## 2. License & Dependency Audit (Plan 05 Rule 11)

| Component / Scope | Package | Version Checked | License (Verified via PyPI / Repo) | Policy Status |
| --- | --- | --- | --- | --- |
| Core package | `crsi-kit` | `0.9.2.1` | `MIT` (`LICENSE` + `pyproject.toml`) | **PASS** |
| Core runtime deps | *(none — 100% Python 3.11+ stdlib)* | `>=3.11` | `PSF-2.0` (Python stdlib + SQLite public domain) | **PASS** |
| Optional `[ml]` extra | `scikit-learn>=1.4` | `1.10.0` | `BSD-3-Clause` | **PASS** |
| Optional `[ml]` transitive | `numpy` | `2.5.5` | `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0` | **PASS** |
| Optional `[ml]` transitive | `scipy` | `1.18.1` | `BSD-3-Clause` (`OSI Approved :: BSD License`) | **PASS** |
| Optional `[ml]` transitive | `joblib` | `1.6.0` | `BSD-3-Clause` | **PASS** |
| Optional `[ml]` transitive | `threadpoolctl` | `3.8.0` | `BSD-3-Clause` | **PASS** |
| CI-only lint tool | `ruff` | `0.17.7` | `MIT` | **PASS** |
| CI-only coverage tool | `coverage` | `7.18.0` | `Apache-2.0` | **PASS** |
| Optional Linux OS sandbox | `bubblewrap` (`bwrap`) | OS package | `LGPL-2.0-or-later` (optional OS CLI per ADR-0001 / Rule 11) | **PASS** |

- **AST Import Purity:** Automated scan over all 53 `.py` files under `crsi_kit/` confirms zero third-party imports outside the guarded optional `sklearn` import in `crsi_kit/ml_advisor.py`.

---

## 3. Wheel Packaging & PEP 427 `RECORD` Integrity

- Fixed `_crsi_build.py` to bundle root `LICENSE` into `{dist_info}/LICENSE` (failing loudly if `LICENSE` is absent) for both `build_wheel` and `build_editable`.
- `tests/test_plan11_ci_license_supply_chain_audit.py` builds both standard and editable wheels in an isolated temp directory and verifies:
  1. `{dist_info}/LICENSE` matches root `LICENSE` byte-for-byte.
  2. Every zip member (except `{dist_info}/RECORD`) has an exact PEP 427 `sha256=<urlsafe-b64>` digest and byte size in `RECORD`, and `RECORD` itself is unhashed (`,,`).
  3. All 59 runtime assets under `crsi_kit/` (53 `.py`, 5 `.js`, 1 `.html`) are packed into the standard wheel.
