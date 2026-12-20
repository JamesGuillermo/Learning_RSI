# AEGL 2-Stage Hybrid Benchmark (`examples/aegl_bench/`)

Frozen benchmark suite for **AEGL Ticket 1.2** (`crsi.aegl_benchmark_manifest.v1`, aligned with `docs/plans/AEGL_PREREGISTRATION.md` §2, §5.4, and §6 `INV-01` / `INV-02` / `INV-09`).

## Stage A — Local Repo-Convention Suite (`manifest.json`)

- **Ownership & Dependencies:** Locally authored, MIT-licensed, 100% Python `3.11+` stdlib, zero external dependencies.
- **Task Design:** `36` non-obvious multi-file convention tasks (`starter/policy.py` + `starter/worker.py` + `reference/worker.py` + `test_oracle.py`). Each oracle fails on the unpatched starter and passes on the reference patch (`INV-01`).
- **Immutable Grouped Splits (`INV-02`):** Zero `task_id`, `convention_family`, `module_cluster`, `answer_token`, hidden-test hash, or file SHA-256 overlap across splits:
  - `train`: `N = 8` (`4` convention families × `2`)
  - `dev`: `N = 12` (`6` convention families × `2`)
  - `holdout`: `N = 16` (`8` convention families × `2` — untouched until one-shot Phase `4.2` evaluation)
- **Live `crsi-ui` Integration:** `crsi_kit/aegl_feed.py` reads `examples/aegl_bench/manifest.json` automatically as its fallback manifest, displaying `manifest_version`, split counts, SHA-256 hashes, and `Leaks: 0`.

## Stage B — External OSS Replication Audit (`stage_b_audit.md`, `stage_b_manifest_skeleton.json`)

- **Status:** **`IMPORT BLOCKED` — audit report & manifest skeleton ONLY.**
- Zero third-party OSS payloads, repos, or patches are downloaded or imported until per-repo license, contamination, provenance, and local-runner feasibility review receives explicit maintainer approval (`INV-09`).

## Legacy Synthetic Suites (Retained Distinctly)

- `examples/sim_ab_benchmark/` — strictly labeled `mechanism_test` (loop mechanics only, not live agent efficacy).
- `examples/cognitive_transfer_bench/` — strictly labeled `retrieval_diagnostic` / `mechanism_test` (never relabeled as `held_out_agent_trial` or `human_trial`).

## CLI Verification

```bash
python -m crsi_kit.aegl_benchmark validate examples/aegl_bench/manifest.json
python -m crsi_kit.aegl_benchmark audit-leakage examples/aegl_bench/manifest.json
python -m crsi_kit.aegl_benchmark verify-discriminability examples/aegl_bench/manifest.json
```
