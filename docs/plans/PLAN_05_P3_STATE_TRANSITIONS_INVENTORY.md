# Plan 3, Phase 3.1 — Durable State Transitions & Critical-Path Integrity Inventory

> **Status:** Complete (`[READ-ONLY]` analysis — zero runtime code modified).
> **Parent Plan:** `docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md` (Plan 3: Recovery, Manifest Integrity, and Multi-Project Locking).
> **Baseline Commit:** `717af16` (`SIM-0134`, `2026-12-13`).
> **Scope Traced:**
> - `crsi_kit/loop_runner.py`
> - `crsi_kit/controller_store.py`
> - `crsi_kit/git_isolation.py`
> - `crsi_kit/eval_cache.py`
> - `crsi_kit/sim_store.py` (atomic write, file locking, and ledger persistence primitives)

---

## 1. Executive Summary

This inventory traces every durable state transition, cryptographic vs. non-cryptographic fingerprint path, crash-recovery staging boundary, and cross-process lock across the CRSI execution core.

Key findings feeding Phases `3.2`–`3.4`:
1. **Large-File Integrity Gap (Phase `3.2` target):** `_capture_manifest()` in `crsi_kit/loop_runner.py` (lines 1264–1291) hashes files with SHA-256 only up to `MANIFEST_HASH_MAX_BYTES` (`20 * 1024 * 1024` = 20 MiB) and silently degrades to `[size, mtime_ns]` above 20 MiB. That manifest feeds `compute_eval_cache_key()` (`crsi_kit/eval_cache.py`), unexpected-change detection (`_diff_manifest()`), and worktree promotion conflict checks (`_promote_worktree_changes()`). Safety-critical files above 20 MiB (evaluators, tests, configs, fixtures/goldens, caches, controller state, declared targets) MUST be hashed with unconditional streaming SHA-256, and any non-critical fast fingerprint MUST be explicitly tagged so it is never treated as cryptographic integrity proof.
2. **Crash-Point Exposure (Phase `3.3` target):** Snapshot baseline initialization already uses a two-phase controller commit (`snapshot_initializing.json` -> `snapshot.json`), and worktree promotion uses transactional staging (`.crsi_backups/_promote_rollback_<hex>/` + `os.replace`). However, `_restore_targets()` (`loop_runner.py`) and `_restore_targets_from_controller_body()` (`controller_store.py`) copy directly over destinations with `shutil.copy2` (non-atomic overwrite on mid-copy kill), and `_cleanup_snapshot()` / `_cleanup_worktree_state()` run *before* `append_entry()` persists the SIM verdict.
3. **Cross-Process Locking Gap (Phase `3.4` target):** Only `sim_ledger.json` (`.crsi_ledger.lock`) and `.crsi_eval_cache.json` (`.crsi_eval_cache.lock`) hold `file_lock()` guards. There is currently **no per-project session lock** serializing concurrent `snapshot`, `evaluate`, `abort`, or `worktree` processes operating on the same project root.

---

## 2. Durable State Inventory (Files & Ownership)

