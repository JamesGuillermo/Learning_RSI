# LocalCortex (`crsi-kit`) Technical Reference (`v1.0.0`)

> Looking for the plain-English overview? Start with [README.md](../README.md) or [SIMPLE_GUIDE.md](../SIMPLE_GUIDE.md). This document holds the detailed CLI contracts, JSON schemas, cryptographic chaining, statistical formulas, MCP protocol signatures, and security boundaries moved out of `README.md`.

---

## 1. CLI Entry Points & Core Flags

All entry points are declared in `pyproject.toml` and run on **100% Python 3.11+ standard library** (`crsi-kit[ml]` is strictly opt-in):

| Command | Module | Primary Purpose & Key Flags |
| :--- | :--- | :--- |
| `crsi-init` | `crsi_kit.init_project:main` | Scaffold ledger, evaluator, `START_PROMPT.md`, and IDE rules. Flags: `--ide {all,antigravity,vscode,cursor,minimal}`, `--gitignore-convo-log`, `--commit-convo-log`, `--skip-local-rule-if-global`, `--hooks`, `--hooks-strict`, `--uninstall-hooks`. |
| `crsi-setup` | `crsi_kit.setup_wizard:main` | Fresh PC & global setup. Flags: `--install-mcp` (safely merges `crsi-mcp` into `mcp_config.json` with backup + refreshes global `always_on` rule), `--install-antigravity`, `--status`, `--profile`, `--use-profile`. |
| `crsi-mcp` | `crsi_kit.mcp_server:main` | Local JSON-RPC 2.0 stdio MCP server exposing 5 sparse memory/governance tools (see Section 4). |
| `crsi-status` | `crsi_kit.status:main` | Context-budgeted orientation brief. Flags: `--query "<topic>"`, `--context-budget <tokens>`, `--max-chars <n>`, `--global` (works outside Git with `0` stray files), `--json`. |
| `crsi-sim` | `crsi_kit.sim_cli:main` | Memory, risk, analytics & lifecycle operations: `search`, `advise [--use-ml]`, `metrics [--json|--csv]`, `calibrate`, `promote <SIM-ID> [--dry-run]`, `log-check [--coverage]`, `merge`, `migrate`, `upgrade [--dry-run] [--refresh-templates]`, `plan set/show/clear`, `rule propose/list/show/approve/contest/supersede/archive/validate [--promote-global]`, `gist add/recall/revise/reinforce/list/show/archive/export/validate`, `convo add/list/query/export/promote`, `taste show/set/reset`, `skill list/queue/compile/harden/lifecycle/run/external`, `handoff show/save/prompt`. |
| `crsi-run` | `crsi_kit.loop_cli:main` | Fail-closed snapshot & isolated worktree loop: `snapshot`, `evaluate`, `status`, `abort [--from-controller]`, `cache status/clear`, `worktree start/status/evaluate/abort`. Key flags: `--target`, `--fast-eval-cmd`, `--eval-cmd`, `--cache-eval`, `--reuse-verified-head`, `--session <name>`, `--owned-paths <paths...>`, `--auto-commit`, `--gate {auto,improve,no-regress}`, `--allow-eval-change`, `--verify-against-head-tests`, `--trusted-exec`, `--sandbox`, `--timeout`. |
| `crsi-ui` | `crsi_kit.ui_server:main` | Localhost-only (`127.0.0.1`) HTTP + SSE Web Studio with 6 tabs. Flags: `--project-dir`, `--port` (default `8765`), `--no-open`, `--no-probe`. Supports `?demo_header=1` privacy-safe header mode. |
| `crsi-sync` | `crsi_kit.workspace_sync:main` | Multi-repo ledger CSV merge, optional cloud push (`--dry-run`), cross-project lessons `export`/`import`, and sanitized `export-community [--redact ...]`. |

---

## 2. Fail-Closed Evaluator Contract (`crsi.eval.v1`)

Full specification: [EVALUATOR_CONTRACT.md](EVALUATOR_CONTRACT.md).

```json
{
  "schema": "crsi.eval.v1",
  "score": 1.0,
  "passed": true,
  "evaluator_type": "deterministic",
  "eval_role": "dev_signal",
  "checks": [{"name": "unit_tests", "passed": true, "detail": "ok", "blocking": false}],
  "blocking_failures": [],
  "summary": "5/5 self-eval (full) checks passed (score=1.000)"
}
```

