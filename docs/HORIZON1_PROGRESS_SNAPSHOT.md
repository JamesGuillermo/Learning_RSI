# `v1.0.0` Release Status & Historical Horizon-1 Audit Trail

> **`v1.0.0` Release Status (`2026-12-25` — Ready for Official `v1.0.0` Tag):**
> - **Plans 0–12 + AEGL Phases 0–5: `[x]` Complete.** Plan 12 delivered global `always_on` sparse orientation (`crsi-mcp` JSON-RPC 2.0 stdio server), zero-stray-file blank workspace orientation, SHA-256 hash-chained code-only Verified Memory Scoreboard (Wilson lower-bound `0–100`), read-only SHA-256 Hardened Procedural Skills, and live cutover verification (`SIM-0231`–`SIM-0235`).
> - **`v1.0.0` Polish Complete:** Built-in **Visual Guide** tab + inline `?` plain-English explainers + privacy-safe header toggle inside `crsi-ui`, permanent `crsi-mcp` self-dogfooding in `AGENTS.md` (with `Learning_RSI`'s own Verified Memory Scoreboard live and populated), and 80/20 public documentation cleanup (`README.md` + `docs/TECHNICAL_REFERENCE.md`).
> - **Honest Open Items (Non-Blocking for `v1.0.0`):** Optional **AEGL-6.1 Stage B** (expanded live benchmark track) is intentionally paused on branch `wip/aegl-6.1`; Plan `10.4` retains `human_scoring_status = "pending"` alongside `120/120` dual-auditor `independent_agent_qa`; Plan `11.4` keeps `2/8` genuine human sessions strictly separate from `8/8` automated paired agent trials.
> - **Historical Provenance:** Sections 1–6 below preserve the original Horizon-1 (`2026-12-20`) checkpoint, `ADR 0005` drift reconciliation, and `Plan 11.6 GO` sign-off verbatim.

---

# Horizon-1 Progress Snapshot (`2026-12-20`)

> **Status:** Horizon-1 engineering & CI verification are **complete (`8/8` GitHub Actions green on run [`50567972536`](https://github.com/JamesGuillermo/Learning_RSI/actions/runs/50567972536), commit `38e09c8`)** — `204` SIM entries, `478` unit tests, `0` ruff lint errors, `100%` Python 3.11+ stdlib zero-dependency core. Only human gates (`10.4` blind audit scoring, optional remaining `11.4` sessions, and `11.6` Go/No-Go) remain before tagging `v1.0.0` and unlocking Plan 12.

---

## 1. Executive Summary (Feynman Plain English)

Over Horizon-1, `crsi-kit` evolved from a single-project prototype (`v0.9.2.1`, commit `6d9c898`, archived at branch `archive/v0.9.2.1-pre-horizon1` and tag `v0.9.2.1`) into a **complete, auditable, local-first Cognitive Hub** for AI coding agents:

1. **Strict Safety & Verification (Plans 0–3):** Built a fail-closed evaluator JSON contract (`crsi.eval.v1`), OS-honest execution boundaries (`host-argv` / `--trusted-exec` / Linux `bwrap` sandbox), HMAC-authenticated out-of-workspace session recovery, SHA-256 anti-tamper guards, and multi-project locking.
2. **Structured Cognitive Memory (Plans 4, 7, 8):** Implemented the CoALA 4×3 memory authority firewall (separating Episodes, Procedural Rules with Exceptions, Fuzzy-Trace Gists, and private Layer C Conversation Logs), relevance-ranked repo context (`/how` map + zero-token AST Architecture Map), and `/no-prose` instruction pruning.
3. **Honest Measurement & Benchmarks (Plans 5, 6, 10):** Built the Passive Control Observer (`arm_a_control` vs `arm_b_fts5` vs `arm_c_full_crsi`), claim-indexed learning/efficiency metrics (keeping unknown telemetry honestly `null`), and frozen OOD transfer + independent replication suites.
4. **Clean Modular Architecture (Plan 9):** Decomposed legacy monoliths (`loop_runner.py` and friends) into cohesive modules under strict `module_size_ratchet` caps without breaking backward-compatible imports.
5. **Local Web Studio & Supply-Chain Hardening (Plan 11 + Side-Quests `11.4b-1..3b`):** Built the Executive Proof UI, Human Approval Queue, Live Learning Monitor, Feynman plain-English UX across the whole Studio, hardened `.github/workflows/ci.yml` (pinned 40-char commit SHAs, least-privilege `contents: read`, timeouts), fixed wheel `LICENSE` + PEP 427 `RECORD` bundling, and resolved all **151/151** `ruff` lint errors (`SIM-0199`).

---

## 2. Complete Plan-by-Plan Status Table

| Plan | Horizon | Plain-English Goal | Status | Key Evidence / Notes |
| :--- | :---: | :--- | :---: | :--- |
| **Plan 0** | H1 | Baseline capture, frozen-dir quarantine & ADRs | `[x]` Complete | `docs/adr/0001..0004` ratified |
| **Plan 1** | H1 | Fail-closed `crsi.eval.v1` JSON evaluator contract | `[x]` Complete | Strict finite-score parser + legacy flag |
| **Plan 2** | H1 | OS-honest execution boundary (`host-argv`/`--trusted-exec`/`bwrap`) | `[x]` Complete | `docs/EXECUTION_THREAT_MODEL.md` + `sandbox_adapter.py` |
| **Side-Quest 2.5** | H1 | Zero-token AST Architecture & Dependency Map in `crsi-ui` | `[x]` Complete | `crsi_kit/arch_graph.py` (`< 300` lines, stdlib-only) |
| **Plan 3** | H1 | Crash-point recovery, SHA-256 integrity & project locking | `[x]` Complete | `recovery_manager.py`, `controller_store.py`, `session_lock.py` |
| **Plan 4** | H1 | CoALA 4×3 memory provenance, firewall & corruption guards | `[x]` Complete | `promotion_firewall.py` + `docs/COGNITIVE_MEMORY_ARCHITECTURE.md` |
| **Plan 5** | H1 | Passive control observer & matched paired sessions | `[x]` Complete | `control_observer.py` (`arm_a`/`arm_b`/`arm_c`) |
| **Plan 6** | H1 | Claim-indexed compute efficiency & honest learning metrics | `[x]` Complete | `statistical_summary.py`, `null` telemetry preserved |
| **Plan 7** | H1 | Relevance-ranked repo context & `/how` dependency map | `[x]` Complete | Deterministic AST + BM25 ranking |
| **Plan 8** | H1 | Deterministic ops & `/no-prose` instruction pruning | `[x]` Complete | Enforced by `tests/test_plan8_no_prose_audit.py` |
| **Plan 9** | H1 | Responsibility-driven decomposition of core monoliths | `[x]` Complete | Extracted `evaluator_contract`, `gate_persistence`, `loop_cli`, `recovery_manager` |
| **Plan 10** | H1 | OOD transfer, independent replication & blind human audit | `[~]` Partial | `10.1`–`10.3`, `10.5` Complete; **`10.4` blind human scoring pending** |
| **Plan 11 (`11.1`–`11.3`)** | H1 | Proof UI, scorecard export, security & a11y audit | `[x]` Complete | `SIM-0183`..`SIM-0187` |
| **Plan 11 (`11.4`)** | H1 | Counterbalanced paired human trial | `[~]` Partial | `2/8` genuine human sessions logged on `T02` (`SIM-0188`, `SIM-0191`) |
| **Side-Quests `11.4b-1..3b`** | H1 | Honest Live Learning Monitor + Whole-Studio Feynman UX pass | `[x]` Complete | `SIM-0192`, `SIM-0193`, `SIM-0196`, `SIM-0197` |
| **Plan 11 (`11.5` + `11.5b`)** | H1 | CI, license, supply-chain audit, ruff cleanup & remote CI push | `[x]` Complete | `151/151` ruff (`SIM-0199`), Linux `bwrap` + `CRSI_HOME` isolation (`SIM-0200`, `SIM-0201`), Python 3.11 PEP 701 fix + static guard + `RULE-0005`/`0006` (`SIM-0202`, `SIM-0203`), `AGENTS.md` byte budget (`SIM-0204`); **remote CI `8/8` green** (run `50567972536`, `38e09c8`) |
| **Plan 11 (`11.6`)** | H1 | Horizon-1 Go/No-Go Gate (pre-`v1.0.0` tag) | `[ ]` Next (Human Gate) | Waits for `10.4` blind scoring & explicit human Go/No-Go decision |
| **Plan 12** | H2 | Multi-project LCOS control plane, MCP hub, local LLM, gated vectors | `[ ]` Locked | Strictly locked until Plan `11.6` `GO` |

---

## 3. Exact Verification State Today (`2026-12-20`)

- **Local Self-Eval (`python eval_suite/eval.py`):** **5/5 PASS (`score=1.000`)** across all 84 test modules (`478` unit tests), `py_compile`, `module_size_ratchet`, `privacy_hygiene`, and `readiness_sim`.
- **Local Ruff Lint (`ruff check crsi_kit eval_suite tests examples`):** **0 errors (`All checks passed!`)**.
- **Harness Eval (`python -m crsi_kit.harness_eval --project-dir .`):** **6/6 PASS (`score=1.000`)**.
- **Git Archive Safety:** Previous `origin/main` (`6d9c898`, `v0.9.2.1`) is preserved on remote branch `archive/v0.9.2.1-pre-horizon1` and tag `v0.9.2.1`.
- **Remote GitHub Actions CI (`38e09c8`, Run [`50567972536`](https://github.com/JamesGuillermo/Learning_RSI/actions/runs/50567972536)):** **`8/8` PASS (`success`)** across `ubuntu-latest` & `windows-latest` × Python `3.11`/`3.12`/`3.13`, `Lint (ruff) & Coverage`, and `Optional ML (scikit-learn)`.

---

## 4. Exact Resume Sequence (Before Tagging `v1.0.0`)

Do **not** skip ahead or start Plan 12. Proceed in this exact order:

1. **Execute `10.4`:** Complete blind human audit scoring of the Phase `10.2` packet (`examples/cognitive_transfer_bench/plan10_results/`).
2. **Execute `11.6`:** Horizon-1 Go/No-Go Gate (carrying forward open `10.4` + `11.4` `[~]` caveats honestly). **Tag `v1.0.0` only after explicit human `GO`.**
3. **Unlock `Plan 12`** only after `11.6` passes `GO`.

---

## 5. Roadmap Amendment & Honest Drift Reconciliation (`ADR 0005` — `2026-12-20`)

> **Amendment Authority:** Ratified in [`docs/adr/0005-aegl-activation-and-automated-verification.md`](adr/0005-aegl-activation-and-automated-verification.md) (AEGL Ticket `0.1`). Historical checkpoint metrics in Sections 1–4 above (`38e09c8`, run `50567972536`, `204` SIM entries at `c1aee4b`) are preserved verbatim for provenance.

1. **Honest SIM Count Drift (`204 → 206` prior to AEGL `0.1`):** After this snapshot was recorded at `c1aee4b` (`SIM-0204`), commit `c0e1a94` upgraded `CRSI_80_20_FEYNMAN_GUIDE.html` (`SIM-0205`, `SIM-0206`), bringing `sim_ledger.json` to **`206` entries (`167` Accepted, `36` Rejected, `3` Baseline)** prior to AEGL Ticket `0.1`.
2. **Immediate AEGL Activation:** `docs/plans/ACTIVE_PLAN.json` now activates [`docs/plans/AEGL_PHASED_EXECUTION_PLAN.md`](plans/AEGL_PHASED_EXECUTION_PLAN.md) (finalized v2.1 master plan; source proposal committed cleanly at [`docs/plans/plans_PROPOSED_AUTOMATED_EVIDENCE_GATED_LEARNING.md`](plans/plans_PROPOSED_AUTOMATED_EVIDENCE_GATED_LEARNING.md)) and points next to **AEGL Ticket `0.2` (`AEGL-0.2`, `Gemini Neon High`)**.
3. **Re-Sequenced Closure of `10.4`, Remaining `11.4`, and `11.6`:** Automated blinded rubric scoring of `Plan 10.4` (`independent_agent_qa`) and automated paired live-agent runs for the deferred `Plan 11.4` tasks (`held_out_agent_trial`) are scheduled inside **AEGL Phase 5 (`5.1`–`5.2`)** for explicit human verification, keeping the existing `2/8` genuine human `T02` rows (`SIM-0188`, `SIM-0191`) strictly separate under `human_trial` (never relabeling automated runs as `human_trial`).
4. **Plan 12 Unlock Rule:** **Plan 12 remains strictly locked until explicit human Go/No-Go approval of AEGL Phase `5.2`** (and any `v1.0.0` Git tag remains strictly human-approved).

---

## 6. Horizon-1 Closure Sign-Off (`AEGL Ticket 5.2` / `Plan 11.6 GO` — `2026-12-20`)

> **Decision:** Explicit human maintainer **`GO` (`"Approved"`)** recorded at `2026-12-20T12:05:00Z` over base anchor `d0f086b` (`SIM-0226` Accepted, `8/8` CI green on run `50621681216`). Full bundle at [PLAN_11_6_CLOSURE_BUNDLE.md](plans/PLAN_11_6_CLOSURE_BUNDLE.md) and `.crsi_aegl/closure_bundle/horizon1_closure_record.json`.

1. **Plan `10.4` (Automated Blinded QA):** Closed via automated packet (`independent_agent_qa`, `120/120` exact match across dual isolated auditors, `90/90` `"not_assessable"` preserved). **`human_scoring_status = "pending"`** remains explicitly preserved (NEVER `human_trial`).
2. **Plan `11.4` (Split Evidence):** Strictly separated bundles exported under `.crsi_aegl/closure_bundle/` — **Human Trial `2/8`** (`paired_human_trial`, untouched `SIM-0188`/`SIM-0191`) vs **Automated Paired Agent Trial `8/8`** (`held_out_agent_trial` / `held_out_single_run`, `0W/4T/0L`, `29/29` isolation, `actual_cost_usd = null`).
3. **AEGL Phases `1`–`4`:** Live UI feed, frozen Stage A manifest, `72`-run `dev` baseline (`24/24` sham parity), `3` quarantined candidates, and one-shot `144`-run Stage A `holdout` exported verbatim (`REJECT` fail-closed, delta `+0.0000`, `actual_cost_usd = null`, zero re-tuning).
4. **Plan 12 Unlocked & Next Phase:** **Plan 12 is now unlocked** (`[ ] Queued` in roadmap; `tests/test_arch_graph_ui.py` updated to `"queued"`). **`ACTIVE_PLAN.json` advances to `AEGL-6.1` (`Gemini Neon High`).** **No `v1.0.0` Git tag was created** (separate explicit human approval required).
