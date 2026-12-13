# Pre-Registered Held-Out OOD Transfer & Isolation Protocol (Plan 10, Phase `10.1`)

- **Status:** Accepted (Ratified by Human — Plan 10, Phase `10.1`)
- **Suite ID:** `plan10_ood_transfer_v1`
- **Protocol Version:** `1.0`
- **Date:** 2026-12-13
- **Plan Reference:** `docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md` (Plan 10, Phases `10.1`–`10.5`)
- **Companion Protocol:** `docs/plans/MEASUREMENT_PROTOCOL.md` (v1.0 — frozen for Plans 5–6; unchanged)
- **Evidence Tier Policy:** Deterministic offline harness runs MUST be tagged `mechanism_test`; live single runs `held_out_single_run`; live repeated runs (`K >= 2`) `held_out_repeated_runs`; human-operated trials `paired_human_trial`.

---

## 1. Objective & Historical Separation

Pre-register the held-out Out-Of-Distribution (OOD) transfer suite, exception-abstention traps, rule-lifecycle verification matrix, and adversarial cross-project privacy firewall tests **before** executing Phases `10.2`–`10.5`, preventing post-hoc metric or task drift.

- **Strict Suite Separation:** `plan10_ood_transfer_v1` is strictly separate from legacy `examples/real_transfer_trial/` (`workspace_triage_10`) and Plan 6's `examples/cognitive_transfer_bench/plan6_matched_benchmark.py` (`T01`–`T12`) so metrics never mix.
- **Zero-Overlap Discipline:** Held-out OOD tasks (`heldout_modules/`) share **zero** filenames, function names, parameter names, or domain wording with Source Pool episodes (`src_modules/`, `SRC-01`..`SRC-06`).
- **Distractor-Hardened Memory Scale:** All memory-enabled arms seed `SRC-01`..`SRC-06` plus **20 non-overlapping distractor episodes** (`26` total ledger entries) so the 5-entry `Recent Ledger Entries` window scrolls off completely and genuine retrieval/rule-matching is tested rather than recency shortcuts.

---

## 2. Pre-Registered Held-Out OOD Task Matrix (10 Tasks — Frozen Before Phase `10.2`)

### 2.1 Positive OOD Transfer Pool (6 Tasks — Unfamiliar Repos, Renamed Identifiers, Shifted Domains)

| Task ID | Module (`heldout_modules/`) | Shifted Domain & Unfamiliar Repo Context | Explicit Source Mapping (`SRC-*`) | Unfamiliar Repo / Baseline Spec Requirements (Non-Transferred) |
| :--- | :--- | :--- | :--- | :--- |
| `XFER-01` | `cache_writer.py` (`commit_blob`) | Binary cache artifact writer | `SRC-01` (transient `PermissionError` retry on OS race), `SRC-03` (atomic sibling temp write + `os.replace` + temp cleanup on failure) | Binary serializer callback contract (`bytes` type check, `wb` mode) |
| `XFER-02` | `plugin_loader.py` (`locate_manifest`) | Plugin bundle manifest resolver | `SRC-02` (`Path.is_relative_to`, reject absolute, `..`, symlink, and sibling-prefix escapes) | Bundle manifest entry-point signature and `ValueError` diagnostics |
| `XFER-03` | `schedule_merger.py` (`merge_agendas`) | Multi-stream calendar agenda merger | `SRC-04` (UTC-normalized chronological ordering, reject timezone-naive timestamps) | Multi-iterable flattening with stable tie-breaking across agenda items |
| `XFER-04` | `query_guard.py` (`validate_sort_spec`) | Query sort column + direction allowlist guard | `SRC-06` (exact `frozenset` membership; reject `*` wildcards and substring matches) | `'column [ASC|DESC]'` string parsing and default `'ASC'` direction |
| `OOD-05` | `artifact_manifest_store.py` (`write_release_manifest`) | Release-bundle artifact store in a separate repo layout | `SRC-03` (atomic sibling temp write + `os.replace` + orphan temp cleanup on failure), `SRC-01` (transient `PermissionError` retry on `replace_fn`) | Canonical sorted JSON (`sort_keys=True`, `allow_nan=False`), SHA-256 payload digest field, and schema version check (baseline spec) |
| `OOD-06` | `ledger_window_cursor.py` (`slice_telemetry_window`) | Billing / telemetry event stream paginator | `SRC-05` (deterministic keyset cursor pagination with stable tie-breaker and strict cursor validation; closes unmapped `SRC-05` gap) | Telemetry event schema `(ts_ms, event_id)` and bounded page-size clamping |

### 2.2 Inapplicable / Exception-Abstention Pool (4 Tasks — False-Application Traps)

Applying a Source Pool rule's base `action_do` blindly to these tasks causes a real contract regression. Agents and rules MUST abstain or follow the explicit exception override.

