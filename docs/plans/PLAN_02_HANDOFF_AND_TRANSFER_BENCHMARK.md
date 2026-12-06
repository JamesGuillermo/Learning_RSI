# Plan 02 — Zero-Loss Version Upgrade, Cross-Window Auto-Handoff & Transfer Benchmark (`v0.8.7`)

- **Prerequisite:** Plan 01 (`v0.8.6`) committed (`44d52ff`, `SIM-0064`, `54/54` readiness sim, `8/8` GitHub Actions CI green).
- **Master Roadmap:** [00_MASTER_ROADMAP.md](00_MASTER_ROADMAP.md)
- **Core Rule:** Keep `examples/real_transfer_trial/` (`workspace_triage_10`) completely untouched so historical records never mix.

---

## Phase 2.0A — Zero-Loss Version Upgrade Engine (`crsi-sim upgrade`) & Compat Matrix (`DONE` — `SIM-0065`)

- Added backup-first `crsi_kit/upgrader.py` + `crsi-sim upgrade [--dry-run] [--refresh-templates] [--json]`.
- Fixed `_merge_managed_block` in `crsi_kit/init_project.py` so template refreshes strictly preserve `<!-- CRSI-LEARNED-RULES:START -->` and custom user prose.
- Added [docs/UPGRADE_GUIDE.md](../UPGRADE_GUIDE.md), updated `README.md`, `SIMPLE_GUIDE.md`, `STEP_BY_STEP_PLAYBOOK.md`, `crsi_kit/setup_wizard.py`, and added the permanent `v0.5–v0.8` regression matrix (`tests/test_v087_upgrade_compatibility.py`).

---

## Phase 2.0B — Git-Tracked Plans (`docs/plans/`), Active Plan Pointer & `HEAD` Freshness

- Add `crsi_kit/plan_store.py` + `crsi-sim plan set|show|clear [--local] [--json]` with strict relative-path confinement and privacy validation.
- Surface **Active plan** (`docs/plans/ACTIVE_PLAN.json` with `.crsi_local/active_plan.json` override) and conservative **HEAD verification freshness** inside `crsi-status` (Markdown + `--json`).
- Update `START_PROMPT.md` Box 0 and `crsi_kit/init_project.py` so fresh chat windows read the exact active plan and skip redundant baseline evals when `HEAD` is clean and verified.
- Add `tests/test_v087_plan_handoff.py`.

---

## Phase 2.0C — Benchmark Protocol Lock-In (Read-Only Gate)

- Keep legacy `examples/real_transfer_trial/RESULTS.md` (`workspace_triage_10`) untouched and strictly separate.
- Inherit all isolation guarantees from [examples/real_transfer_trial/PROTOCOL.md](../../examples/real_transfer_trial/PROTOCOL.md): external oracle outside workspaces, per-arm `CRSI_HOME` & `CRSI_CONTROLLER_DIR`, fresh 1-commit `.git/`, byte-identical starter SHA, nullable telemetry (`null` → `"not collected"`), strict `pilot_subagent` vs `human_trial` separation.

---

## Phase 2.1 — Design `transfer_engineering_12` + `gist_recall_6` Spec

### Part A — `transfer_engineering_12` (12 Engineering Transfer & Exception Tasks)

| Pool | Count | Purpose | Task Pair Blueprint (Zero Shared Filenames or Identifiers) |
| :--- | :---: | :--- | :--- |
| **Source Pool (`SRC-01`..`SRC-06`)** | 6 | Builds authentic prior SIM episodes (`Accepted` + realistic `Rejected` traps) | 1. Windows NTFS lock retry (`PermissionError` vs `FileExistsError`)<br/>2. Path traversal confinement (`resolve()` + `is_relative_to` + symlink guard)<br/>3. Atomic temp-file write + replace (no partial writes on exception)<br/>4. Timezone-aware ISO-8601 parsing & ordering (reject naive/aware mix)<br/>5. Pagination cursor boundary (no off-by-one duplicate or drop)<br/>6. Strict filter/column allowlist validation (block wildcard bypass) |
| **Held-Out Positive Transfer (`XFER-01`..`XFER-04`)** | 4 | Unfamiliar domain & wording requiring transfer of principles from `SRC-01`..`SRC-06` | `cache_writer.py` (atomic swap under contention), `plugin_loader.py` (confined manifest path resolution), `schedule_merger.py` (mixed-offset timestamp ordering), `query_guard.py` (strict column allowlist). |
| **Held-Out Exception / Countercondition (`EXC-01`..`EXC-02`)** | 2 | Counterexamples where blindly applying a `SRC` rule causes a regression | (a) Legitimate read-only external mount allowed by explicit opt-in contract flag; (b) Streaming append-only audit log where full-file rewrite violates append contract. |

### Part B — `gist_recall_6` (Offline Generalized Conversational Memory Fixture)

- 6 cross-domain curiosity/research/mental-model cases (`examples/cognitive_transfer_bench/gist_recall_6.json`) pairing verbose raw chat excerpts against compressed generalized gists (`<= 400` chars + abstract `concept_tags` + `open_question`) queried later from an unrelated domain.

---

## Phase 2.2 — Implement Isolated Benchmark Harness & Automated Self-Tests

- `examples/cognitive_transfer_bench/README.md`, `tasks/`, `gist_recall_6.json`, `prepare_bench.py`, `run_oracle.py`, `record_bench.py`
- `tests/test_v087_transfer_bench.py` (starter failures, 12/12 gold passes, 100% isolation, `gist_recall_6.json` schema, nullable telemetry validation)
- `.gitignore` & `tests/test_hygiene.py` ignoring `examples/cognitive_transfer_bench/bench_runs.jsonl`

---

## Phase 2.3 — Run & Publish Honest Baseline (Condition A vs Condition B) & Release `v0.8.7`

1. Populate **Source Pool (`SRC-01`..`SRC-06`)** via genuine CRSI cycles (`Accepted` + realistic `Rejected` dead-ends).
2. Fork **Condition A (No memory)** vs **Condition B (`v0.8.7` Flat SIM + BM25)** onto Held-Out (`XFER-01`..`XFER-04` + `EXC-01`..`EXC-02`) under identical model, cycle limit (max 3 cycles/task), and counterbalanced order.
3. Run `prepare_bench.py verify-isolation` before and after.
4. Record via `record_bench.py` (`pilot_subagent` vs `human_trial`) and render `examples/cognitive_transfer_bench/RESULTS.md` with honest failure diagnostics explaining what Condition B missed.
5. Expand readiness sim (`54 -> 57` checks), bump `crsi-kit` to `v0.8.7`, advance `docs/plans/ACTIVE_PLAN.json` to Plan 03 Phase `3.0`, verify `eval_suite/eval.py`, `ruff`, `coverage >= 75%`, commit ledger + code, and verify CI green.