| Store / Artifact | Location | Owner Module | Write Mechanism | Integrity Mechanism | Lock Guard |
| --- | --- | --- | --- | --- | --- |
| Controller HMAC key | `$CRSI_CONTROLLER_DIR/controller.key` (default `~/.crsi/controller.key`) | `controller_store.py` | `atomic_write_text` (`0o600` on POSIX) | 32-byte random hex secret; symlink/reparse check | None |
| Pre-eval init record | `$CRSI_CONTROLLER_DIR/sessions/<repo_hash>/snapshot_initializing.json` | `controller_store.py` | `atomic_write_text` | HMAC-SHA256 envelope + per-target `backup_hashes` (SHA-256) | None |
| Pre-eval / live controller backups | `$CRSI_CONTROLLER_DIR/sessions/<repo_hash>/backups_init_<hex>/` or `backups_<hex>/` | `controller_store.py` | `shutil.copy2` into unique dir | Streaming SHA-256 (`_sha256_file`) verified at commit & restore | None |
| Authoritative snapshot record | `$CRSI_CONTROLLER_DIR/sessions/<repo_hash>/snapshot.json` | `controller_store.py` | `atomic_write_text` | HMAC-SHA256 envelope + `workspace_state_sha256` + `backup_hashes` | None |
| Authoritative worktree record | `$CRSI_CONTROLLER_DIR/sessions/<repo_hash>/worktree.json` | `controller_store.py` | `atomic_write_text` | HMAC-SHA256 envelope + `workspace_state_sha256` | None |
| Workspace snapshot state | `<repo>/.crsi_state.json` | `loop_runner.py` | `atomic_write_text` | Verified via `canonical_state_sha256` vs controller `snapshot.json` | None |
| Workspace snapshot backups | `<repo>/.crsi_backups/<idx>_<name>` | `loop_runner.py` | `shutil.copy2` | Verified via `_sha256_file` vs controller `backup_hashes` | None |
| Workspace worktree state | `<repo>/.crsi_worktree_state.json` | `git_isolation.py` | `atomic_write_text` | Verified via `canonical_state_sha256` vs controller `worktree.json` | None |
| Worktree ownership marker | `<repo>/.crsi_worktrees/<session_id>/.crsi_worktree_owner.json` | `git_isolation.py` | `atomic_write_text` | Checked for `owner == "crsi-kit"`, `repo_root`, `session_id` | None |
| Worktree promote rollback stage | `<repo>/.crsi_backups/_promote_rollback_<hex>/` | `git_isolation.py` | `shutil.copy2` (originals) + temp file + `os.replace` (targets) | Pre-validated against `main_manifest` for conflicts | None |
| Eval result cache | `<repo>/.crsi_eval_cache.json` | `eval_cache.py` | `atomic_write_text` | Keyed by SHA-256 of `(eval_cmd, runtime, manifest, evaluator_hashes, extra_inputs)` | `.crsi_eval_cache.lock` (`file_lock`, 3s timeout) |
| Project SIM ledger + Markdown | `<repo>/sim_ledger.json`, `<repo>/SIM_LEDGER.md` | `sim_store.py` | `atomic_write_text` (`fsync` + `os.replace` retry) | Schema validation on load | `.crsi_ledger.lock` (`file_lock`, 5s timeout) |
| Global lessons log | `$CRSI_HOME/.crsi/lessons.jsonl` | `sim_store.py` | Append / atomic rewrite | Sanitized text | Internal store lock / atomic ops |
| Event log | `<repo>/.crsi_events.jsonl` | `events.py` | Append JSONL | Diagnostic / audit stream | Best-effort |

---

## 3. Durable State Transition Diagrams & Crash Points

### 3.1 Snapshot Lifecycle (`loop_runner.py` + `controller_store.py`)

1. **`snapshot_baseline()` — Init & Pre-Eval Staging:**
   - Guard: rejects if `snapshot_initializing.json`, `.crsi_state.json`, or `snapshot.json` exists unless `replace=True`.
   - `init_ledger(root)` -> ensures `sim_ledger.json` + `SIM_LEDGER.md` under `.crsi_ledger.lock`.
   - `begin_snapshot_controller_init()` -> copies targets into `backups_init_<hex>/`, computes unconditional `_sha256_file()`, writes HMAC-signed `snapshot_initializing.json` via `atomic_write_text`.
   - Captures `evaluator_hashes` (unconditional SHA-256), `protected_test_hashes` (unconditional SHA-256), and `manifest` (**20 MiB cap** in `_capture_manifest()`).
   - Runs optional fast baseline + full baseline (via `_run_evaluator_with_cache()`). After each eval, `_find_mutated_targets()` checks targets via unconditional SHA-256 and restores from `staged_sources` if mutated.
2. **`snapshot_baseline()` — Durable Commit:**
   - `commit_snapshot_controller_init()` -> verifies `init_id` and re-hashes every staged backup file with `_sha256_file()`, atomically writes HMAC-signed `snapshot.json`, *then* unlinks `snapshot_initializing.json` and prunes old backup dirs.
   - Materializes workspace `.crsi_backups/` (`_backup_targets`) and writes `.crsi_state.json` (`atomic_write_text`).
   - **Crash Window A (between `commit_snapshot_controller_init` and `.crsi_state.json`):** Controller has valid `snapshot.json`, workspace state missing/incomplete -> `get_snapshot_status()` flags `tampered/incomplete`, recoverable via `crsi-run abort --from-controller`.
