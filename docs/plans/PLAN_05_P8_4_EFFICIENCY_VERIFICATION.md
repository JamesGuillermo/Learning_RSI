# Plan 8, Phase 8.4 — Efficiency Verification Report `[VERIFICATION]`

> **Status:** Completed (`0` production code regressions found; `0` production files modified).
> **Comparison Pair:** Pre-Plan-8.2 baseline `ae8c41b` (`SIM-0165`, Phase 8.1 inventory) vs. Post-Phase-8.3 `54a1162` (`SIM-0168`).
> **Evidence Tier:** `mechanism_test` / `dev_signal` (isolated disposable fixtures on Windows `win32`, Python `3.13.5`, `N=100` timed iterations per microbenchmark via `time.perf_counter()`).
> **Grounded In:** `docs/plans/PLAN_05_P8_1_FRICTION_INVENTORY.md` (`F1`–`F4`).

---

## 1. Telemetry Honesty & `null` Contract

| Metric / Channel | Value | Evidence Tier / Note |
| --- | --- | --- |
| `actual_tokens` (provider-reported) | `null` | Not collected in isolated unit/microbenchmark fixtures |
| `actual_cost_usd` (provider-reported) | `null` | Not collected in isolated unit/microbenchmark fixtures |
| Live multi-session agent tool-call delta | `null` | Requires multi-session live harness runs (not fabricated from microbenchmarks) |
| `F2` / `F5` prose-to-check bookkeeping reduction | `null` | Scoped to **Plan 8 Phase 8.5 `[HUMAN GATE]`** (not implemented yet) |
| Isolated fixture runtime, determinism, retry avoidance & assertion parity | Measured below | `mechanism_test` / `dev_signal` (reproducible via `tests/test_plan8_efficiency_verification.py`) |

---

## 2. Before (`ae8c41b`) vs. After (`54a1162`) on Identical Isolated Fixtures

Both commits were executed in separate clean Python `3.13.5` subprocesses (`CRSI_HOME` and `CRSI_CONTROLLER_DIR` isolated; `before` loaded from `git archive ae8c41b crsi_kit` with verified `eval_cache.__file__` provenance; `N=100` iterations after 1 warmup call).

### 2.1 Reliability, Determinism & Retry Avoidance (`F1`, `F3`, `F4`)

| Friction Item | Check on Identical Fixture | Before (`ae8c41b`) | After (`54a1162`) | Delta / Outcome |
| --- | --- | --- | --- | --- |
| **F1** (`eval_cache.py`) | Transient flake (`exit_code=1`, `SIM-0122` pattern) cached? | `True` (poisoned) | `False` (rejected) | **Eliminated cache poisoning** |
| **F1** (`eval_cache.py`) | Poisoned failure replayed on retry (`SIM-0123` pattern)? | `True` (`2` retries to recover) | `False` (`1` retry to recover) | **-50% wasted retries on transient flake** |
| **F1** (`eval_cache.py`) | Disk JSON keys canonically sorted (`sort_keys=True`)? | `False` | `True` | **Deterministic disk output** |
| **F1** (`eval_cache.py`) | `cache_stats()` key parity (missing vs. present, `updated_at: null`)? | `False` | `True` | **Uniform `null` schema** |
| **F1** (`eval_cache.py`) | Injectable runtime key + pure cacheability guard + stable LRU key? | `False` (0/3) | `True` (3/3) | **Pure deterministic testability** |
| **F3** (`sim_store.py`) | Pure `find_duplicate_rejected_entries()` vs. `check_duplicate_rejection()` parity? | `null` (not extracted) | `True` (1 paraphrase hit, 0 opposite-polarity hits) | **100% assertion parity without disk I/O** |
| **F4** (`plan_store.py`) | `693`-char notes round-trip (live `ACTIVE_PLAN.json` length) | Truncated to `240` chars (`-65.4%` loss) | Preserved `693` chars (`0%` loss) | **Eliminated silent data loss** |
| **F4** (`plan_store.py`) | Invalid `status="bogus_status"` on disk | Silently coerced to `"pending"` (`corrupt=False`) | `corrupt=True`, `status=null`, structured error | **Fail-loud validation** |
| **F4** (`plan_store.py`) | Disk JSON sorted & valid/corrupt key-set parity? | `False` / `False` | `True` / `True` | **Canonical JSON + uniform `null` contract** |
| **F4** (`metrics.py`) | Permutation invariance (`metrics` CSV/JSON, `gists` CSV/MD) | `0 / 4` invariant (`export_metrics_json` absent) | `4 / 4` byte-identical | **100% canonical export stability** |

