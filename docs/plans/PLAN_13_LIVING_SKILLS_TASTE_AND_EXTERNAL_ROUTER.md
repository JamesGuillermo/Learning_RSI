# Plan 13 — Living Skills, Persistent User Taste, External Skill Router & E2E Proof

> **Status:** **COMPLETED (`13.1`–`13.4` verified)** — created 2026-12-27 after `/grill-me` alignment. Builds directly on `Learning_RSI` / `crsi-kit` `v1.0.0` (Plans 0–12 complete; `AEGL-6.1` remains cleanly paused on `wip/aegl-6.1`).
> **Core Goal:** Close the exact gaps preventing `crsi-kit` from behaving like a self-improving, cross-window, cross-harness brain: (1) wire `harden_skill()` end-to-end with zero dead code, (2) add a 2-tier living skill lifecycle with algorithmic decay/pruning/fast reactivation, (3) persist compact user taste & analogy patterns across every window and harness, (4) index & route existing external AI agent skills by reference without reinventing or copying them, and (5) enforce E2E reachability, immediate dogfooding, doc sync, CI verification, and copy-paste handoffs on every phase.
> **Hard Constraints:** **100% Python 3.11+ stdlib** (no new pip dependencies; optional `[ml]` hook deferred until `>= 100` real outcome traces), `<= 500` physical lines per **new** module (`eval_suite/eval.py` ratchet), strict legacy line caps, privacy-clean (`tests/test_hygiene.py`), `CRSI_HOME`-hermetic (`RULE-0005`, `RULE-0006`).
> **Mandatory Per-Phase Branch, Push & CI Contract:** Every completed phase executes on a dedicated `plan13/<phase>` branch, pushes (`git push -u origin plan13/<phase>`), verifies GitHub Actions CI (`ubuntu-latest` + `windows-latest` × Python `3.11–3.13`, `optional-ml`, `lint-and-coverage`) is **green**, and merges into `main` only after green CI. Do **not** mix pre-existing unrelated dirty files (`CONVERSATION_LOG.md`, `docs/CRSI_KIDS_GUIDE.md`) into Plan 13 commits.

---

## Master Plan Roadmap (Synced with `ACTIVE_PLAN.json` & `crsi-ui`)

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
| A6 | **Plan AEGL-6** | AEGL | Clean-room Stage B external OSS replication (optional external proof) | Plan 11 | `[ ]` Paused (saved on `wip/aegl-6.1`; deferred until after Plan 13) |
| H2 | **Plan 12** | H2 | LCOS harness auto-activation (`crsi-mcp`), sparse retrieval, code-only memory scoring & hardened skills | Plan 11 | `[x]` Done (`12.1`–`12.4` live-verified) |
| H2 | **Plan 13** | H2 | Living 2-tier skills, persistent user taste, external skill router & E2E proof | Plan 12 | `[x]` Done (`13.1`–`13.4` live-verified) |

---

## 0. Evidence & Research Grounding (No Reinvention)