3. **`evaluate_and_select()` — Verification, Restore, Cleanup, Ledger:**
   - `_load_snapshot_state()` -> blocks if `snapshot_initializing.json` exists; verifies `.crsi_state.json` canonical SHA-256 and every `.crsi_backups/*` file SHA-256 against controller `snapshot.json`.
   - Captures `after_manifest = _capture_manifest(root)` (**20 MiB cap**) and computes `unexpected_changes = _diff_manifest(...)`.
   - Checks `evaluator_hashes` and `protected_test_hashes` via `_check_evaluator_integrity()` (unconditional SHA-256).
   - Runs Tier 1 fast eval and Tier 2 full eval (with optional `.crsi_eval_cache.json` lookup/write).
   - On `Rejected` (or tamper/short-circuit/duplicate block):
     - `_restore_targets(root, backup_map)` -> copies `.crsi_backups/*` over targets via `shutil.copy2`.
     - **Crash Window B (mid-restore):** Non-atomic `shutil.copy2` can leave a partially written target if killed mid-write; controller `snapshot.json` still exists until `_cleanup_snapshot()`, so `--from-controller` can re-restore *if* killed before cleanup.
   - `_cleanup_snapshot(root)` -> deletes `.crsi_state.json`, `.crsi_backups/`, and controller `snapshot.json`.
   - `append_entry(ledger_path, ...)` -> acquires `.crsi_ledger.lock`, writes `sim_ledger.json` + `SIM_LEDGER.md`.
   - **Crash Window C (between `_cleanup_snapshot()` and `append_entry()`):** Target files are restored (or kept on Accept) and snapshot state is gone, but the SIM ledger entry is not yet persisted.
4. **`abort_snapshot()`:**
   - Normal mode: verifies controller session -> `_restore_targets()` -> `_cleanup_snapshot()`.
   - `--from-controller` mode: layered recovery — if `snapshot_initializing.json` exists, restores interrupted init targets (`require_hashes=True`) and clears *only* init record while preserving any prior `snapshot.json`; otherwise restores from `snapshot.json` (`require_hashes=False` currently — note: `backup_hashes` check is skipped if `expected_h` is missing) and cleans up.

### 3.2 Worktree Lifecycle (`git_isolation.py` + `controller_store.py`)

1. **`create_worktree_session()`:**
   - `git worktree add --detach .crsi_worktrees/<session_id> HEAD` + `_write_worktree_owner_marker()` (`.crsi_worktree_owner.json`).
   - Mirrors uncommitted tracked diff (`git diff --binary HEAD | git apply`) and untracked non-skipped files into worktree.
   - Captures `evaluator_hashes`, `protected_test_hashes`, `baseline_manifest` (worktree, **20 MiB cap**), and `main_manifest` (main repo, **20 MiB cap**).
   - Runs baseline evals (or reuses verified clean HEAD via `_try_reuse_verified_head_baseline`).
   - Commit order: `save_worktree_controller_session()` (`worktree.json`) FIRST, then `atomic_write_text(.crsi_worktree_state.json)`.
2. **`evaluate_worktree_session()`:**
   - `_load_worktree_state()` verifies `.crsi_worktree_state.json` against controller `worktree.json`.
   - `_require_owned_active_worktree()` verifies confinement, non-symlink, direct child of `.crsi_worktrees`, and `.crsi_worktree_owner.json` match.
   - Computes `changes = _diff_manifest(baseline_manifest, _capture_manifest(wt_path))` (**20 MiB cap** — a >20 MiB file mutated in-place with preserved size and `mtime_ns` would be missed in `changes["modified"]`!).
   - Checks `evaluator_hashes` + `protected_test_hashes` (unconditional SHA-256).
   - Optionally stages immutable HEAD tests in temp dir (`_stage_head_tests_verification_dir`) and runs evals.
   - On `Accepted`: `_promote_worktree_changes()`:
     - Re-captures `main_now = _capture_manifest(root_real)` (**20 MiB cap** — concurrent edits to >20 MiB files in main with same size + `mtime_ns` would evade conflict check).
     - Stages originals into `.crsi_backups/_promote_rollback_<hex>/`.
     - Copies each changed file via temp file + `os.replace(tmp_dst, dst)` and unlinks deleted files; rolls back on exception (preserving rollback dir and raising `RollbackIncompleteError` if rollback fails).
   - `_cleanup_worktree_state()` -> removes owned worktree (`git worktree remove --force` + `_rmtree_with_retry`), sweeps orphaned CRSI-owned `wt_*` dirs, deletes `.crsi_worktree_state.json`, clears controller `worktree.json`.
   - `append_entry()` -> writes `sim_ledger.json` + `SIM_LEDGER.md` under `.crsi_ledger.lock`.