- **Fail-closed parsing:** Missing/malformed JSON, non-finite scores (`NaN`/`Inf`), non-zero exit codes, or any item in `blocking_failures` force `Rejected` and automatic baseline restoration.
- **Anti-tamper hashing:** Evaluator scripts, runner configs, `[tool.crsi.evaluator] protected_paths`, and protected tests (+ transitive local imports) are SHA-256 hashed at snapshot/worktree start. Mid-cycle modification fails closed unless `--allow-eval-change` is explicitly passed.
- **Module-size ratchet:** `eval_suite/eval.py` enforces `DEFAULT_NEW_MODULE_LINE_CAP = 500` on new `crsi_kit/*.py` modules and frozen ceilings on legacy modules.
- **Per-repo configuration (`pyproject.toml`):**
  ```toml
  [tool.crsi]
  eval_cmd = "python eval_suite/eval.py"
  fast_eval_cmd = "python eval_suite/eval.py --fast-only"
  protect_tests = true
  cache_eval = false
  # execution_mode = "sandbox"   # tighten-only; can never enable --trusted-exec

  [tool.crsi.evaluator]
  protected_paths = ["fixtures/"]
  ```

---

## 3. Verified Memory Scoreboard Math & SHA-256 Chain (`crsi_kit/memory_outcome.py`)

Scores are computed **strictly by Python code** from verified `crsi-run` evaluation outcomes—LLM calls cannot write or override scores.

1. **Retrieval Trace Logging:** `crsi_retrieve` appends `{session_id, timestamp, query, scope, memory_ids}` to `.crsi_local/retrieval_trace.jsonl`.
2. **Automatic Outcome Attribution:** When `crsi-run evaluate` or `crsi-run worktree evaluate` finishes, `record_verified_outcome()` attaches the active retrieval trace to the real eval verdict (`Accepted` / `Rejected`, `score_delta`, `blocking_failures`) and appends a SHA-256 hash-chained record (`prev_hash` → `entry_hash`) to `.crsi_local/memory_outcomes.jsonl`.
3. **Conservative Wilson Lower-Bound Score (`0–100`):**
   - Memories with `0` verified eval outcomes remain strictly **`null` (`Unscored`)** and are excluded from Fleet Avg / Median.
   - For a memory with $n \ge 1$ verified uses and $k$ positive/clean passes (with regression penalties applied on failures), let $\hat{p} = k / n$ and $z = 1.645$ (90% lower confidence bound):
     $$\text{wilson\_low} = \frac{\hat{p} + \frac{z^2}{2n} - z\sqrt{\frac{\hat{p}(1-\hat{p}) + \frac{z^2}{4n}}{n}}}{1 + \frac{z^2}{n}}$$
     $$\text{verified\_score} = \text{round}(100 \times \text{wilson\_low}, 1)$$
   - Because Wilson lower-bound shrinks small-$n$ samples conservatively, a single lucky win scores ~`67.1`, while repeated verified wins converge smoothly toward `85+`.
4. **Hardened Procedural Skills (`crsi_kit/skill_registry.py`):**
   - **Compile-Ready Gate:** `verified_uses >= 3`, `verified_score >= 85.0`, and `regressions == 0`.
   - **`harden_skill()`:** Writes a versioned, SHA-256-checksummed, OS read-only skill manifest (`0o444`) linked to its accepted `SIM-XXXX` provenance IDs, queryable via `crsi_skills` with zero ledger scans.

---

## 4. Local MCP Server (`crsi-mcp`, JSON-RPC 2.0 over `stdio`)

Implemented in `crsi_kit/mcp_server.py` and `crsi_kit/mcp_tools.py` using pure Python stdlib:

| Tool | Required Args | Behavior & Guarantees |
| :--- | :--- | :--- |
| `crsi_orient` | `query` (`workspace_dir`, `budget`) | Sparse top-3 orientation across rules, episodes, gists, workflow/hardened skills, compact `user_taste` (`<= 200` tokens), `environment_notes`, `external_skill_hints`, and `skill_compile_needed`. In uninitialized folders, runs in `global` mode and writes **0 stray files**. |
| `crsi_retrieve` | `query` (`workspace_dir`, `k`, `scope`) | Strict sparse FTS5/BM25 retrieval across episodes, conditional rules, and gists; logs project retrieval trace to `.crsi_local/retrieval_trace.jsonl`. |
| `crsi_advise` | `targets`, `rationale` (`workspace_dir`, `problem_id`) | Pre-edit risk score (`low`/`medium`/`high`), historical rejection overlap, sensitive-surface flags, and matching rules/exceptions. |
| `crsi_log_turn` | `prompt`, `insight`, `pareto` (`workspace_dir`, `facts`, `thinking_effort`, 5W1H) | Appends privacy-sanitized Layer C human journal entry to `$CRSI_HOME/.crsi/conversations.jsonl` without bloating AI context. |
| `crsi_skills` | `action` (`list`/`run`/`propose`/`harden`/`lifecycle`/`external`, `workspace_dir`, `skill_id`) | Lists, runs, proposes Tier-1 workflows, hardens Tier-2 Python skills, evaluates ACT-R/Wilson lifecycle, or queries reference-only external skills. |

---

## 5. Execution Trust Boundary, Isolation & Persistence

Full threat catalog: [EXECUTION_THREAT_MODEL.md](EXECUTION_THREAT_MODEL.md) and [SECURITY.md](../SECURITY.md).

