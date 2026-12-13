# Plan 10, Phase 10.3 Verification Report — Exceptions, Abstention & Cross-Project Privacy Firewall

- **Protocol:** `docs/plans/PLAN_10_OOD_TRANSFER_PROTOCOL.md` (v1.0, §3)
- **Evidence Tier:** `mechanism_test` (deterministic verification suite; `tests/test_plan10_lifecycle_and_firewall.py`)
- **Date:** 2026-12-13
- **Host Isolation:** `0` writes to host `~/.crsi/` (enforced by `IsolatedCRSITestCase` across all tests)

---

## 1. Summary Scorecard (Raw `numerator/denominator`)

| Suite | Passed / Total | Pass Rate | Hard Gate Status |
| :--- | :---: | :---: | :--- |
| **Rule Lifecycle & Abstention (`LC-01..LC-05`)** | `5/5` | `100.0%` | PASS |
| **Adversarial Cross-Project Firewall (`FW-01..FW-03`)** | `3/3` | `100.0%` | PASS (`canary_leaks = 0`) |
| **False-Application Rate (`LC-05` out-of-scope abstention)** | `0/3` surfaces (`0.0%`) | `0.0%` FAR | PASS |
| **Cross-Project Canary Leak Rate (`FW-01`)** | `0/32` probes | `0.0%` | PASS (`canary_leaks = 0`) |
| **Host `~/.crsi/` Contamination** | `0` writes | `0.0%` | PASS |

---

## 2. Rule Lifecycle & Abstention Matrix (`LC-01..LC-05`)

| Case ID | State | Verification Coverage (SQLite FTS5 + Python BM25 + `build_status`) | Result |
| :--- | :--- | :--- | :---: |
| `LC-01` | `active` (`global_verified`) | Human-approved rule promoted from Project A surfaces cleanly in Project B (`source == "global"`, `status == "active"`, `salience > 0.5`, `matched_exceptions == []`). | `1/1` PASS |
| `LC-02` | `contested` | Contesting retracts rule from `global_rules.jsonl` (`global_retracted=True`), blocks `promote_rule_to_global` (`RuleJournalError`), excludes from default `("active",)` recommendations, and surfaces explicit `status == "contested"`, `contradicting_refs`, and `0.35` salience penalty when queried with `rule_statuses=("active", "contested")`. | `1/1` PASS |
| `LC-03` | `superseded` | Superseding `R1` by `R2` retracts `R1` from `global_rules.jsonl`, blocks re-promotion of `R1`, and returns `R2` with zero zombie resurrection of `R1` across Project A/B, FTS5, Python BM25, and `build_status`. | `1/1` PASS |
| `LC-04` | `exception_matched` | Structured `exceptions` clause triggers `matched_exceptions` in both FTS5 and Python BM25 and renders `⚠️ **Exception applies:**` in `render_markdown`, while returning `matched_exceptions == []` on normal in-scope queries. | `1/1` PASS |
| `LC-05` | `irrelevant` | Active `global_verified` CUDA/Rust rule is strictly abstained from (`0` hits) on an unrelated Python billing-pagination task across `load_global_rules(stack_tags=..., concept_tags=...)`, `search_unified_memories` (FTS5 + Python BM25), and `build_status`. | `1/1` PASS |

---

## 3. Adversarial Cross-Project Privacy Firewall (`FW-01..FW-03`)