---

## 4. File Integrity Classification Matrix (Phase `3.2` Specification)

### Class A — Unconditional Streaming SHA-256 Required (No Size Cap)

Every file in Class A MUST be hashed with streaming SHA-256 (`_sha256_file`, 64 KiB chunks) regardless of file size (including > 20 MiB). It MUST NEVER degrade to `(size, mtime_ns)`.

| Category | Concrete Paths / Patterns in `crsi-kit` | Consuming Paths | Current Status |
| --- | --- | --- | --- |
| **A1. Evaluator scripts & transitive helpers** | `eval_suite/**`, scripts referenced in `eval_cmd` / `fast_eval_cmd`, declared `[tool.crsi.evaluator] protected_paths`, transitive local imports (`.py`, `.js`, `.mjs`, `.cjs`, `.ts`, `.sh`, `.ps1`) | `_capture_evaluator_hashes()`, `_check_evaluator_integrity()`, `_capture_manifest()`, `compute_eval_cache_key()` | Unconditional in `_capture_evaluator_hashes()`; **capped at 20 MiB** in `_capture_manifest()` |
| **A2. Test files, fixtures & golden data** | `tests/**`, `test/**`, `__tests__/**`, `fixtures/**`, `testing/**`, `test_helpers/**`, `_TEST_FILE_RE` matches (`test_*.py`, `*_test.py`, `*.test.*`, `*.spec.*`), static fixture extensions (`.json`, `.jsonl`, `.yaml`, `.yml`, `.toml`, `.csv`, `.sql`, `.txt`, `.golden`, `.snap`) | `_capture_protected_test_hashes()`, `_check_evaluator_integrity()`, `_capture_manifest()`, `compute_eval_cache_key()` | Unconditional in `_capture_protected_test_hashes()`; **capped at 20 MiB** in `_capture_manifest()` |
| **A3. Build, runner, and project configs / lockfiles** | `pyproject.toml`, `pytest.ini`, `setup.cfg`, `tox.ini`, `conftest.py`, `package.json`, `package-lock.json`, `pnpm-lock.yaml`, `yarn.lock`, `tsconfig.json`, `Makefile`/`makefile`/`GNUmakefile`, `vitest.config.*`, `jest.config.*`, `.github/workflows/**`, `requirements*.txt`, `uv.lock`, `poetry.lock`, `Cargo.toml`, `Cargo.lock`, `go.mod`, `go.sum` | `_discover_evaluator_files()`, `_stage_head_tests_verification_dir()`, `_capture_manifest()`, `compute_eval_cache_key()` | Runner-dependent in `_discover_evaluator_files()`; **capped at 20 MiB** in `_capture_manifest()` |
| **A4. Declared snapshot targets & backups** | Any `--target` file, `.crsi_backups/*`, `$CRSI_CONTROLLER_DIR/sessions/<repo_hash>/backups*/*` | `begin_snapshot_controller_init()`, `commit_snapshot_controller_init()`, `verify_snapshot_controller_session()`, `_find_mutated_targets()`, `_restore_targets_from_stage()`, `_capture_manifest()` | Unconditional in `controller_store` & pre-eval checks; **capped at 20 MiB** in `_capture_manifest()` |
| **A5. Controller state, session state & caches** | `snapshot.json`, `snapshot_initializing.json`, `worktree.json`, `.crsi_state.json`, `.crsi_worktree_state.json`, `.crsi_eval_cache.json`, `sim_ledger.json` | `controller_store.py` (HMAC + `canonical_state_sha256`), `eval_cache.py` (`compute_eval_cache_key`) | Unconditional HMAC/SHA-256 for controller/workspace state; cache key inherits `_capture_manifest()` gap |
| **A6. Source code & executable scripts in workspace** | Any `.py`, `.pyi`, `.js`, `.jsx`, `.mjs`, `.cjs`, `.ts`, `.tsx`, `.sh`, `.bash`, `.ps1`, `.bat`, `.cmd`, `.rs`, `.go`, `.java`, `.kt`, `.c`, `.h`, `.cpp`, `.hpp`, `.cs`, `.rb`, `.php`, `.sql`, `.toml`, `.yaml`, `.yml`, `.json`, `.ini`, `.cfg`, `.xml` tracked by manifest | `_capture_manifest()`, `_diff_manifest()`, `compute_eval_cache_key()`, `_promote_worktree_changes()` | **Capped at 20 MiB** in `_capture_manifest()` — must become unconditional SHA-256 in Phase `3.2` |