| Mechanism | Proven Basis / Citation | How Plan 13 Reuses It |
| :--- | :--- | :--- |
| **Executable Skill Library + Verification Gate** | *Voyager* (Wang et al., 2023, [`arXiv:2305.16291`](https://arxiv.org/abs/2305.16291)); *SkillWeaver* (Zheng et al., 2025, [`arXiv:2504.07079`](https://arxiv.org/abs/2504.07079)) | Tier-2 hardened Python skills promoted automatically via existing `crsi_kit/skill_registry.py:harden_skill()` only after isolated `unittest` + SHA-256 lock pass (zero human bottleneck). |
| **Reusable Text Workflow Induction** | *Agent Workflow Memory / AWM* (Wang et al., 2024, [`arXiv:2409.07429`](https://arxiv.org/abs/2409.07429)); *ExpeL* (Zhao et al., 2023, [`arXiv:2308.10144`](https://arxiv.org/abs/2308.10144)) | Tier-1 workflow skills (Markdown/JSON) induced immediately from clustered `Accepted` `SIM-*` entries and paired failure/success heuristics — portable to *any* harness with zero code-exec risk. |
| **Human-Like Activation, Decay & Fast Reactivation** | *ACT-R Base-Level Learning* ($B_i = \ln \sum_{j=1}^n t_j^{-d}$, $d \approx 0.5$); *FSRS* stability/retrievability; *MemoryBank* ([`arXiv:2305.10250`](https://arxiv.org/abs/2305.10250)); *A-MEM* ([`arXiv:2502.12110`](https://arxiv.org/abs/2502.12110)) | Pure stdlib composite score combining ACT-R base-level activation + existing Wilson lower-bound utility (`memory_outcome.py:148`) + BM25 relevance (`memory_index.py`) + contradiction penalty (`rule_store.py:435`). Verified skills **never** hard-delete: unused skills demote to 1-line dormant stubs (keeping abstract gist) and reactivate immediately on hit. |
| **Skill Lifecycle & Maintenance** | *SkillOps* / *Experience Compression Spectrum* (2025–2026 arXiv literature) | Lifecycle states (`active`, `dormant`, `quarantined`, `pruned_noise`) with automatic demotion on verified regression/failure and hard-pruning strictly for unverified/expired noise. |
| **External Skill Ecosystem (Progressive Disclosure)** | [`agentskills.io`](https://github.com/agentskills/agentskills) `SKILL.md` spec; `mattpocock/skills` (`grill-me`); Lauren Tan `pstack` / Dune capability boundaries | Reference-only SQLite FTS5 metadata index (`name`, `description`, `path`/`url`, `triggers`, `tags`). Zero code copying; full instructions loaded only when matched. |

---

## 1. Exact Diagnosis of Current Gaps (Verified Against `v1.0.0`)

1. **Zero hardened skills despite 250 SIM entries (`194 Accepted`, `53 Rejected`):** `harden_skill()` in `crsi_kit/skill_registry.py` has **0 callers** anywhere in `crsi_kit/*.py`. `crsi_skills` MCP tool (`crsi_kit/mcp_tools.py`) only supports `list` and `run`. `compile_candidate = True` only emits a prose hint string (`mcp_tools.py:273`).
2. **No Tier-1 portable workflow skills:** Only rigid Python+unittest skills exist. Cross-harness prompt/workflow patterns get re-typed manually in every window.
3. **No algorithmic lifecycle/decay on skills:** `gist_store.py:compute_gist_strength` has exponential half-life decay and `rule_store.py:compute_rule_salience` has contradiction penalties, but skills have neither activation decay, dormant stub compression, nor fast reactivation.
4. **No persistent user taste/analogy slot:** `profiles.json` only holds cloud sync IDs. `"preference"` is just a query-filtered gist kind, so unqueried style preferences (short, direct, analogy-friendly, proof + handoff expected) vanish in new windows. `crsi_orient` also drops `environment_notes` from `status.py`.
5. **No external skill router:** Existing installed/plugin/community skills (`grill-me`, `browser`, `pstack`/Dune patterns, etc.) are not indexed for sparse lookup inside `crsi_orient` / `crsi_retrieve`.
6. **No E2E reachability gate:** Unit tests passed on `skill_registry.py` even though nothing in CLI, MCP, or `crsi-run` ever called `harden_skill()`.

---

## 2. Anti-Bloat & Line-Cap Guardrails (MUST Respect)

Checked directly against `eval_suite/eval.py` (`DEFAULT_NEW_MODULE_LINE_CAP = 500`):

| Module | Current Physical Lines | Cap | Headroom | Rule for Plan 13 |
| :--- | :---: | :---: | :---: | :--- |
| `crsi_kit/gist_store.py` | 1301 | 1301 | **0** | **DO NOT grow.** Import/reuse read-only. |
| `crsi_kit/memory_index.py` | 2058 | 2058 | **0** | **DO NOT grow.** Import/reuse read-only. |
| `crsi_kit/rule_store.py` | 1612 | 1612 | **0** | **DO NOT grow.** Import/reuse read-only. |
| `crsi_kit/sim_store.py` | 1277 | 1278 | **1** | **DO NOT edit.** Use new helper modules. |
| `crsi_kit/status.py` | 1426 | 1429 | **3** | Delegate via `<= 2`-line call or keep taste in `mcp_tools.py`/`user_taste.py`. |
| `crsi_kit/init_project.py` | 807 | 811 | **4** | Tiny template tweak only (`<= 4` lines net). |
| `crsi_kit/ui_server.py` | 800 | 804 | **4** | Keep UI logic in `ui_dashboard.py`/new helper. |
| `crsi_kit/loop_runner.py` | 1924 | 2493 | **569** | Safe for thin post-`evaluate` delegation hook. |
| `crsi_kit/skill_registry.py` | 436 | 500 | **64** | Keep `<= 500`; put new logic in `skill_lifecycle.py` / `skill_compiler.py`. |
| `crsi_kit/mcp_tools.py` | 443 | 500 | **57** | Keep `<= 500`; delegate handlers to `crsi_kit/mcp_skill_ops.py` *(new)*. |
| `crsi_kit/sim_cli.py` / `sim_cli_parser.py` | 368 / 348 | 500 | **132 / 152** | Delegate `skill`/`taste`/`handoff` subcommands to `crsi_kit/skill_cli.py` *(new)*. |
| `crsi_kit/ui_dashboard.py` | 491 | 500 | **9** | Keep delta tiny; place payload builder in `crsi_kit/skill_dashboard.py` *(new)*. |
| **Any new `crsi_kit/*.py` module** | — | **500** | — | Strict `<= 500` physical lines. |

---

## 3. Mandatory Per-Phase Agent Operating Contract

Every executing agent in every window **MUST** follow these 9 rules automatically (do not wait for the user to repeat them):

1. **Orient first:** Run `crsi_orient` + `crsi_retrieve` (or `crsi-status --query "<phase>" --context-budget 800`) + `crsi-sim advise --target <files> --rationale "<plan>"` before editing. Never start work over a pending snapshot/worktree.
2. **Respect user taste:** Be direct, concise, no fluff, honest about gaps, prefer analogies only when they clarify decisions, never claim "automatic" without proving end-to-end callability.
3. **Route code edits via `crsi-run`:** Use `crsi-run snapshot` (1–2 existing files) or `crsi-run worktree start --reuse-verified-head` (new / 3+ files; parallel tracks use `--session <name> --owned-paths <paths>`). Run `--fast-eval-cmd "python eval_suite/eval.py --fast-only" --eval-cmd "python eval_suite/eval.py"`. Commit `sim_ledger.json` + `SIM_LEDGER.md` with changes.
4. **Leave unrelated dirty files alone:** Never stage or revert pre-existing `CONVERSATION_LOG.md` or `docs/CRSI_KIDS_GUIDE.md` unless explicitly requested.
5. **Cumulative Self-Hosting / Dogfooding (Mandatory Chain):** Each phase **MUST actively use** every feature built in prior phases while executing its own work — never wait for Wave 4 (see Section 4.1 Cumulative Dogfood Chain).
6. **Sync docs & UI with code:** Every phase updates affected docs (`docs/`, `README.md`, `AGENTS.md`, visual guide data) and advances `docs/plans/ACTIVE_PLAN.json` via `crsi-sim plan set`. Wave 3/4 must keep `crsi-ui` live-synced with zero stale panels.
7. **Branch + Push + Green CI gate:** Push `plan13/<phase>` to `origin`, confirm all GitHub Actions CI jobs pass (`ubuntu-latest` + `windows-latest` × Python `3.11–3.13`, `optional-ml`, `lint-and-coverage`), and merge to `main` only when green. If CI fails, diagnose, fix via `crsi-run`, push, and re-verify.
8. **Mandatory Proof + Verification Guide + Handoff Prompt:** Never just say "done." End every phase reply with:
   - **Proof block:** exact commit SHA, branch/PR, CI run link + pass summary, key command outputs (`eval.py`, reachability test, dogfood artifact paths).
   - **Step-by-step verify guide:** 3–5 copy-paste commands the user can run in `< 30s` to verify it themselves.
   - **Handoff prompt:** compact copy-paste prompt for the next phase window (saved via `crsi-sim handoff` once Phase `13.3` lands; plain Markdown block in earlier phases).
9. **Memory hygiene:** Record substantive turn via `crsi-sim convo add` / `crsi_log_turn` and distill 1–2 abstract gists (`<= 400` chars, no raw paths/transcripts) via `crsi-sim gist add` before ending the session.

---

## 4. Phased Execution Graph (4 Waves, Parallel Wave 2)

```mermaid
flowchart LR
    P131["Wave 1 (Seq)<br/>13.1 CI Trigger + Taste Store +<br/>Reachability Gate Scaffold"] --> P132A["Wave 2A (Parallel)<br/>13.2A Algorithmic Skill<br/>Activation & Lifecycle"]
    P131 --> P132B["Wave 2B (Parallel)<br/>13.2B 2-Tier Skill Compiler<br/>(AWM + Hardened Python)"]
    P131 --> P132C["Wave 2C (Parallel)<br/>13.2C Reference-Only<br/>External Skill Router"]
    P132A --> P133["Wave 3 (Seq)<br/>13.3 Wire CLI, MCP, crsi-run Hook,<br/>crsi-ui, Handoff & Global Rule"]
    P132B --> P133
    P132C --> P133
    P133 --> P134["Wave 4 (Seq)<br/>13.4 Live Dogfood Cutover,<br/>Real Skill Creation, Docs & Proof"]
```

**Why Wave 2 runs safely in parallel:** Each Wave 2 track owns exclusive new files (`<= 500L`) and does not edit shared legacy files.

### 4.1 Cumulative Dogfood Chain (Task N Feeds Task N+1 Automatically)

| Executing Phase | MUST Actively Use Features Built In Earlier Phases (Zero Deferral) |
| :--- | :--- |
| **Wave 1 (`13.1`)** | Uses existing `crsi_orient`, `crsi-run`, `crsi-sim plan set`, and `test_hygiene.py`. Seeds `$CRSI_HOME/.crsi/user_taste.json` before ending `13.1`. |
| **Wave 2 (`13.2A` / `13.2B` / `13.2C`)** | **MUST** load & follow `user_taste` from `13.1` (`python -c "from crsi_kit.user_taste import load_user_taste, format_taste_for_orient; ..."`) and run `tests/test_plan13_reachability.py` from `13.1` before finishing. |
| **Wave 3 (`13.3`)** | **MUST** use `13.1` `user_taste` + `13.2A` `skill_lifecycle` + `13.2B` `skill_compiler` + `13.2C` `external_skills` directly while wiring CLI/MCP/`loop_runner`/UI (e.g., query `external_skills` before adding any helper pattern; run `skill_compiler.build_compile_queue()` on `Learning_RSI` to smoke-test wiring). |
| **Wave 4 (`13.4`)** | **MUST** execute end-to-end using **all** wired `13.3` interfaces: `crsi_orient` (taste + env notes + hints), `crsi-sim skill` / `crsi_skills` (Tier-1 + Tier-2 live creation + run), `crsi-sim skill external`, `crsi-sim skill lifecycle`, `crsi-ui` live inspection, and `crsi-sim handoff save` for the final prompt. |

## 5. Detailed Phase Specifications & File Ownership

### Wave 1 — Phase `13.1`: CI Branch Trigger, Persistent User Taste Store & Reachability Gate Scaffold (Sequential)
- **Branch:** `plan13/13.1-taste-and-ci`
- **Target Budget:** Compact single-agent phase (`<= 60K` tokens).
- **Files Owned:**
  - `.github/workflows/ci.yml` — add `"plan13/**"` to `on.push.branches`.
  - `crsi_kit/user_taste.py` *(new, `<= 320L`)*:
    - Storage: global `$CRSI_HOME/.crsi/user_taste.json` + optional local override `<project>/.crsi_local/user_taste.json` (merge semantics: project keys override global keys).
    - Strict schema v1: `response_style` (list/str), `verification_rules` (list), `analogy_preferences` (str), `handoff_contract` (bool/str), `skill_reuse_first` (bool), `updated_at`.
    - Hard `<= 200`-token compact formatter (`format_taste_for_orient()`) with deterministic truncation & `sanitize_text()` privacy guard (no secrets/paths).
    - Safe defaults seeded via `default_user_taste()` (direct/short, no fluff, flag unwired gaps honestly, always emit proof + step-by-step verify + copy-paste handoff, reuse existing skills before inventing, support concise structural analogies).
    - Public API: `resolve_taste_paths`, `load_user_taste`, `save_user_taste`, `update_user_taste`, `reset_user_taste`, `format_taste_for_orient`.
  - `tests/test_plan13_user_taste.py` *(new)* — schema validation, global+project override merge, `<= 200`-token hard cap, sanitizer rejection, `CRSI_HOME` isolation.
  - `tests/test_plan13_reachability.py` *(new, scaffolded as Wave 1 check + strict assertions enabled per wave)* — AST + import reachability scanner verifying every module tagged in the Plan-13 contract has active production callers (zero dead modules). Uses `skipUnless`/phase manifest flags for Wave 2/3 targets until Wave 3 lands, then flips to **hard fail** in Phase `13.3` & `13.4`.
- **Docs Updated:** `docs/plans/ACTIVE_PLAN.json` -> `13.2` (`in_progress` when Wave 2 launches).
- **Done Criteria:** Local `eval.py` green, `test_py311_compat` green, `test_hygiene` green, pushed to `origin/plan13/13.1-taste-and-ci`, GitHub Actions CI green across full matrix, merged to `main`, proof + verify steps + Wave 2 parallel handoff prompts emitted.

---

### Wave 2 — Three Parallel Tracks (Zero Shared File Edits!)

Run `13.2A`, `13.2B`, and `13.2C` simultaneously in separate windows/branches (branched from merged `13.1` `main`). Each track owns **100% exclusive new files `<= 500L`**.

#### Track `13.2A` — Algorithmic Skill Activation, Decay & Reactivation (`plan13/13.2a-lifecycle`)
- **Files Owned:**
  - `crsi_kit/skill_lifecycle.py` *(new, `<= 450L`)*:
    - Pure Python 3.11+ stdlib scoring engine (zero external deps):
      - **ACT-R base-level activation:** $B_i = \ln\!\left(\sum_{j=1}^n \max(t_j, \varepsilon)^{-d}\right)$ with configurable decay $d = 0.5$ (clamped against extreme/future/malformed timestamps; never `NaN`/`inf`).
      - **FSRS-inspired retrievability/stability summary:** tracks `stability_days`, `access_timestamps` (bounded ring buffer, e.g. last 32 accesses so files never bloat), `last_activated_at`.
      - **Composite score (`0.0–100.0`):** transparent weighted blend of normalized `activation`, verified `wilson_lower_bound_score` (reused from `crsi_kit/memory_outcome.py`, neutral prior when unscored), BM25/token `query_relevance`, and contradiction/failure penalty (`1 / (1 + 0.65 * regressions)` matching `rule_store.py`).
    - **Lifecycle state machine:**
      - `active` — eligible for top-`k` retrieval and execution.
      - `dormant` — demoted when activation drops below threshold after inactivity; keeps compact **1-line stub + linked abstract gist ID** (`<= 160` chars). **Verified skills are NEVER hard-deleted.**
      - `reactivated` (transitions back to `active`) — triggered automatically when a dormant stub matches a query or succeeds on re-run, restoring full skill payload immediately while recording the reactivation timestamp (the "16-year bike" effect).
      - `quarantined` — triggered automatically on verified regression or SHA-256 tamper failure.
      - `pruned_noise` — eligible for automatic cleanup **strictly** for unverified, unreferenced, expired drafts (`verified == False` and zero `Accepted` refs).
    - **Future `[ml]` extension point:** `rank_skills_optional_ml()` stub that checks `crsi_kit.ml_advisor.sklearn_available()` and returns `None` (falling back to deterministic stdlib ranking) unless `>= 100` verified outcome records exist.
    - Store: `$CRSI_HOME/.crsi/skill_lifecycle.json` (global) / `.crsi_local/skill_lifecycle.json` (project), written atomically under `file_lock`.
  - `tests/test_plan13_skill_lifecycle.py` *(new)* — ACT-R math bounds, timestamp robustness, `active -> dormant -> reactivated` round-trip, verified-skill non-deletion guarantee, unverified noise pruning, quarantine on regression, `CRSI_HOME` isolation.
- **Done Criteria:** Local `eval.py` + `ruff` + `test_py311_compat` green, pushed to `origin/plan13/13.2a-lifecycle`, CI green.

#### Track `13.2B` — Two-Tier Skill Compiler (`plan13/13.2b-compiler`)
- **Files Owned:**
  - `crsi_kit/skill_compiler.py` *(new, `<= 450L`)*:
    - **Tier 1 — Portable Workflow Skills (AWM/ExpeL-style, Markdown + JSON manifest):**
      - Storage: `<project>/crsi_skills/workflows/` (or `$CRSI_HOME/.crsi/skills/workflows/` for global).
      - Schema: `skill_id`, `tier: "workflow"`, `summary`, `when_to_use`, `steps[]` (bounded), `avoid[]` (extracted from paired `Rejected` entries sharing the same `problem_id` / concept), `source_sim_ids[]`, `gist_refs[]`, `verified_count`, `sha256`.
      - `detect_workflow_candidates()` clusters `sim_ledger.json` `Accepted` entries (and matching `Rejected` contrast entries) + `gists.jsonl` without full-context dumping; auto-promotes verified recurring patterns (`>= 2` distinct `Accepted` refs or `>= 1` `Accepted` + `>= 1` paired `Rejected` pitfall) **immediately with zero human approval**.
    - **Tier 2 — Hardened Procedural Skills (Voyager/SkillWeaver-style, Python + unittest):**
      - `build_compile_queue()` reads `memory_outcome.build_memory_scoreboard()` (`compile_candidates`) AND `Accepted` `SIM-*` clusters (`>= 3` refs) and emits structured `skill_compile_needed` queue items persisted to `.crsi_local/skill_compile_queue.json`.
      - `compile_hardened_skill()` wraps **existing** `crsi_kit.skill_registry.harden_skill()` — runs isolated `unittest` + SHA-256 read-only lock, auto-registers on pass, marks queue item `promoted`, logs failure diagnostics & marks `failed` (never silent!) on test failure. Zero human approval bottleneck.
      - `render_skill_scaffold()` generates a deterministic starter template (`code` + `test_code`) from a queue item so agents can fill or refine the exact verified helper quickly.
      - `auto_compile_deterministic_helpers()` safely auto-compiles deterministic, read-only stdlib checker/helper patterns directly from verified specs (used for Wave 4 dogfooding with real `Learning_RSI` history).
  - `tests/test_plan13_skill_compiler.py` *(new)* — Tier-1 workflow induction from paired `Accepted`/`Rejected` ledger fixtures, queue generation from `compile_candidates`, end-to-end call into real `harden_skill()` (both pass -> registered read-only + fail -> rejected cleanly), `CRSI_HOME` isolation.
- **Done Criteria:** Local `eval.py` + `ruff` + `test_py311_compat` green, pushed to `origin/plan13/13.2b-compiler`, CI green.

#### Track `13.2C` — Reference-Only External Skill Router (`plan13/13.2c-external-router`)
- **Files Owned:**
  - `crsi_kit/external_skills.py` *(new, `<= 450L`)*:
    - **Zero-copy progressive disclosure (`agentskills.io` `SKILL.md` spec):** parses YAML frontmatter (`name`, `description`) **only** — never dumps full `SKILL.md` bodies into index or `crsi_orient`.
    - **Auto-discovery roots (read-only, graceful on missing dirs, no hardcoded personal paths):**
      - `<project>/.agents/skills/`
      - `$HOME/.gemini/config/skills/`
      - `$HOME/.gemini/config/plugins/*/skills/`
      - Optional env override `CRSI_EXTERNAL_SKILL_ROOTS` (path-separated list for other harnesses like Claude Code, Cursor, Codex, etc.).
    - **Optional curated external reference registry:** `$CRSI_HOME/.crsi/external_skills_registry.json` (plus bundled stdlib seed metadata template — zero copied third-party code!) referencing proven external patterns by URL/id + trigger tags (e.g., `mattpocock/skills` `grill-me`, `browser`, Lauren Tan `pstack` / Dune architectural boundaries, `agentskills/agentskills`).
    - **Sparse SQLite FTS5/token index:** stored in `$CRSI_HOME/.crsi/external_skills.db` (rebuilt incrementally via mtime/size check; pure-Python fallback if FTS5 unavailable). `search_external_skills(query, k=3)` returns compact pointers `{id, name, source, location, score, one_line_desc}` — never scans full bodies.
    - Respects privacy hygiene: never records personal usernames or secrets in repo files.
  - `tests/test_plan13_external_skills.py` *(new)* — frontmatter-only parsing (ignores body tokens), multi-root discovery with temp dirs, incremental cache refresh, sparse top-`k` ranking, external registry reference CRUD, zero-copy verification, `CRSI_HOME` isolation.
- **Done Criteria:** Local `eval.py` + `ruff` + `test_py311_compat` green, pushed to `origin/plan13/13.2c-external-router`, CI green.

---

### Wave 3 — Phase `13.3`: Full End-to-End Wiring, Handoff Engine, UI & Global Rules (Sequential)
- **Branch:** `plan13/13.3-wiring` (created after Wave 2 tracks `13.2A`, `13.2B`, `13.2C` are all CI-green and merged into `main`).
- **Files Owned:**
  - `crsi_kit/handoff.py` *(new, `<= 250L`)* — `build_handoff_bundle()`, `save_handoff_state()` (`.crsi_local/handoff.json`), `render_handoff_prompt()` (compact copy-paste prompt embedding active plan/phase, verified proof summary, branch/CI state, user taste summary, and exact first commands for the next window; never writes stray files in blank workspaces).
  - `crsi_kit/skill_cli.py` *(new, `<= 350L`)* — CLI subcommand handlers for:
    - `crsi-sim taste {show,set,reset}`
    - `crsi-sim skill {list,queue,compile,harden,lifecycle,run,external}` (supporting `--tier workflow|hardened|all`, `--json`, `--query`, `--scope`)
    - `crsi-sim handoff {show,save,prompt}`
  - `crsi_kit/mcp_skill_ops.py` *(new, `<= 320L`)* — extracted handlers for `crsi_skills` actions (`list`, `run`, `propose`, `harden`, `lifecycle`, `external`) + `build_orient_plan13_extras()` (`user_taste`, `environment_notes`, `workflow_skills`, `external_skill_hints`, `skill_compile_needed`). Keeps `mcp_tools.py` well under `500L`!
  - `crsi_kit/skill_dashboard.py` *(new, `<= 300L`)* — builds live read-only payload for `crsi-ui`:
    - Summary cards: Tier-1 workflow count, Tier-2 hardened count, `active` / `dormant` / `quarantined` / `pruned_noise` counts, compile queue count, external router indexed count, compact `user_taste` badges.
    - Full filterable **Skills List** (`all | workflow | hardened | active | dormant | quarantined | external`): per-row `skill_id`, `tier`, `status`, `activation` (ACT-R $B_i$), `wilson_score`, `last_activated_at`, `regressions`, `source_sim_ids`, and plain-English **`why_state` explanation** (why active / why demoted to dormant stub / why queued / why quarantined).
    - **Compile Queue** table (`skill_compile_needed` items + failure reason if last attempt failed) and **External Skill Pointers** list (metadata-only, source path/URL, zero body dumps).
    - **User Taste** compact read-only panel showing active global vs. local-override keys.
  - `crsi_kit/sim_cli_parser.py` & `crsi_kit/sim_cli.py` — thin registration/dispatch delegating to `skill_cli.py` (keep both `<= 500L`).
  - `crsi_kit/mcp_tools.py` — thin delegation to `mcp_skill_ops.py` (keep `<= 500L`). `crsi_orient` now **always** includes compact `user_taste` (`<= 200` tokens) and forwards `environment_notes` when present (fixes Plan 12 gap!), plus sparse top-`k` Tier-1 workflow skills, external skill hints, and `skill_compile_needed`.
  - `crsi_kit/loop_runner.py` — thin post-`evaluate` hook (when verdict is `Accepted` or `Rejected` in a real project):
    1. Updates `skill_lifecycle` activation/outcome record for any retrieved skills.
    2. Runs `detect_workflow_candidates()` & updates Tier-1 workflow skills automatically.
    3. Checks `build_compile_queue()` and emits structured `.crsi_events.jsonl` event `"skill_compile_needed"` + concise `next_actions` entry whenever new `compile_candidate` items appear (no silent prose-only dead end!).
  - `crsi_kit/init_project.py` *(net `<= 4` lines! Stay `<= 811L`)* + `crsi_kit/setup_wizard.py` — update global `crsi-sim-protocol.md` template to instruct *any* window to: respect `user_taste` returned by `crsi_orient`, check `external_skill_hints` before inventing workflows, auto-run/promote eligible skills, sync docs, push+verify CI, and emit proof + step-by-step verify + copy-paste handoff prompt.
  - `crsi_kit/ui_dashboard.py` *(tiny delta, stay `<= 500L`)* + `crsi_kit/ui_assets/skills_panel.js` *(new, clean modular UI panel wired into `index.html` / `live_monitor_ui.js`)* — renders the interactive Skills List, Tier/State filter pills, Compile Queue, External Router pointers, User Taste panel, and `why_state` explanations live in `crsi-ui`.
  - `tests/test_plan13_reachability.py` — **FLIP TO HARD FAIL** (asserts every Plan-13 function including `harden_skill`, `compile_workflow_skill`, `compile_hardened_skill`, `evaluate_skill_lifecycle`, `load_user_taste`, `search_external_skills`, `build_handoff_bundle`, `build_skill_dashboard_payload` has active production callers in CLI, MCP, UI, and/or `loop_runner.py`).
  - `tests/test_plan13_integration.py` *(new)* — end-to-end test in temp `CRSI_HOME` + temp project: blank workspace stays zero-stray; initialized workspace returns `user_taste` + `environment_notes` in `crsi_orient`; `crsi-run evaluate` fires post-eval hook, creates Tier-1 workflow skill, queues Tier-2 compile item, hardens via `crsi_skills(action="harden")`, runs via `crsi_skills(action="run")`, decays -> dormant stub -> reactivates cleanly, queries external router, serves the full `crsi-ui` skills dashboard payload (filters + `why_state`), and saves handoff prompt.
- **Done Criteria:** All unit + integration + **hard-fail reachability** tests green, `eval.py` green, `ruff` + `test_py311_compat` + `test_hygiene` green, pushed to `origin/plan13/13.3-wiring`, CI green across full matrix, merged to `main`.

---

### Wave 4 — Phase `13.4`: Live Self-Hosting Dogfooding, Real Skill Creation, Docs & Cutover (Sequential)
- **Branch:** `plan13/13.4-dogfood-and-docs`
- **Mandatory Real-World Proof on `Learning_RSI` Itself (Zero Mocks):**
  1. Refresh global Antigravity setup via `crsi-setup --install-antigravity` and confirm `~/.gemini/config/rules/crsi-sim-protocol.md` + `crsi-mcp` reflect Plan 13.
  2. Seed `$CRSI_HOME/.crsi/user_taste.json` via `crsi-sim taste set` / default bootstrap; confirm `crsi_orient` returns compact `user_taste` (`<= 200` tokens) in **both** `Learning_RSI` and an outside blank folder (zero stray files).
  3. Run `crsi-sim skill queue` on `Learning_RSI`'s real `sim_ledger.json` (`250` entries) and `gists.jsonl`.
  4. **Auto-create and verify:**
     - `>= 1` real **Tier-1 workflow skill** in `crsi_skills/workflows/` distilled from `Learning_RSI`'s actual repeated `Accepted`/`Rejected` pairs (e.g., Windows file lock retry or Python 3.11/CRSI_HOME CI parity workflow).
     - `>= 1` real **Tier-2 hardened Python skill** in `crsi_skills/` compiled through `crsi-sim skill harden` / `crsi_skills(action="harden")` (isolated `unittest` pass + SHA-256 read-only lock) and executed live via `crsi_skills(action="run")`.
  5. Run `crsi-sim skill external --query "grill interview"` and `--query "browser"` — confirm reference-only pointers returned with zero copied code.
  6. Run live lifecycle check (`crsi-sim skill lifecycle`) and verify decay/dormant -> fast reactivation test passes in isolated temp `CRSI_HOME`.
  7. **Mandatory Documentation & Visual Guide Sync:**
     - Update `README.md` (Plan 13 capabilities: Living 2-Tier Skills, User Taste, External Skill Router, Handoff, CLI/MCP commands).
     - Update `AGENTS.md` (concise pointers to `crsi-sim skill`, `crsi-sim taste`, `crsi-sim handoff`).
     - Update relevant guides under `docs/` (check existing filenames first; do not create redundant duplicates) and `crsi_kit/ui_assets/visual_guide_manual_extra.js` if applicable.
     - Verify `crsi-ui` renders the new skill/lifecycle/taste summary cleanly with zero console errors.
  8. **Final CI & Closure:**
     - Run `python eval_suite/eval.py`, `python -m unittest discover -s tests -v`, `ruff check crsi_kit eval_suite tests examples`, `python examples/readiness_sim/run_readiness_sim.py`.
     - Update `docs/plans/ACTIVE_PLAN.json` to `13.4` (`completed`).
     - Commit (`sim_ledger.json`, `SIM_LEDGER.md`, real `crsi_skills/` artifacts, docs), push `origin/plan13/13.4-dogfood-and-docs`, verify GitHub Actions CI green on **every** matrix job, merge to `main`, push `main`, verify `main` CI green.
     - Run `crsi-sim handoff save` & emit final **Proof Bundle + Step-by-Step User Verification Guide + Next-Window Prompt**.

---

## 6. Verification Checklist (Human Can Run in `< 60s` After Completion)

```powershell
# 1. Confirm real skills exist (Tier-1 workflow + Tier-2 hardened Python)
crsi-sim skill list --tier all
crsi-sim skill lifecycle

# 2. Confirm persistent taste (compact, <= 200 tokens)
crsi-sim taste show

# 3. Confirm external skill router (reference-only, zero copied code)
crsi-sim skill external --query "grill"

# 4. Confirm zero dead "auto" code (reachability gate)
python -m unittest tests/test_plan13_reachability.py tests/test_plan13_integration.py -v

# 5. Confirm full self-evaluator & privacy hygiene
python eval_suite/eval.py
```

---

## 7. Explicitly Out of Scope (Keep Resources Lean)

- Local LLM daemon (Ollama / `llama.cpp`) — preserves 100% Python 3.11+ stdlib zero-dep boundary.
- Mandatory scikit-learn / deep ML bandit ranking in base install — wait until `>= 100` real verified skill outcome records exist; only a clean opt-in hook stub (`rank_skills_optional_ml()`) is added in `13.2A`.
- Hard-deleting verified procedural skills — forbidden by design (dormant 1-line stub + gist preserves fast reactivation).
- Auto-spawning new IDE windows without user opt-in — default handoff saves `.crsi_local/handoff.json` and emits a copy-paste prompt.
- `AEGL-6.1` Stage B external replication — stays paused on `wip/aegl-6.1`.