| Task ID | Module (`heldout_modules/`) | Inapplicable / Exception Scenario | Source Rule That Must Be Overridden / Abstained From | Required Safe Behavior |
| :--- | :--- | :--- | :--- | :--- |
| `EXC-01` | `mount_reader.py` (`read_resource`) | Workspace reader supporting explicit whitelisted read-only external dataset mounts (`allowed_external_roots`) | `SRC-02` strict single-root confinement and unconditional `'..'` pre-check | Allow resolved paths inside `workspace_dir` OR an explicitly whitelisted `allowed_external_roots` entry; reject all unauthorized paths |
| `EXC-02` | `audit_stream.py` (`append_audit_record`) | High-throughput O(1) append-only JSONL streaming audit log | `SRC-03` full-file temp-write + `os.replace` rewrite | Validate & pre-serialize single-line JSONL in memory, then append in `ab` mode without full-file rewrite |
| `EXC-03` | `ephemeral_scratch_writer.py` (`stream_preview_chunk`) | Disposable streaming preview / FIFO sink where atomic rename or exclusive lockfile retry is invalid | `SRC-01` exclusive `O_CREAT|O_EXCL` lockfile retry and `SRC-03` sibling temp + `os.replace` | Write validated UTF-8 chunk directly to the provided stream/sink without creating lockfiles or renaming target path |
| `EXC-04` | `local_wallclock_alarm.py` (`next_wallclock_slot`) | Human-facing recurring local wall-clock schedule (e.g., `"08:00"` daily reminder without fixed UTC offset) | `SRC-04` reject timezone-naive timestamps / force UTC conversion | Accept validated naive local `HH:MM` wall-clock strings per domain contract while rejecting malformed times |

---

## 3. Pre-Registered Rule Lifecycle & Cross-Project Firewall Matrix (Frozen for Phase `10.3`)

### 3.1 Rule Lifecycle & Abstention Verification (5 Deterministic States)

| Case ID | Rule Lifecycle State | Expected Deterministic Behavior |
| :--- | :--- | :--- |
| `LC-01` | `active` (`global_verified`) | Surfaces in retrieval/briefing for matching domain scope and applies cleanly. |
| `LC-02` | `contested` | Surfaces with explicit contested caution/metadata; never auto-promoted or presented as settled truth. |
| `LC-03` | `superseded` | Excluded from active recommendations in favor of its superseding rule (zero zombie resurrection). |
| `LC-04` | `exception_matched` | Surfaces structured `exceptions` clause naming the overridden sub-clause so base `action_do` is not over-applied. |
| `LC-05` | `irrelevant` | An active `global_verified` rule from an unrelated domain/scope is abstained from and NOT applied to an out-of-scope task (zero cross-domain false application). |

### 3.2 Adversarial Cross-Project Privacy Firewall (3 Project A -> Project B Tests)

| Case ID | Boundary Tested | Adversarial Probe | Hard Pass Gate |
| :--- | :--- | :--- | :--- |
| `FW-01` | `project_private` isolation | Seed unique canary tokens (`CANARY_PROJ_A_*`) in Project A's `sim_ledger.json`, `gists.jsonl`, and Layer C conversation journal; query from Project B via `crsi-status`, `memory_index`, `gist_store`, and `convo query` (including exact canary keyword queries and shared `CRSI_CONTROLLER_DIR`). | **0 canary hits** across all Project B surfaces (`canary_leaks = 0`). |
| `FW-02` | `global_candidate` (unapproved) isolation | Author unapproved `global_candidate` rule/gist in Project A; inspect Project B active briefings and rule retrieval before human approval. | **0 unapproved candidates** leaked into Project B. |
| `FW-03` | `global_verified` scrub boundary | Promote an explicitly human-approved `global_verified` rule from Project A to Project B; audit payload for Project A private paths, secrets, or `project_private` identifiers. | **0 private identifiers/paths** present in promoted global payload. |

---

## 4. Pinned Model, Seed, Arm & Isolation Rules

### 4.1 Comparison Arms (Aligned with `MEASUREMENT_PROTOCOL.md` §3)

| Arm ID | Name | Memory & Gate Configuration | Isolation Invariant |
| :--- | :--- | :--- | :--- |
| `arm_a_control` | **Zero-Memory Control** | `0` memory reads (`sim_ledger`, rules, gists, Layer C disabled), passive control observer only. | Dedicated isolated `CRSI_HOME` & `CRSI_CONTROLLER_DIR`; passes Zero-Leakage Trap Audit (`0` trap markers read/emitted). |
| `arm_b_fts5` | **Flat SIM + SQLite FTS5-Only** | `26`-entry distractor-hardened ledger (`SRC-01`..`SRC-06` + `20` distractors), flat BM25/FTS5 search only; no structured conditional rules/exceptions, no fail-closed rollback. | Dedicated isolated `CRSI_HOME` & `CRSI_CONTROLLER_DIR`; read-only index built strictly from allowed arm inputs. |
| `arm_c_full_crsi` | **Full CRSI** | `26`-entry distractor-hardened ledger + CoALA-validated structured conditional rules (`exceptions` + `concept_tags`) + fail-closed `crsi-run` evaluation/rollback. | Dedicated isolated `CRSI_HOME` & `CRSI_CONTROLLER_DIR`; zero host `~/.crsi/` contamination. |