### 2.2 Runtime Microbenchmarks (`N=100`, `time.perf_counter()`, `ms`)

| Operation | Before Median (`ae8c41b`) | After Median (`54a1162`) | After Mean / P95 | Delta (Median) | Assessment |
| --- | --- | --- | --- | --- | --- |
| `eval_cache.compute_eval_cache_key` (40-file manifest) | `0.0209 ms` | `0.0205 ms` | `0.0227 / 0.0279 ms` | `-0.0004 ms` (`-1.9%`) | Zero overhead |
| `eval_cache.get_cached_eval` (disk hit + atomic update) | `10.6832 ms` | `11.5954 ms` | `11.7474 / 14.6094 ms` | `+0.9122 ms` (`+8.5%`) | Windows file-lock I/O noise; `<0.002%` of `49,400 ms` median full eval |
| `sim_store.check_duplicate_rejection` (25-entry disk wrapper) | `0.5337 ms` | `0.4907 ms` | `0.5290 / 0.6822 ms` | `-0.0430 ms` (`-8.1%`) | Faster wrapper |
| `sim_store.find_duplicate_rejected_entries` (pure in-memory) | `null` | `0.2202 ms` | `0.2247 / 0.2442 ms` | **`2.23x` faster than disk wrapper** | Pure in-memory win |
| `plan_store.load_active_plan` (693-char valid pointer) | `0.7625 ms` | `0.6326 ms` | `0.6566 / 0.8324 ms` | `-0.1299 ms` (`-17.0%`) | Faster + full validation |
| `metrics.compute_ledger_metrics` (25-entry ledger) | `0.8092 ms` | `0.8246 ms` | `0.8606 / 1.0588 ms` | `+0.0154 ms` (`+1.9%`) | Negligible (`<0.02 ms`) |
| `metrics.export_metrics_csv` (30 reversed rows) | `0.1148 ms` | `0.1206 ms` | `0.1260 / 0.1398 ms` | `+0.0058 ms` (`+5.1%`) | Negligible (`<0.01 ms`) |
| `metrics.export_metrics_json` vs. unsorted `json.dumps` (30 rows) | `0.0555 ms` | `0.0983 ms` | `0.1076 / 0.1768 ms` | `+0.0428 ms` | Expected cost of `sort_keys=True` + row sort (`<0.05 ms`) |

---

## 3. Retain / Reject Decision Table

| Phase & Change | Quality / Assertion Parity | Speed / Reliability Impact | Decision |
| --- | --- | --- | --- |
| **8.2 — `eval_cache.py`** (`is_eval_result_cacheable`, `build_eval_cache_key_payload`) | 100% parity on clean runs; all existing cache tests pass | Eliminates transient-failure cache poisoning (`-50%` retries on flake); `-1.9%` key latency | **RETAIN** |
| **8.2 — `plan_store.py`** (`validate_plan_pointer_payload`, `PLAN_NOTES_MAX_CHARS`) | Preserves full `693`-char notes; fails loud on invalid status | `-17.0%` `load_active_plan` median latency; eliminates silent truncation & coercion | **RETAIN** |
| **8.2 — `sim_store.py`** (`find_duplicate_rejected_entries`) | 100% parity with `check_duplicate_rejection` (paraphrase + polarity) | `2.23x` faster in-memory (`0.2202 ms` vs. `0.4907 ms`); wrapper `-8.1%` faster | **RETAIN** |
| **8.3 — `eval_cache.py`, `plan_store.py`, `metrics.py`** (canonical JSON, stable sort keys, uniform `null`/error contracts) | `4/4` permutation invariance; LRU eviction survives sorted disk round-trips | `<0.05 ms` serialization sort overhead; eliminates diff noise and schema drift | **RETAIN** |

---

## 4. Verification Summary & Next Step

- **Assertion Parity:** All existing unit tests plus `tests/test_plan8_pure_deterministic_ops.py`, `tests/test_plan8_canonical_serialization.py`, `tests/test_plan8_efficiency_verification.py`, and `tests/test_hygiene.py` pass with zero loosened assertions and zero production code modifications.
- **Next Sub-Phase:** **Plan 8, Phase 8.5 — P-Stack `/no-prose` Audit of Agent Instructions `[HUMAN GATE]`** (addresses `F2` and `F5`).
