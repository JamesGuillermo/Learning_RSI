# AEGL Stage B External OSS Subset — Audit Report (Pre-Import Gate)

- **Status:** **`IMPORT BLOCKED` — awaiting explicit maintainer review & approval**
- **Date:** `2026-12-20`
- **Governing Spec:** `docs/plans/AEGL_PREREGISTRATION.md` (§2, §4, §5.4) & `INV-09`
- **Payloads Imported:** **`0`** (zero third-party repositories, patches, tarballs, or dataset rows downloaded or vendored)
- **Target Phase for Execution (post-approval):** AEGL Phase `6.1` (`replication_holdout`, `N >= 10`, `K = 2`)

## 1. Contamination & Test-Rigidity Caveat

Per `docs/plans/AEGL_PREREGISTRATION.md` §4 (reference #5), OpenAI's February 2026 audit of `princeton-nlp/SWE-bench_Verified` documented both **test-rigidity flaws** and **training-data contamination** across public OSS issue benchmarks. Therefore:

1. Public SWE-bench Verified scores cannot serve as AEGL's sole primary efficacy benchmark (Stage A fresh local convention tasks remain primary).
2. Any Stage B external replication task imported after approval MUST pass per-instance oracle audit (failing unpatched commit, passing reference fix without brittle error-string overfitting) and repo-level split grouping so no candidate rule is drafted from any replication repo.

## 2. Candidate Repository Pool Audit Matrix

| Candidate Repository | License (Per-Repo Verification Status) | Provenance | Contamination Risk | Local Runner Feasibility | Import Decision |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `princeton-nlp/SWE-bench_Verified` (meta-harness) | Harness: **MIT**; exact HF dataset YAML tag & 12-repo matrix: **unverified** (requires maintainer audit prior to import) | OpenAI + SWE-bench team (Aug 2024) | **High / Documented** (Feb 2026 OpenAI audit) | Requires Docker / isolated Linux env + third-party deps (exceeds Windows stdlib-only core runner) | **BLOCKED (pending review)** |
| Permissive stdlib-only Python OSS repos (TBD shortlist, e.g., MIT/BSD/Apache-2.0) | Individual LICENSE files + commit SHAs **unverified** (not fetched in Ticket `1.2`) | Direct upstream Git tags/commits | **Medium–High** (pre-cutoff commits) — prefer post-cutoff issues if available | High if `pytest`/`unittest` runs cleanly offline in isolated venv | **BLOCKED (pending shortlist approval)** |

## 3. Required Maintainer Approval Checklist Before Any Stage B Import

1. Verify exact `SPDX` license + attribution requirement for each selected upstream repository and issue/test patch.
2. Record exact commit SHAs, issue URLs, and post-cutoff timestamps to minimize pretraining contamination.
3. Confirm isolated offline runner feasibility (container or pinned venv outside `crsi-kit`'s zero-dep stdlib core).
4. Run `python -m crsi_kit.aegl_benchmark verify-discriminability` on every candidate task and exclude brittle/flaky oracles (`EXCL_ORACLE_FLAKY`).
5. Freeze `replication_holdout` SHA-256 hashes before Phase `6.1` execution.

> **Note:** Until all 5 checks above are signed off by the maintainer, `examples/aegl_bench/stage_b_manifest_skeleton.json` MUST remain `"payloads_imported": false` with `"tasks": []`.