- **Execution modes:** `host-argv` (default, `shell=False`, rejects shell metacharacters), `--trusted-exec` (explicit host shell opt-in with loud banner), `--sandbox` (Linux `bubblewrap`/`bwrap` only; fails closed on Windows/macOS or missing userns—zero silent downgrade).
- **Process cleanup & I/O caps:** Win32 Job Objects (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`) on Windows; process-group `SIGKILL` + `bwrap --die-with-parent` on POSIX; independent `4 MiB` stdout/stderr drain cap.
- **Off-workspace HMAC controller store:** Session state and pre-baseline backups are HMAC-signed and stored in `$CRSI_CONTROLLER_DIR` or `$CRSI_HOME/.crsi/sessions/<repo_hash>/` (`crsi_kit/controller_store.py`). Interrupted or tampered workspace sessions recover idempotently via `crsi-run abort --from-controller`.
- **Worktree isolation & parallel sessions:** `crsi-run worktree start` creates a detached Git worktree under `.crsi_worktrees/` with transactional promotion rollback, automatic Windows `-c core.longpaths=true` handling, and automatic cleanup (`crsi_kit/worktree_sessions.py`). Parallel agent windows can run concurrently via `--session <name> --owned-paths <paths...>` (HMAC controller records and workspace state keyed per session, blocking overlapping ownership at `start` and out-of-scope edits at `evaluate`). Passing `--auto-commit` on `evaluate` or `worktree evaluate` runs a scoped `git commit --only` strictly for verified files + `sim_ledger.json` + `SIM_LEDGER.md` (never sweeps unrelated staged files, never pushes). *(Isolates repo files, not an OS security sandbox.)*
- **Atomic writes & `CRSI_HOME` isolation:** Temp-file replacement + retry-safe lock files (handling Windows `DELETE_PENDING` races). Setting `CRSI_HOME` isolates all user-level stores (`~/.crsi/*`) for tests and multi-tenant benchmarks.
- **Web Studio security (`crsi-ui`):** Strictly bound to `127.0.0.1`; requires per-session `X-CRSI-Token` + `HttpOnly; SameSite=Strict` session cookie; enforces `Host`, `Origin`, and `Sec-Fetch-Site` DNS-rebinding/CSRF guards plus strict `Content-Security-Policy` with zero external CDNs.

---

## 6. Architecture & Repository Map

```text
crsi_kit/
├── mcp_server.py, mcp_tools.py, mcp_skill_ops.py  # JSON-RPC 2.0 stdio MCP server & 5 sparse tools
├── memory_outcome.py, skill_registry.py, skill_compiler.py, skill_lifecycle.py,
│   external_skills.py, user_taste.py, handoff.py, skill_cli.py, skill_dashboard.py  # Living 2-tier skills, taste & router
├── loop_cli.py, loop_runner.py, git_isolation.py, worktree_sessions.py,
│   sandbox_adapter.py, controller_store.py, recovery_manager.py,
│   evaluator_contract.py, gate_persistence.py, eval_cache.py, session_lock.py  # Execution & recovery engine
├── sim_store.py, rule_store.py, gist_store.py, convo_store.py,
│   promotion_firewall.py, memory_index.py, plan_store.py, status.py  # CoALA 4x3 memory brain
├── risk_advisor.py, ml_advisor.py, metrics.py, statistical_summary.py,
│   live_learning_monitor.py, control_observer.py, harness_eval.py, upgrader.py  # Analytics & governance
├── ui_server.py, ui_dashboard.py, ui_proof.py, arch_graph.py, ui_assets/  # 6-tab local Web Studio
└── init_project.py, setup_wizard.py, stack_detector.py, workspace_sync.py, profiles.py
```

---

## 7. Verification, Calibration & Benchmark Commands

```bash
# Fast Tier-1 health card (~1s: py_compile + module_size_ratchet + privacy_hygiene)
python eval_suite/eval.py --fast-only --card

# Full self-evaluator (py_compile + ratchet + hygiene + all unit tests + 65-check readiness_sim)
python eval_suite/eval.py

# Individual gates & compatibility checks
ruff check crsi_kit eval_suite tests
python -m unittest tests/test_py311_compat.py tests/test_hygiene.py tests/test_plan8_no_prose_audit.py -v
python -m crsi_kit.harness_eval --project-dir .

# Mechanism regression benchmark & risk calibration
python examples/sim_ab_benchmark/run_ab_benchmark.py
python examples/readiness_sim/run_readiness_sim.py
crsi-sim calibrate
```

Related deep technical docs: [COGNITIVE_MEMORY_ARCHITECTURE.md](COGNITIVE_MEMORY_ARCHITECTURE.md) · [EVALUATOR_CONTRACT.md](EVALUATOR_CONTRACT.md) · [EXECUTION_THREAT_MODEL.md](EXECUTION_THREAT_MODEL.md) · [GLOSSARY.md](GLOSSARY.md) · [adr/](adr/).