### Class B — Non-Critical Fast Fingerprint Allowed (Never Labeled Integrity Proof)

Only large (> 20 MiB) **non-safety-critical binary/media/dataset blobs** outside Class A directories/extensions and NOT referenced by `--target`, `eval_cmd`, `protected_paths`, or test/config paths may use a fast stat fingerprint:

- **Examples:** Large media assets (`.png`, `.jpg`, `.jpeg`, `.mp4`, `.mov`, `.wav`, `.mp3`, `.pdf`), opaque binary archives/weights (`.zip`, `.tar`, `.gz`, `.bz2`, `.xz`, `.7z`, `.bin`, `.dat`, `.parquet`, `.feather`, `.onnx`, `.pt`, `.gguf`, `.safetensors`, `.sqlite` data blobs outside `.crsi_*`).
- **Required Phase `3.2` contract for Class B entries:**
  1. Explicitly tagged fingerprint format (e.g., `["stat_unverified", size, mtime_ns]` vs. `["sha256", size, hex_digest]` or explicit `hash_kind` metadata) so callers and humans can distinguish cryptographic integrity proofs from unverified stat heuristics.
  2. **Never** reported or labeled as `"sha256"` or `"integrity proof"`.
  3. Whenever a Class B file is explicitly named in `--target`, `protected_paths`, or discovered as an evaluator/test dependency, it is **promoted to Class A** (unconditional SHA-256).

---

## 5. Handoff Map for Subsequent Plan 3 Phases

| Next Phase | Exact Target & Mechanism Based on This Inventory |
| --- | --- |
| **Phase `3.2` — Large-File Fingerprint Regression Fix** | Update `_capture_manifest()` in `crsi_kit/loop_runner.py` (and `eval_cache.py` docstring/key contract if needed) with a deterministic `_requires_unconditional_sha256(rel_path, extra_critical_rels)` classifier covering Class A1–A6 regardless of the 20 MiB cap; explicitly tag Class B >20 MiB stat fingerprints as non-cryptographic; add regression test mutating a >20 MiB safety-critical file with preserved `size` and `mtime_ns` (`os.utime(..., ns=...)`) proving manifest diff + eval cache invalidation trigger, plus benchmark hashing overhead. |
| **Phase `3.3` — Fault-Injected Crash-Point Recovery** | Add subprocess fault-injection tests killing child processes at: (1) snapshot init, (2) backup promotion, (3) target restore, (4) ledger write, and (5) cleanup. Verify exact SHA-256 byte restoration and zero unrelated file deletion; harden non-atomic `shutil.copy2` in `_restore_targets()` / `_restore_targets_from_controller_body()` if crash tests expose partial-write windows. |
| **Phase `3.4` — Per-Project Cross-Process Locking** | Introduce a deterministic per-project session lock (e.g., inside `$CRSI_CONTROLLER_DIR/sessions/<repo_hash>/session.lock` or `<repo>/.crsi_session.lock` using PID-aware `file_lock()` with stale-lock diagnostics) across `snapshot_baseline`, `evaluate_and_select`, `abort_snapshot`, and `git_isolation` lifecycle calls so concurrent sessions on Project A serialize/fail cleanly while Project B runs unblocked, keeping shared global SQLite index updates atomic. |