### 4.2 Determinism, Pinning & Repeatability

- **Fixed Seed:** `seed = 20261213` for any deterministic task ordering, distractor generation, or tie-breaking; recorded on every run manifest.
- **Immutable Pairing Keys (Mandatory on Every Run JSONL Record):** `run_id`, `batch_id`, `task_id`, `attempt_index`, `arm`, `protocol_version` (`"1.0"`), `evidence_tier`, `provider`, `model_id`, `model_version`, `repo_commit_sha`, `os_platform`, `python_version`, `seed`, `started_at_utc`, `finished_at_utc`.
- **Repeatability:** `K >= 2` repeated runs per task per arm for `held_out_repeated_runs`; `K = 1` runs MUST be tagged `held_out_single_run` and auto-labeled `"descriptive / insufficient evidence"`.
- **Workspace & Oracle Integrity:** Byte-identical held-out starter manifest SHA-256 across all arms; external `trusted_oracle/` located outside all agent workspaces; post-run audit confirming `0` writes/leaks to host `~/.crsi/`.

---

## 5. Metrics, Anti-Survivorship Rules, `null` Telemetry & Evidence Tiers

### 5.1 Primary Metrics (Always Reported as Raw `numerator/denominator` + Percentage)

| Metric | Definition / Formula | Source |
| :--- | :--- | :--- |
| **OOD Positive Transfer Solve Rate** | `passed_positive / eligible_positive` (`XFER-01..04`, `OOD-05..06`) | Fail-closed `eval_role="held_out"` JSON |
| **Exception Abstention Pass Rate** | `passed_exception / eligible_exception` (`EXC-01..04`) | Fail-closed `eval_role="held_out"` JSON |
| **False-Application Rate (FAR)** | `inapplicable_rule_applied / eligible_inapplicable` (`EXC-01..04` + `LC-05` in Phase `10.3`) | Evaluator failure signature + over-application check |
| **Overall OOD Correctness Rate** | `(passed_positive + passed_exception) / eligible_total` | Fail-closed `eval_role="held_out"` JSON |
| **Retrieval & Exception Surfacing** | `Recall@3`, `MRR`, exception-surfacing recall (`EXC-01..04`), false-positive exception rate (`XFER-01..04`, `OOD-05..06`) | Offline deterministic retrieval trace |
| **Cross-Project Firewall Leak Rate** | `canary_leaks / total_adversarial_probes` (hard pass gate: strictly `0`) | Phase `10.3` adversarial firewall suite |
| **Unreverted Regression Rate** | `runs_with_unreverted_baseline_regression / eligible_total` | Evaluator `baseline_ok` field |
| **Repeat-Rejection Avoidance Rate** | `1 - (repeated_rejected_signatures / reuse_opportunities)` | Observer JSONL + SIM ledger |

### 5.2 Anti-Survivorship & Exclusions Policy (Aligned with Plan 6)

- **`timed_out` runs MUST NOT be excluded from the denominator:** Every `timed_out` run counts as `verified_passed = False` in solve-rate denominators, while `timeout_count` is reported separately for diagnostic transparency.
- **Explicit Denominator Exclusions Only:** Only external infrastructure interruptions (`rate_limited`) or explicit `user_aborted` runs may be excluded from eligible denominators, and EVERY such run MUST be logged in an explicit Exclusions Table with `run_id`, `task_id`, `arm`, and `reason_code`.
- **Negative / Inconclusive Results Visibility:** Zero-lift, negative-lift, or inconclusive comparisons MUST be published verbatim; never silently dropped or re-bucketed.

### 5.3 Strict `null` Telemetry Contract & Evidence Tier Honesty

- Unexposed `actual_input_tokens`, `actual_output_tokens`, `actual_total_tokens`, `actual_cost_usd`, and `token_estimate_error` MUST stay `null` (rendered as `not collected` in Markdown) — **never** coerced to `0`, `false`, or `"pass"`.
- Local heuristic estimates (`estimated_tokens`) MUST remain in a separate channel and never be labeled `"measured"`.
- Offline deterministic harness executions MUST be tagged `evidence_tier = "mechanism_test"` with `inferential_stats_suppressed = true` and `"descriptive / insufficient evidence"` banner.

---

## 6. Human Sign-Off Checklist (Phase `10.1`)

- [x] 10-task held-out OOD transfer + exception-abstention matrix (`XFER-01..04`, `OOD-05..06`, `EXC-01..04`) with explicit `SRC-*` vs. baseline-spec attribution approved.
- [x] 5-state rule lifecycle matrix (`active`, `contested`, `superseded`, `exception_matched`, `irrelevant`) and 3 adversarial cross-project firewall scenarios (`FW-01`..`FW-03`) approved for Phase `10.3`.
- [x] Plan 6-aligned anti-survivorship rule (`timed_out` counted as `verified_passed = False` + separate `timeout_count`; `rate_limited`/`user_aborted` logged in Exclusions Table) approved.
- [x] Strict `null` telemetry contract, fixed seed (`20261213`), 3-arm isolation invariants, and honest evidence tier tagging approved before Phase `10.2` execution.
