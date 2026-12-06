# Cognitive Transfer Benchmark (`transfer_engineering_12` + `gist_recall_6`)

An offline, zero-dependency Python 3.11+ benchmark suite designed to evaluate whether structured cognitive memory (`Plan 03–05`) measurably outperforms flat SIM + BM25 (`Condition B`) and stateless agents (`Condition A`) on **solvable, unfamiliar, held-out engineering tasks** — without hidden magic taxonomy strings.

> **Historical Separation:** This suite (`transfer_engineering_12`) is strictly separate from the legacy `examples/real_transfer_trial/` (`workspace_triage_10`) harness so metrics never mix.

## Suite Layout

1. **Source Pool (`SRC-01`..`SRC-06`, `src_modules/`):** 6 engineering tasks generating authentic `Accepted` and `Rejected` SIM episodes (`mutex_file.py`, `sandbox_paths.py`, `safe_config.py`, `event_clock.py`, `ledger_pager.py`, `field_filter.py`).
2. **Held-Out Positive Transfer (`XFER-01`..`XFER-04`, `heldout_modules/`):** 4 differently named, differently domain-worded tasks requiring principle transfer (`cache_writer.py`, `plugin_loader.py`, `schedule_merger.py`, `query_guard.py`). Zero overlapping filenames or function identifiers with `src_modules/`.
3. **Held-Out Exceptions / Counterconditions (`EXC-01`..`EXC-02`, `heldout_modules/`):** 2 counterexamples where blindly over-applying a Source rule causes a real regression (`mount_reader.py` external read-only mount exception; `audit_stream.py` O(1) append-only JSONL exception to full-file `os.replace`).
4. **Offline Generalized Gist Fixture (`gist_recall_6.json`):** 6 cross-domain research/curiosity/mental-model cases contrasting compressed generalized gists (`<= 400` chars + abstract `concept_tags`) against verbose raw chat transcripts for Plan 03–04 evaluation.

## Quick Workflow

```bash
# 1. Initialize external oracle, per-arm CRSI_HOME/CRSI_CONTROLLER_DIR, and Source workspace
python examples/cognitive_transfer_bench/prepare_bench.py init-source --root ../crsi_transfer_run

# 2. Populate Source Pool episodes inside source_ws via genuine crsi-run cycles, then fork Held-Out conditions
python examples/cognitive_transfer_bench/prepare_bench.py fork-conditions --root ../crsi_transfer_run --conditions A B

# 3. Verify 100% isolation before and after running conditions
python examples/cognitive_transfer_bench/prepare_bench.py verify-isolation --root ../crsi_transfer_run

# 4. Record honest runs (omit --total-tokens / --cost-usd if unexposed -> stored as null / "not collected")
python examples/cognitive_transfer_bench/record_bench.py render-results
```
