# Plan 12 — LCOS Harness Auto-Activation, Sparse Retrieval, Code-Only Memory Scoring & Hardened Skills

> **Status:** **DONE** (`12.1`–`12.4` complete; Horizon 2 LCOS harness, sparse retrieval, code-only memory scoring & hardened skills live-verified for `v1.0.0`). `AEGL-6.1` Stage B external replication remains cleanly paused on branch `wip/aegl-6.1` (`56d5ddb`).
> **Design Rule:** **Efficient & Effective Token Use** — zero redundant rebuilds of existing `crsi-kit` engines, strict `<= 500` lines per new module (`eval_suite/eval.py` ratchet), **100% Python 3.11+ stdlib** (zero new pip dependencies), privacy-clean (`tests/test_hygiene.py`), and `CRSI_HOME`-hermetic (`RULE-0005`, `RULE-0006`).
> **Mandatory Per-Phase Push & CI Contract:** Every completed phase/wave **MUST push its verified commit** (`git push origin main` for sequential Waves 1, 3, 4; `git push -u origin plan12/<track>` for parallel Wave 2 branches) and **confirm GitHub Actions CI (`ubuntu-latest` + `windows-latest` × Python `3.11–3.13`) is green** before advancing to the next wave. `.github/workflows/ci.yml` triggers on both `main` and `plan12/**` so cross-OS and Python 3.11 regressions are caught immediately with zero end-of-plan merge surprises.
> **Research Alignment:** *Harness Optimization* ([Niklaus, 2026](https://huggingface.co/spaces/joelniklaus/harness-optimization); *Meta-Harness*, [arXiv:2603.28052](https://openreview.net/pdf?id=tmbOUyFx3R)), *Self-Improvement Memory* ([arXiv:2611.18856](https://arxiv.org/abs/2611.18856)), and *Voyager Programmatic Skills* ([arXiv:2305.16291](https://arxiv.org/abs/2305.16291)).

---

## 0. Master Roadmap & Architecture-Map Status Tracker (Live In `crsi-ui`)

| Priority | Plan | Horizon | Goal | Depends On | Status |
| --- | --- | --- | --- | --- | --- |
| P0 | **Plan 0** | H1 | Baseline capture, scope quarantine & Grill-Me ADRs | None | `[x]` Done (`0.1`–`0.4`) |
| P1 | **Plan 1** | H1 | Fail-closed evaluator JSON contract | Plan 0 | `[x]` Done (`1.1`–`1.4`) |
| P1 | **Plan 2** | H1 | OS-honest evaluator execution trust boundary | Plan 0 | `[x]` Done (`2.1`–`2.4`) |
| SQ | **Side-Quest 2.5** | H1 | Zero-token interactive AST architecture & dependency map in `crsi-ui` | Plan 2 | `[x]` Done (`2.5`) |
| P1 | **Plan 3** | H1 | Recovery, SHA-256 integrity & multi-project locking | Plans 1–2 | `[x]` Done (`3.1`–`3.4`) |
| P1 | **Plan 4** | H1 | CoALA 4x3 memory provenance, corruption & privacy firewall | Plan 0 | `[x]` Done (`4.1`–`4.4`) |
| P2 | **Plan 5** | H1 | Passive control observer & matched paired sessions | Plans 2, 4 | `[x]` Done (`5.1`–`5.5`) |
| P2 | **Plan 6** | H1 | Claim-indexed compute efficiency & learning metrics | Plan 5 | `[x]` Done (`6.1`–`6.5`) |
| P2 | **Plan 7** | H1 | Relevance-ranked repository context & `/how` map | Plan 6 | `[x]` Done (`7.1`–`7.5`) |
| P3 | **Plan 8** | H1 | Deterministic ops & P-Stack `/no-prose` instruction pruning | Plans 3, 6–7 | `[x]` Done (`8.1`–`8.5`) |
| P3 | **Plan 9** | H1 | Responsibility-driven decomposition of core monoliths | Plans 1–4, 8 | `[x]` Done (`9.1`–`9.5`) |
| P3 | **Plan 10** | H1 | OOD transfer, cross-project isolation & blind audit (`10.4` automated QA) | Plans 5–8 | `[x]` Done (`10.1`–`10.3`, `10.5` Complete; `10.4` automated QA) |
| P3 | **Plan 11** | H1 | Proof UI, human queue, CI (`8/8` green), `11.4` split & `11.6` GO | Plans 1–10 | `[x]` Done (`11.6` GO signed at `AEGL-5.2`) |
| A0 | **Plan AEGL-0** | AEGL | Activate AEGL (`ADR-0005`), reuse inventory & frozen preregistration | Plan 11 | `[x]` Done (`0.1`–`0.2`) |
| A1 | **Plan AEGL-1** | AEGL | Thin live AEGL feed in `crsi-ui` & frozen 2-stage hybrid benchmark | Plan 11 | `[x]` Done (`1.1`–`1.2`) |
| A2 | **Plan AEGL-2** | AEGL | 3-arm paired live-agent runner & dev baseline (`72` runs) | Plan 11 | `[x]` Done (`2.1`–`2.2`) |
| A3 | **Plan AEGL-3** | AEGL | Quarantined candidate proposer hook & adversarial suite | Plan 11 | `[x]` Done (`3.1`–`3.2`) |
| A4 | **Plan AEGL-4** | AEGL | Fail-closed statistical gate, atomic rollback & holdout replay | Plan 11 | `[x]` Done (`4.1`–`4.2`) |
| A5 | **Plan AEGL-5** | AEGL | Automated blinded `10.4` + paired `11.4` remainder & `11.6` closure bundle | Plan 11 | `[x]` Done (`5.1`–`5.2`; Plan 12 unlocked) |
| A6 | **Plan AEGL-6** | AEGL | Clean-room Stage B external OSS replication (optional external proof) | Plan 11 | `[ ]` Paused (saved on `wip/aegl-6.1`; deferred until after Plan 12) |
| H2 | **Plan 12** | H2 | LCOS harness auto-activation (`crsi-mcp`), sparse retrieval, code-only memory scoring & hardened skills | Plan 11 | `[x]` Done (`12.1`–`12.4` live-verified) |

---

## 1. Scope & Anti-Bloat Contract (What We Reuse vs. What We Build)

| Already Built (Reuse — Do NOT Rebuild) | Built in Plan 12 (Exact Gaps Closed) | Explicitly Deferred (Out of Scope) |
| :--- | :--- | :--- |
| SQLite FTS5 + weighted BM25 index (`crsi_kit/memory_index.py`) | **Auto-Activation:** `trigger: always_on` global rule + zero-dep stdio MCP server (`crsi-mcp`) registered in `~/.gemini/config/mcp_config.json`. | LinUCB contextual bandit matrix math (unneeded overhead). |
| Code-only eval runner (`crsi_kit/loop_runner.py` + `evaluator_contract.py`) | **Strict Sparse Output:** Stop rules from telling agents to read `sim_ledger.json`/`SIM_LEDGER.md`; filter `crsi-status` rejections strictly by query relevance (`top-3`). | TD-Error RL formulas (replaced by transparent verified pass-rate + avg/median). |
| Negative-pair failure tracking (`sim_ledger.json`) & AEGL statistical gate (`aegl_gate.py`) | **Code-Only Per-Memory Scoring:** New memories start `Unscored (None)`; scores (`0–100`) update *only* from code-verified `crsi-run`/eval outcomes when retrieved, with avg/median plotted in `crsi-ui`. | Local Ollama offline sleep-compiler daemon (preserves 100% stdlib zero-dep boundary). |
| Append-only provenance rules (`rule_store.py`) & privacy firewall (`tests/test_hygiene.py`) | **Hardened Procedural Skills:** `3+` verified patterns graduate into unit-tested, SHA-256-locked read-only Python tools executable directly via `crsi-mcp` (0-scan). | `AEGL-6.1` Stage B external OSS replication (paused on `wip/aegl-6.1`). |

---

## 2. Parallel-Ready 4-Wave Execution Graph

```mermaid
flowchart LR
    W1["Wave 1 (Sequential)<br/>12.1 Global Trigger +<br/>Strict Sparse Filter"] --> W2A["Wave 2A (Parallel)<br/>12.2A Stdlib MCP Server<br/>(crsi-mcp)"]
    W1 --> W2B["Wave 2B (Parallel)<br/>12.2B Code-Only<br/>Memory Scoring"]
    W1 --> W2C["Wave 2C (Parallel)<br/>12.2C Hardened<br/>Skill Registry"]
    W2A --> W3["Wave 3 (Sequential)<br/>12.3 Wire MCP + crsi-run<br/>Hook + crsi-ui Graph"]
    W2B --> W3
    W2C --> W3
    W3 --> W4["Wave 4 (Sequential)<br/>12.4 Live Cutover &<br/>Blank-Project Smoke Test"]
```

**Why Wave 2 runs safely in parallel (3 agents at once):**
Each Wave 2 track creates **100% exclusive new files** (`<= 500` lines each) and **never edits shared legacy files** (`pyproject.toml`, `loop_runner.py`, `ui_dashboard.py`, `init_project.py`). Wave 3 merges and wires all three cleanly in one deterministic integration pass.

---

## 3. Detailed Phase Specifications & File Ownership

### Wave 1 — Phase `12.1`: Global Always-On Rule & Strict Sparse Retrieval Filtering (Sequential)
- **Model & Budget:** Gemini Neon (`Medium` or `High`), target `<= 50K` tokens.
- **Files Owned:**
  - `crsi_kit/sparse_filter.py` *(new, `<= 250` lines)* — query-scoped rejection & episode filtering helpers (strict top-`k`, zero unrelated dumps when `--query` is supplied).
  - `crsi_kit/status.py` *(small delta, stay strictly `<= 1429` lines)* — delegate `--query` rejection filtering to `sparse_filter.py` so `open_rejections` and `Rejected Approaches` only show query-matched items (max `3`) instead of dumping every unresolved rejection in the ledger.
  - `crsi_kit/init_project.py` *(small delta, stay strictly `<= 811` lines)* — add `trigger: always_on` YAML frontmatter to the global `crsi-sim-protocol.md` template, remove the `"Inspect sim_ledger.json / SIM_LEDGER.md"` full-scan instruction, and point agents to sparse retrieval (`crsi_orient` / `crsi_retrieve` MCP tools or `crsi-status --query`).
  - `tests/test_plan12_sparse_and_trigger.py` *(new)* — verifies `trigger: always_on` frontmatter, zero `"Inspect sim_ledger.json"` full-scan wording, and that `crsi-status --query "<topic>"` never dumps unrelated open rejections.
- **Done Criteria:** `python eval_suite/eval.py` passes (`score=1.000`), `ruff check` clean, `test_py311_compat` clean, `ACTIVE_PLAN.json` advanced to `12.2`, committed with `sim_ledger.json` + `SIM_LEDGER.md`, **pushed to `origin/main`**, and **GitHub Actions CI verified green**.

---

### Wave 2 — Three Independent Parallel Tracks (Run Simultaneously in Separate Agent Windows / Git Branches!)

> **Parallel Git Safety & CI Rule:** Launch **Track A**, **Track B**, and **Track C** on 3 separate short-lived branches (`plan12/12.2a-mcp`, `plan12/12.2b-scoring`, `plan12/12.2c-skills`) branched from the CI-green `12.1` `main` SHA. Each agent validates locally (`unittest` + `test_py311_compat` + `test_hygiene` + `ruff`), **pushes its branch (`git push -u origin plan12/...`) so GitHub Actions CI validates Ubuntu + Windows × Python 3.11–3.13 independently**, and confirms green CI. Wave 3 merges all 3 CI-green branches with zero conflicts and runs 1 combined `crsi-run` verification + `origin/main` push.

#### Track `12.2A` (Parallel) — Zero-Dep Stdlib MCP Server (`crsi-mcp`)
- **Model & Budget:** Gemini Neon (`High`), target `<= 65K` tokens.
- **Exclusive Files (New Only):**
  - `crsi_kit/mcp_server.py` (`<= 450` lines) — 100% Python 3.11+ stdlib JSON-RPC 2.0 stdio server (`initialize`, `notifications/initialized`, `tools/list`, `tools/call`, `ping`), clean Content-Length / NDJSON framing, strict stderr-only diagnostics.
  - `crsi_kit/mcp_tools.py` (`<= 450` lines) — 5 native tools:
    1. `crsi_orient(query, workspace_dir=".", budget=600)` — auto-detects project vs. global mode; works in brand-new blank workspaces with **zero** stray files; returns top-3 relevant rules/episodes/skills only.
    2. `crsi_retrieve(query, k=3, scope="auto", workspace_dir=".")` — strict sparse BM25/FTS5 retrieval; appends `{session_id, timestamp, query, memory_ids}` to `.crsi_local/retrieval_trace.jsonl` (only when project is initialized) for code-only outcome attribution.
    3. `crsi_advise(targets, rationale, workspace_dir=".")` — wraps `risk_advisor`.
    4. `crsi_skills(action, skill_id=None, args=None, query="", workspace_dir=".")` — lists or invokes hardened read-only skills (gracefully returns empty list if `skill_registry` is not yet wired).
    5. `crsi_log_turn(prompt, insight, facts, pareto, thinking_effort="medium", workspace_dir=".")` — wraps Layer C `convo_store`.
  - `tests/test_plan12_mcp_server.py` — full stdio subprocess round-trip test, blank-workspace zero-stray-file check, `CRSI_HOME` isolation.

#### Track `12.2B` (Parallel) — Code-Only Per-Memory Outcome Scoring Engine
- **Model & Budget:** Gemini Neon (`High`), target `<= 65K` tokens.
- **Exclusive Files (New Only):**
  - `crsi_kit/memory_outcome.py` (`<= 450` lines) — 100% stdlib, deterministic, tamper-resistant per-memory scoring engine:
    - **Cold-start honesty:** Any newly created memory (`SIM-*`, `RULE-*`, `GIST-*`) starts with `verified_score: None`, `status: "unscored"`, `verified_uses: 0`. Rejects manual/LLM-injected numeric scores.
    - **Code-only updates:** `record_verified_outcome(project_dir, sim_id, retrieved_ids, baseline_score, candidate_score, verdict, eval_exit_code)` appends a canonical JSONL record to `.crsi_local/memory_outcomes.jsonl` (with SHA-256 chain hash) ONLY from code-verified eval results.
    - **Transparent deterministic formula (`0–100`):** For each memory with `n >= 1` verified outcomes:
      - Computes `verified_pass_rate = passes / n`, `no_regression_rate`, and Wilson lower-bound conservative score (`0–100` scale, rounded to 1 decimal) so `n=1` never exaggerates mastery while `n>=3` consistent wins converge cleanly toward `85–100`.
      - Computes fleet summary `avg` and `median` across all **scored** memories (strictly excluding `None`/unscored items, plus reporting `unscored_count` separately).
      - Flags `compile_candidate: True` when `verified_wins >= 3` and `verified_score >= 85.0` and `regressions == 0`.
  - `tests/test_plan12_memory_outcome.py` — verifies new memory starts `None`, proves manual/AI score injection is rejected, verifies exact `avg`/`median` math (matching `[95, 70, 87, 97, 80] -> avg 85.8, median 87.0`), tamper detection, and `CRSI_HOME` isolation.

#### Track `12.2C` (Parallel) — Stdlib Hardened Procedural Skill Registry (Voyager-Style)
- **Model & Budget:** Gemini Neon (`Medium` or `High`), target `<= 65K` tokens.
- **Exclusive Files (New Only):**
  - `crsi_kit/skill_registry.py` (`<= 450` lines) — 100% stdlib deterministic skill lifecycle:
    - Storage: `crsi_skills/` (project) and `$CRSI_HOME/.crsi/skills/` (global) with `skills_manifest.json` storing `{skill_id, summary, version, source_sim_ids, sha256, verified_at, read_only, entry_args}`.
    - **80/20 Promotion Gate (`harden_skill`):** Requires `>= 3` distinct verified `Accepted` `SIM-*` refs (or `compile_candidate` proof), runs the skill's bundled `unittest` suite in an isolated subprocess (`timeout=30`), computes SHA-256, locks the `.py` file read-only (`os.chmod(..., 0o444)`), and registers its 1-line tool signature.
    - **Fail-Closed Execution (`run_hardened_skill`):** Re-computes SHA-256 before execution; aborts immediately if tampered; runs in subprocess with scrubbed env and timeout; returns structured JSON output (`exit_code`, `stdout`, `duration_ms`).
    - **Consolidation Pruning Helper:** Marks consolidated episodic IDs as `superseded_by_skill` metadata so active sparse retrieval prefers the 0-scan skill signature over raw prose logs (without deleting the immutable ledger).
  - `tests/test_plan12_skill_registry.py` — blocks `< 3` verified refs, blocks failing unit tests, blocks post-hardening file tampering (SHA-256 mismatch), verifies read-only lock & clean subprocess execution, `CRSI_HOME` isolation.

---

### Wave 3 — Phase `12.3`: Full Integration, `crsi-run` Auto-Hook, IDE Auto-Config & Honest `crsi-ui` Memory Scoreboard (Sequential)
- **Model & Budget:** Gemini Neon (`High`), target `<= 75K` tokens.
- **Prerequisites:** Wave 2A, 2B, and 2C merged into `main`.
- **Files Owned:**
  - `pyproject.toml` — add console script `crsi-mcp = "crsi_kit.mcp_server:main"`.
  - `crsi_kit/setup_wizard.py` — add `--install-mcp` flag (safe merge into `~/.gemini/config/mcp_config.json` with timestamped backup, plus refreshes `~/.gemini/config/rules/crsi-sim-protocol.md` with `trigger: always_on`).
  - `crsi_kit/loop_runner.py` & `crsi_kit/git_isolation.py` *(tiny `<= 15`-line hook each, respecting existing line caps)* — after code-only `EvalResult` is computed, consume recent `.crsi_local/retrieval_trace.jsonl` IDs and call `memory_outcome.record_verified_outcome(...)` automatically (zero LLM involvement).
  - `crsi_kit/mcp_tools.py` — wire live `skill_registry` calls into `crsi_skills` tool and auto-surface `compile_candidate` hints in `crsi_orient`.
  - `crsi_kit/ui_dashboard.py` + `crsi_kit/live_learning_monitor.py` + `crsi_kit/ui_assets/memory_scores_ui.js` *(new, `<= 350` lines)* + `crsi_kit/ui_assets/index.html` — add **Verified Memory Scoreboard** panel showing:
    - Per-memory table (`ID`, `Memory`, `Code-Verified Score (0–100 or Unscored)`, `n`, `Status`, `Compile Ready?`),
    - Fleet `Avg`, `Median`, `Scored vs. Unscored` counts, and `Hardened Skills` count,
    - Honest `mcp_events_attached` boolean derived from actual retrieval traces.
  - `tests/test_plan12_integration.py` — end-to-end integration test covering blank workspace MCP orient → sparse retrieve → `crsi-run` code-only memory score update → `/api/dashboard` JSON payload → hardened skill invocation.
- **Done Criteria:** `python eval_suite/eval.py` passes (`score=1.000`), `ruff check` clean, `pip install -e . --no-deps --no-build-isolation` registers `crsi-mcp`, `ACTIVE_PLAN.json` advanced to `12.4`, committed with `sim_ledger.json` + `SIM_LEDGER.md`, **pushed to `origin/main`**, and **GitHub Actions CI verified green**.

---

### Wave 4 — Phase `12.4`: Live Workstation Cutover, Blank-Project Smoke Test & `v1.0.0` Readiness (Sequential)
- **Model & Budget:** Gemini Neon (`Medium`), target `<= 45K` tokens.
- **Tasks:**
  1. Run `pip install -e . --no-deps --no-build-isolation` and `crsi-setup --install-mcp`.
  2. Verify `~/.gemini/config/mcp_config.json` contains `crsi-mcp` and `~/.gemini/config/rules/crsi-sim-protocol.md` has `trigger: always_on` (and zero `"Inspect sim_ledger.json"` full-scan lines).
  3. Run a clean blank-folder smoke test (temp directory outside `Learning_RSI`) proving all 4 executive criteria:
     - Zero Box 0 copy-paste needed (`crsi-mcp` auto-orients cleanly with 0 stray files),
     - Sparse retrieval returns `<= 3` relevant entries (`0` unrelated rejection dumps),
     - New memory starts `Unscored (None)` and updates strictly via code-only eval,
     - First real recurring repo skill compiles, locks read-only, and runs via `crsi-mcp`.
  4. Run full verification: `python eval_suite/eval.py`, `python -m unittest tests/test_py311_compat.py tests/test_hygiene.py tests/test_plan8_no_prose_audit.py`, `ruff check crsi_kit eval_suite tests`.
  5. Update `PLAN_12` status to `[x]` Done, **push final commit to `origin/main`**, confirm **GitHub Actions CI green**, optionally clean up merged `plan12/*` branches, and present `v1.0.0` Go/No-Go summary.

---

## 4. Operator Execution Guide & Copy-Paste Agent Handoff Prompts

> **How to Execute Without Getting Lost:**
> 1. Run **Wave 1** in 1 fresh chat window → commits, pushes `origin/main`, confirms CI green.
> 2. Open **3 fresh chat windows at the same time** and paste **Wave 2A**, **Wave 2B**, and **Wave 2C** (one prompt per window) → each pushes its `plan12/*` branch and confirms CI green independently.
> 3. Run **Wave 3** in 1 fresh chat window → merges the 3 CI-green Wave 2 branches, wires everything together, commits, pushes `origin/main`, confirms CI green.
> 4. Run **Wave 4** in 1 fresh chat window → live workstation cutover, smoke test, final push & CI green!

### Prompt 1 — Wave 1 (`Phase 12.1` — Start Here)
**Select Model:** Gemini Neon (`Medium` or `High`) | **Context Budget:** `<= 50K`
```text
Execute Plan 12 — Wave 1 (Phase 12.1) from `docs/plans/PLAN_12_LCOS_HARNESS_AND_VERIFIED_MEMORY.md`.

First:
1. Run `crsi-status --query "Plan 12.1 sparse filter always_on trigger" --context-budget 600`.
2. Read ONLY Section 3 (Wave 1 / Phase 12.1) of `docs/plans/PLAN_12_LCOS_HARNESS_AND_VERIFIED_MEMORY.md`.
3. Run `crsi-sim advise` on your target files (`crsi_kit/sparse_filter.py`, `crsi_kit/status.py`, `crsi_kit/init_project.py`, `tests/test_plan12_sparse_and_trigger.py`).

Then implement Phase 12.1 via `crsi-run worktree start --reuse-verified-head --fast-eval-cmd "python eval_suite/eval.py --fast-only" --eval-cmd "python eval_suite/eval.py" --timeout 300`:
- Keep `crsi_kit/sparse_filter.py` <= 250 lines and legacy files strictly within their `eval_suite/eval.py` line caps.
- Ensure 100% Python 3.11+ stdlib (no PEP 701 f-strings; run `tests/test_py311_compat.py`) and `CRSI_HOME` test isolation (`RULE-0005`).
- Evaluate via `crsi-run worktree evaluate`, advance `ACTIVE_PLAN.json` to `12.2`, commit code + `sim_ledger.json` + `SIM_LEDGER.md` to `main`, and **push to `origin/main` (`git push origin main`)**.
- Check GitHub Actions CI status (`gh run list -L 3` / `gh run watch` if `gh` is available, otherwise report the commit SHA + Actions link) and stop once `main` is pushed & verified green so I can launch Wave 2 in parallel.
```

### Prompt 2A / 2B / 2C — Wave 2 (Run All 3 in Parallel After Wave 1 Is Pushed & CI-Green!)

**Window A — Track `12.2A` (Stdlib MCP Server)** | **Model:** Gemini Neon (`High`) | **Budget:** `<= 65K`
```text
Execute Plan 12 — Parallel Track 12.2A (`crsi-mcp` Stdlib MCP Server) from `docs/plans/PLAN_12_LCOS_HARNESS_AND_VERIFIED_MEMORY.md`.

Rules for safe parallel execution:
1. Create a dedicated git worktree & branch `plan12/12.2a-mcp` from current `main` (do NOT commit directly to `main` and do NOT touch ANY existing shared files like `pyproject.toml`, `loop_runner.py`, `ui_dashboard.py`, or `sim_ledger.json`).
2. Create ONLY your exclusively owned files:
   - `crsi_kit/mcp_server.py` (<= 450 lines, 100% Python 3.11+ stdlib)
   - `crsi_kit/mcp_tools.py` (<= 450 lines, 100% Python 3.11+ stdlib)
   - `tests/test_plan12_mcp_server.py` (100% CRSI_HOME-isolated)
3. Verify with: `python -m unittest tests/test_plan12_mcp_server.py tests/test_py311_compat.py tests/test_hygiene.py -v` and `ruff check crsi_kit/mcp_server.py crsi_kit/mcp_tools.py tests/test_plan12_mcp_server.py`.
4. Commit your branch (`git commit --no-verify -m "feat(plan12): 12.2A stdlib MCP server"`), **push to origin (`git push -u origin plan12/12.2a-mcp`)** so GitHub Actions CI validates it across Ubuntu/Windows & Python 3.11–3.13, and report the branch name, CI status, and test summary. (SIM ledger logging happens cleanly on `main` right after Wave 2 merges in Wave 3.)
```

**Window B — Track `12.2B` (Code-Only Per-Memory Scoring)** | **Model:** Gemini Neon (`High`) | **Budget:** `<= 65K`
```text
Execute Plan 12 — Parallel Track 12.2B (Code-Only Per-Memory Outcome Scoring) from `docs/plans/PLAN_12_LCOS_HARNESS_AND_VERIFIED_MEMORY.md`.

Rules for safe parallel execution:
1. Create a dedicated git worktree & branch `plan12/12.2b-scoring` from current `main` (do NOT commit directly to `main` and do NOT touch ANY existing shared files like `loop_runner.py`, `ui_dashboard.py`, or `sim_ledger.json`).
2. Create ONLY your exclusively owned files:
   - `crsi_kit/memory_outcome.py` (<= 450 lines, 100% Python 3.11+ stdlib)
   - `tests/test_plan12_memory_outcome.py` (100% CRSI_HOME-isolated; verify new memory starts `None`, manual/AI score injection rejected, exact avg/median math `[95, 70, 87, 97, 80] -> avg 85.8, median 87.0`, SHA-256 chain integrity)
3. Verify with: `python -m unittest tests/test_plan12_memory_outcome.py tests/test_py311_compat.py tests/test_hygiene.py -v` and `ruff check crsi_kit/memory_outcome.py tests/test_plan12_memory_outcome.py`.
4. Commit your branch (`git commit --no-verify -m "feat(plan12): 12.2B code-only per-memory outcome scoring"`), **push to origin (`git push -u origin plan12/12.2b-scoring`)** so GitHub Actions CI validates it across Ubuntu/Windows & Python 3.11–3.13, and report the branch name, CI status, and test summary.
```

**Window C — Track `12.2C` (Hardened Procedural Skill Registry)** | **Model:** Gemini Neon (`Medium` or `High`) | **Budget:** `<= 65K`
```text
Execute Plan 12 — Parallel Track 12.2C (Stdlib Hardened Procedural Skill Registry) from `docs/plans/PLAN_12_LCOS_HARNESS_AND_VERIFIED_MEMORY.md`.

Rules for safe parallel execution:
1. Create a dedicated git worktree & branch `plan12/12.2c-skills` from current `main` (do NOT commit directly to `main` and do NOT touch ANY existing shared files like `mcp_tools.py`, `pyproject.toml`, or `sim_ledger.json`).
2. Create ONLY your exclusively owned files:
   - `crsi_kit/skill_registry.py` (<= 450 lines, 100% Python 3.11+ stdlib)
   - `tests/test_plan12_skill_registry.py` (100% CRSI_HOME-isolated; verify >=3 verified refs gate, isolated unittest gate, SHA-256 tamper fail-closed, read-only lock)
3. Verify with: `python -m unittest tests/test_plan12_skill_registry.py tests/test_py311_compat.py tests/test_hygiene.py -v` and `ruff check crsi_kit/skill_registry.py tests/test_plan12_skill_registry.py`.
4. Commit your branch (`git commit --no-verify -m "feat(plan12): 12.2C stdlib hardened skill registry"`), **push to origin (`git push -u origin plan12/12.2c-skills`)** so GitHub Actions CI validates it across Ubuntu/Windows & Python 3.11–3.13, and report the branch name, CI status, and test summary.
```

### Prompt 3 — Wave 3 (`Phase 12.3` — Merge CI-Green Wave 2 & Wire Everything Together)
**Select Model:** Gemini Neon (`High`) | **Context Budget:** `<= 75K`
```text
Execute Plan 12 — Wave 3 (Phase 12.3 Integration) from `docs/plans/PLAN_12_LCOS_HARNESS_AND_VERIFIED_MEMORY.md`.

1. Verify all 3 Wave 2 branches (`plan12/12.2a-mcp`, `plan12/12.2b-scoring`, `plan12/12.2c-skills`) passed CI, then merge them cleanly inside a `crsi-run worktree start --reuse-verified-head --fast-eval-cmd "python eval_suite/eval.py --fast-only" --eval-cmd "python eval_suite/eval.py" --timeout 300` session.
2. Wire:
   - `pyproject.toml` (`crsi-mcp` entry point),
   - `crsi_kit/setup_wizard.py` (`--install-mcp` safe merge into `~/.gemini/config/mcp_config.json` + global rule refresh),
   - `crsi_kit/loop_runner.py` & `crsi_kit/git_isolation.py` (tiny code-only outcome hook calling `memory_outcome.record_verified_outcome`),
   - `crsi_kit/mcp_tools.py` (live `skill_registry` wiring),
   - `crsi_kit/ui_dashboard.py`, `crsi_kit/live_learning_monitor.py`, `crsi_kit/ui_assets/memory_scores_ui.js`, `crsi_kit/ui_assets/index.html` (Honest Verified Memory Scoreboard with avg, median, unscored count, hardened skills, and `mcp_events_attached`).
3. Add `tests/test_plan12_integration.py`, evaluate via `crsi-run worktree evaluate`, advance `ACTIVE_PLAN.json` to `12.4`, commit code + `sim_ledger.json` + `SIM_LEDGER.md`, **push to `origin/main` (`git push origin main`)**, and verify GitHub Actions CI is green before reporting back.
```

### Prompt 4 — Wave 4 (`Phase 12.4` — Live Workstation Cutover & Final Smoke Test)
**Select Model:** Gemini Neon (`Medium`) | **Context Budget:** `<= 45K`
```text
Execute Plan 12 — Wave 4 (Phase 12.4 Live Cutover & Verification) from `docs/plans/PLAN_12_LCOS_HARNESS_AND_VERIFIED_MEMORY.md`.

1. Run `pip install -e . --no-deps --no-build-isolation` and `crsi-setup --install-mcp`.
2. Verify `~/.gemini/config/mcp_config.json` and `~/.gemini/config/rules/crsi-sim-protocol.md` (`trigger: always_on`).
3. Run the blank-folder smoke test outside `Learning_RSI` confirming: auto-orient via `crsi-mcp` (0 stray files), sparse top-3 retrieval (0 unrelated rejection dumps), new memory `Unscored -> code-only score`, and 1 hardened skill run.
4. Run full gates (`python eval_suite/eval.py`, `ruff check`, `test_py311_compat`, `test_hygiene`, `test_plan8_no_prose_audit`), mark Plan 12 `[x] Done`, commit + **push to `origin/main` (`git push origin main`)**, verify final GitHub Actions CI green (and clean up merged `plan12/*` remote branches), and give me a concise executive Go/No-Go summary for `v1.0.0`.
```