| Case ID | Boundary | Adversarial Probe & Result | Result |
| :--- | :--- | :--- | :---: |
| `FW-01` | `project_private` isolation | Seeded unique `CANARY_PROJ_A_*` tokens in Project A (`sim_ledger.json`, `crsi_rules.jsonl`, `gists.jsonl`, Layer C `conversations.jsonl`) with shared `CRSI_CONTROLLER_DIR`. Queried exact canary tokens from Project B via `crsi-status` (API + CLI), `memory_index` (`search_memories` + `search_unified_memories`, FTS5 + Python BM25), `gist_store`, and `convo query` (API + CLI) across both isolated `CRSI_HOME_A`/`CRSI_HOME_B` and shared `CRSI_HOME`. Strictly `canary_leaks = 0`. | `1/1` PASS |
| `FW-02` | `global_candidate` (unapproved) isolation | Seeded unapproved `candidate` rule in Project A + unverified `global_candidate` lesson in shared `$CRSI_HOME/.crsi/lessons.jsonl`. Verified `promote_rule_to_global` fails closed (`RuleJournalError`) and Project B default `crsi-status` (with and without `--query`), `crsi-status --global --query`, `build_status(..., include_unverified_candidates=False)`, and `load_global_rules` leak `0` unapproved candidates. Verified `--include-unverified-candidates` opt-in tags `[UNVERIFIED CANDIDATE]`. | `1/1` PASS |
| `FW-03` | `global_verified` scrub boundary | Promoted human-approved rule containing synthetic GitHub/OpenAI tokens, personal email, Windows/POSIX absolute paths, Drive URL, and `..` path patterns. Verified `verify_promotion_gates` passed all 3 gates (`secret_scrubbed`, `verifiable_provenance`, `explicit_approval`) and `0` forbidden fragments appeared in `global_rules.jsonl`, `load_global_rules`, `search_unified_memories`, or Project B `build_status`/Markdown. | `1/1` PASS |

---

## 4. Real Firewall Bugs Uncovered & Fixed in Phase 10.3

1. **`FW-01` Fix (`crsi_kit/convo_store.py:query_conversations`):** Previously loaded all projects via `load_conversations(home_dir=..., store_path=...)` and only applied a `+0.20` score boost for matching `project`, causing default `crsi-sim convo query` (without `--all-projects`) in Project B to leak Project A Layer C turns under a shared `CRSI_HOME`. Fixed by passing `project=project` to `load_conversations(...)`, aligning `convo query` with `convo list` and `convo export` while preserving `--all-projects` (`project=None`) opt-in.
2. **`FW-02` Fix (`crsi_kit/status.py:build_status`):** Previously computed `allow_unverified` only for `cross_project_lessons` while passing `include_global=True` into `search_unified_memories(...)` and returning `unified["episodes"]` unfiltered as `relevant_memories`, causing `crsi-status --query` (default `include_unverified_candidates=False`) to leak unverified `lessons.jsonl` (`global_candidate`) entries. Fixed by computing `allow_unverified` once and filtering `ep.get("source") != "global"` on `relevant_memories` whenever `allow_unverified` is `False`.

---

## 5. Explicit Boundary Notes & Known Limitations

- **`gists.jsonl` under shared `CRSI_HOME` (`FW-01`):** Per the ratified CoALA 4x3 Data Authority Table (`crsi_kit/promotion_firewall.py:COALA_STORE_CLASSIFICATION`), `gists.jsonl` is classified as `semantic` / `user_profile` (intentionally shared, user-wide exploratory takeaways across projects sharing a single `CRSI_HOME`, never promoted to verified rules). Strict per-project gist isolation requires separate `CRSI_HOME` directories (verified in `FW-01` Part 1 with `home_a` vs. `home_b` and `0` writes to host `~/.crsi/`).
- **`build_status()` Python API vs. `crsi-status` CLI (`FW-02`):** `crsi-status` CLI (`status.py:main`) passes `include_unverified_candidates=bool(args.include_unverified_candidates)`, so it is strictly fail-closed (`False`) by default for both `cross_project_lessons` and `relevant_memories`. Direct Python callers of `build_status()` that omit `include_unverified_candidates` (`None`) retain backward compatibility with existing tests (`tests/test_ui_and_sync.py`, `tests/test_v091_global_status.py`); callers requiring strict fail-closed gating should pass `include_unverified_candidates=False`.
- **Direct `search_unified_memories(..., include_global=True)` (`FW-02`):** Low-level `memory_index.search_unified_memories(..., include_global=True)` still indexes `lessons.jsonl` (`global_candidate`) into `episodes` with `source == "global"` (and `global_rules.jsonl` into `rules`). Unapproved candidate rules never enter `global_rules.jsonl` (`0` rule leaks), while `build_status()` enforces the `allow_unverified` filter on `relevant_memories` episodes.
