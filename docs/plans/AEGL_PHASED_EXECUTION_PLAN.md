# Phased Execution Plan (v2.1 Final — Approved for Ticket `0.1` Activation)

> **Status:** Activated via [`docs/adr/0005-aegl-activation-and-automated-verification.md`](../adr/0005-aegl-activation-and-automated-verification.md) (Ticket `0.1`).
> **Plan 12 Unlock Rule:** **Plan 12 unlocks after AEGL Phase `5.2`** (explicit human Go/No-Go sign-off on the automated `10.4` / `11.4` / `11.6` verification bundle).
> **Repo Anchor Observed:** `Learning_RSI` (`2026-12-20`) · `206` SIM entries (`167` Accepted, `36` Rejected, `3` Baseline) · `478` unit tests · `8/8` GitHub Actions CI green (`38e09c8`, run `50567972536`) · `0` Ruff errors.
> **Target Agent & Models:** **Gemini Neon Medium** and **Gemini Neon High** — every ticket and every cross-window handoff prompt MUST explicitly declare the exact model, thinking effort, and Smart-Zone context budget to select in the next window.
> **Phase Pointer Convention (`ACTIVE_PLAN.json`):** Use `AEGL-<phase>.<ticket>` (e.g., `AEGL-0.2`, `AEGL-1.1`) so active AEGL phases never collide with completed Horizon-1 `Plan 0`–`Plan 11` in `crsi_kit/arch_graph.py` and `crsi-ui`'s Architecture Map.
> **Source Proposal:** [plans_PROPOSED_AUTOMATED_EVIDENCE_GATED_LEARNING.md](plans_PROPOSED_AUTOMATED_EVIDENCE_GATED_LEARNING.md)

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
| P3 | **Plan 10** | H1 | OOD transfer, cross-project isolation & blind audit (`10.4` automated QA) | Plans 5–8 | `[x]` Done (`10.1`–`10.3`, `10.5` Complete; `10.4` automated QA verified, `human_scoring_status=pending`) |
| P3 | **Plan 11** | H1 | Proof UI, human queue, CI (`8/8` green), `11.4` split & `11.6` GO | Plans 1–10 | `[x]` Done (`11.1`–`11.3`, `11.5`, `11.5b` Complete; `11.4` split `2/8`+`8/8`; `11.6` GO signed at `AEGL-5.2`) |
| A0 | **Plan AEGL-0** | AEGL | Activate AEGL (`ADR-0005`), reuse inventory & frozen preregistration | Plan 11 | `[x]` Done (`0.1`–`0.2`; `AEGL_PREREGISTRATION.md` frozen) |
| A1 | **Plan AEGL-1** | AEGL | Thin live AEGL feed in `crsi-ui` & frozen 2-stage hybrid benchmark | Plan 11 | `[x]` Done (`1.1`–`1.2`; `aegl_feed.py` + frozen Stage A manifest) |
| A2 | **Plan AEGL-2** | AEGL | 3-arm paired live-agent runner (`No-SIM` / `Current` / `Sham`) & dev baseline | Plan 11 | `[x]` Done (`2.1`–`2.2`; `72` paired Stage A dev runs) |
| A3 | **Plan AEGL-3** | AEGL | Quarantined candidate proposer hook & adversarial quarantine suite | Plan 11 | `[x]` Done (`3.1`–`3.2`; adversarial suite + live CLI wiring + diff feed) |
| A4 | **Plan AEGL-4** | AEGL | Fail-closed statistical gate, atomic rollback & one-shot holdout replay | Plan 11 | `[x]` Done (`4.1`–`4.2`; Stage A holdout `REJECT` fail-closed verified) |
| A5 | **Plan AEGL-5** | AEGL | Automated blinded `10.4` + paired `11.4` remainder & `11.6` closure bundle | Plan 11 | `[x]` Done (`5.1`–`5.2`; Plan `11.6` GO signed, closure bundle committed) |
| A6 | **Plan AEGL-6** | AEGL | Clean-room Stage B OSS replication, shadow/canary & rollback drill | Plan 11 | `[~]` Active (`6.1` Clean-Room Stage B OSS replication next) |
| Gate | **Plan 12** | H2 | LCOS control plane: registry, MCP hub, local LLM, gated vectors | Plan 11 Go | `[ ]` Queued (Unlocked via explicit human GO on AEGL Phase `5.2`; no `v1.0.0` tag yet) |

---

## 1. Plain-English Answers to Your Revisions & One Crucial Honesty Safeguard

### What Was "Gate G0"? (Removed & Replaced With Phase `0.1` Activation)
- **What it was:** In v1, "Gate G0" was just our label for the two unfinished items `ACTIVE_PLAN.json` currently points to (`Plan 10.4` manual blind human audit scoring + `Plan 11.6` Horizon-1 Go/No-Go, plus partial `Plan 11.4` `2/8` sessions).
- **How v2 handles it (per your directive):** Instead of blocking you on manual human trials first, **Phase `0.1` explicitly activates AEGL right now** via a maintainer-approved Roadmap Amendment (`docs/adr/0005-aegl-activation-and-automated-verification.md`), updates `ACTIVE_PLAN.json` to AEGL, and moves automated closure of `Plan 10.4` + remaining `Plan 11.4` + `Plan 11.6` verification into **AEGL Phase 5** (powered by the live AEGL pipeline you just built, so you simply **verify & sign off** instead of doing manual grunt work).

> [!IMPORTANT]
> **Non-Negotiable Scientific Honesty Rule (Preserved 100%):**
> Automating `Plan 10.4` (blinded independent AI-judge rubric scoring) and the remaining `Plan 11.4` tasks (automated paired live-agent trials) is **fully legitimate** — *as long as* we label their evidence tier honestly (`independent_agent_qa` / `held_out_agent_trial` + `human_verified: true`) and keep the existing `2/8` genuine human `T02` rows strictly separate under `human_trial`. We will **never** fabricate or relabel automated runs as `human_trial`.

### Progressive Self-Dogfooding Guarantee (Live Observation While Building!)
Per your core requirement: **you will NOT wait until the end to see improvements.** We pulled a **thin watchable AEGL Evidence Feed into Phase `1.1`** (extending existing `crsi-ui` / `live_learning_monitor.py` — no second dashboard). Every completed phase is **immediately activated and used by the next phase inside `Learning_RSI` itself**:

| Completed Phase | Immediately Active & Visible In `crsi-ui` / `crsi-status` | Actively Used By Next Phase |
| :--- | :--- | :--- |
| **Phase 0** (Activate & Preregister) | `crsi-status` points directly to AEGL + synced `206` SIM count + committed `AEGL_PHASED_EXECUTION_PLAN.md` & `AEGL_PREREGISTRATION.md`. | **Phase 1** validates every benchmark & UI field directly against Phase 0's frozen schema & preregistration. |
| **Phase 1** (Thin Live Feed + 2-Stage Hybrid Benchmark) | Open `crsi-ui` → **Live AEGL Feed** panel shows frozen benchmark splits, hashes, leak-audit badge (`0` leaks), and live run stream. | **Phase 2** executes paired 3-arm live trials directly against Phase 1's frozen benchmark and streams real results live into Phase 1's UI feed. |
| **Phase 2** (3-Arm Paired Live-Agent Baseline) | Open `crsi-ui` → watch real `No-SIM` vs `Current-SIM` vs `Sham` solve rates, regressions, wall time, and `null` telemetry side-by-side. | **Phase 3**'s Candidate Proposer ingests real evaluated outcomes & diffs from Phase 2 (AND from `Learning_RSI`'s own `crsi-run` runs!) to draft quarantined candidates. |
| **Phase 3** (Auto Candidate Proposer + Quarantine) | While building **Phase 4**, every `crsi-run` cycle in `Learning_RSI` automatically emits quarantined candidate rules visible live in `crsi-ui` (trigger, diff, supporting/contradicting SIM IDs, quarantine badge). | **Phase 4** replays Phase 3's actual live quarantined candidates through the fail-closed statistical promotion gate. |
| **Phase 4** (Replay, Statistical Gate & Atomic Rollback) | Open `crsi-ui` → watch real paired statistics (`sign test`, `bootstrap CI`, MDE), fail-closed verdict (`PROMOTE` / `REJECT` / `INCONCLUSIVE`), and one-click atomic rollback. | **Phase 5** uses Phase 4's verified replay + verdict + scorecard engine to automatically close `Plan 10.4` & `Plan 11.4` and assemble your `11.6` verification packet. |
| **Phase 5** (Automated `10.4` / `11.4` Closure & `11.6` Packet) | Open `crsi-ui` → inspect the complete automated + human-verifiable Horizon-1 Closure Bundle (`10.4` blinded audit + `11.4` remainder + `11.6` Go/No-Go). | **Phase 6** runs clean-room replication on Stage B external OSS tasks + opt-in shadow/canary mode on daily `Learning_RSI` work. |

---

## 2. Context Window, Model Routing & Mandatory Push/CI Contract

### Smart-Zone Context Policy (Aligned to Gemini Neon + Antigravity)
- **Fact:** Raw Gemini 4 API offers a unified `1,048,576`-token pool (`input + thinking + output`); Antigravity caps active agent windows at up to `512K` tokens with compaction (`/context`, `/compact`).
- **Rule:** Treat context as **RAM** (Karpathy) and stay in the **Smart Zone** (Pocock):
  - **Target working context per ticket:** `40K–80K` tokens.
  - **Soft handoff ceiling:** `100K–120K` tokens (if reached or ticket finishes, emit handoff prompt and switch windows).
  - **One ticket = one fresh window.** Never load full `sim_ledger.json`, full `CONVERSATION_LOG.md`, or holdout solutions into proposer windows.

### Per-Ticket Model & Thinking-Effort Schedule (Mandatory For Every Handoff)

> **Guiding-Agent Rule:** At the end of EVERY ticket, the closing agent MUST explicitly tell the user which **Model + Thinking Effort** to select before opening the next window, and embed it at the top of the handoff prompt.

| Ticket | Phase / Focus | Model & Thinking Effort | Context Budget | Next Window? |
| :---: | :--- | :---: | :---: | :---: |
| **`0.1`** | Activate AEGL (`ADR-0005`), Sync Drift & Commit Plan | **Gemini Neon (`High`)** | `<= 50K` | Fresh window (Start here) |
| **`0.2`** | Reuse Inventory, `rule_store.py` `/how` Trace & Preregistration | **Gemini Neon (`High`)** | `<= 60K` | Fresh window |
| **`1.1`** | Thin Live AEGL Feed in Existing `crsi-ui` | **Gemini Neon (`Medium`)** | `<= 70K` | Fresh window |
| **`1.2`** | Freeze & Audit 2-Stage Hybrid Benchmark + Leakage Guard | **Gemini Neon (`High`)** | `<= 75K` | Fresh window |
| **`2.1`** | 3-Arm Paired Live-Agent Runner (`No-SIM` / `Current` / `Sham`) | **Gemini Neon (`Medium`)** | `<= 75K` | Fresh window |
| **`2.2`** | Run Frozen Stage A `dev` Baseline + Sham Audit | **Gemini Neon (`High`)** *(arms pinned `Medium`)* | `<= 80K` | Fresh window |
| **`3.1`** | Quarantined Candidate Store + Post-Task Proposer Hook | **Gemini Neon (`Medium`)** | `<= 75K` | Fresh window |
| **`3.2`** | Adversarial Quarantine Suite + Live Candidate Diff Feed | **Gemini Neon (`High`)** | `<= 75K` | Fresh window |
| **`4.1`** | Fail-Closed Statistical Gate + Atomic Versioned Rollback | **Gemini Neon (`Medium`)** | `<= 80K` | Fresh window |
| **`4.2`** | Dev Replay → Frozen One-Shot Holdout Evaluation | **Gemini Neon (`High`)** *(arms pinned `Medium`)* | `<= 80K` | Fresh window |
| **`5.1`** | Automated Blinded `10.4` Audit + Paired `11.4` Remainder | **Gemini Neon (`High`)** *(arms pinned `Medium`)* | `<= 75K` | Fresh window |
| **`5.2`** | Human-Verifiable `11.6` Closure Bundle → **Plan 12 Unlock Gate** | **Gemini Neon (`High`)** | `<= 60K` | Fresh window |
| **`6.1`** | Clean-Room Replication & Stage B External OSS Evaluation | **Gemini Neon (`High`)** | `<= 80K` | Fresh window |
| **`6.2`** | Shadow/Canary Mode, Rollback Drill & Auto-Promote Go/No-Go | **Gemini Neon (`High`)** | `<= 70K` | Fresh window |

### Model & Thinking Effort Allocation
| Work Type | Pinned Model | Why |
| :--- | :--- | :--- |
| Phase 0 (Activation/Preregistration), Adversarial Audits, Statistical Gate Audits, Phase 5/6 Verification & Go/No-Go | **Gemini Neon High** | Deep reasoning where design, statistical, or security mistakes are expensive. |
| Single-slice TDD implementation (`<= 1–3` production files), UI wiring, manifest/runner adapters | **Gemini Neon Medium** | Fast, disciplined vertical-slice execution inside Smart Zone. |
| Paired 3-Arm Live Trials (Phase 2, 4, 5, 6) | **Strictly identical pinned model & effort across all 3 arms** (default **Gemini Neon Medium**; optionally replicated on **High** as a separate batch) | Statistical validity (`exact_two_sided_sign_test`, `seeded_bootstrap_ci`) requires identical model/effort/tools/prompt/budget across paired arms. |

### Mandatory Per-Phase Verification, GitHub Push & CI Gate (Zero Exceptions)
Before ANY phase/ticket is marked done or the next phase can start, the executing agent MUST complete **all 6 gates in order**:
1. **CRSI Self-Hosting Route:** `crsi-status` → plan & `crsi-sim advise` → wait for human `"Approved"` → `crsi-run snapshot` (1–2 existing files) or `crsi-run worktree start --reuse-verified-head` (new/3+ files).
2. **Local Verification Suite:**
   - `python eval_suite/eval.py` (`5/5 PASS`, `score=1.000`, includes `module_size_ratchet`, `privacy_hygiene`, `py_compile`, `readiness_sim`, all unit tests)
   - `ruff check crsi_kit eval_suite tests examples` (`0` errors)
   - `python -m crsi_kit.harness_eval --project-dir .` (`6/6 PASS`)
   - Focused **Runtime Done Check** (Lauren Tan): prove the new feature works live **through the real CLI / runtime path (no dead/unwired flags)** AND prove a deliberate break/leak fails nonzero.
   - **Automated Architecture & Drift Safety Nets** (`tests/test_arch_safety_nets.py`): `circular_pair_count <= 7` (ratcheted — can only decrease toward `0`), every `crsi_kit/aegl_*.py <= 450L`, and `AEGL_PHASED_EXECUTION_PLAN.md` roadmap status table synced 1:1 with `docs/plans/ACTIVE_PLAN.json`.
3. **Live Self-Dogfood Check:** Confirm the new capability is wired into `crsi-ui` / `crsi-status` / `crsi-run` and visibly observable right now.
4. **Commit Memory + Code:** Commit code, tests, docs, `sim_ledger.json`, `SIM_LEDGER.md`, and updated `docs/plans/ACTIVE_PLAN.json` pointer together.
5. **Push to GitHub & Watch Live CI to 100% Green:** `git push origin main` and poll GitHub Actions until **all `8/8` jobs pass (`conclusion=success`)**:
   - `ubuntu-latest` × Python `3.11` / `3.12` / `3.13`
   - `windows-latest` × Python `3.11` / `3.12` / `3.13`
   - `ubuntu-latest` / `Optional ML (scikit-learn)`
   - `ubuntu-latest` / `Lint (ruff) & Coverage`
   - *(If any CI job fails, diagnose & fix via `crsi-run` + sibling grep per `crsi-sim-loop` §7 before proceeding!)*
6. **STOP & Deliver Report + Reminder + Handoff:** Output the Required Per-Phase Report (Section 6 of proposal), the **Next-Step Reminder** (with Matt Pocock / Lauren Tan / Andrej Karpathy checklist status), and a **copy-pasteable Handoff Prompt** for the next window. Wait for user observation & approval.

---

## 3. Integrated Engineering Triad (Applied On Every Single Ticket)

| Methodology | Concrete Checkpoints Required On Every Ticket |
| :--- | :--- |
| **Matt Pocock** | 1. **Grill & Align** ambiguities against `docs/GLOSSARY.md` + ADRs *before* coding.<br>2. **Vertical-Slice TDD:** `<= 1–3` production files (`<= 450L` each), tests written first.<br>3. **Dual-Axis Review:** Check diff against (a) AEGL preregistration spec and (b) repo standards (`ruff`, Python `3.11` PEP 701 compat, `hygiene`, `module_size_ratchet`).<br>4. **Smart Zone** (`40K–80K` tokens). |
| **Lauren Tan (`@poteto` / `pstack`)** | 1. **Evidence Before Confidence:** Green unit tests aren't enough — run the real CLI / `crsi-ui` / harness flow and capture live proof.<br>2. **Explicit Done Check:** Every ticket has a falsifiable pass + deliberate-failure break-test.<br>3. **Mistakes → Durable Constraints:** Every bug/leak caught becomes a permanent test, firewall check, or linter rule.<br>4. **Kitchen Brigade Isolation:** Strictly separate Proposer, Evaluator, and Auditor in isolated worktrees + `CRSI_HOME`. Concise, zero-slop reports. |
| **Andrej Karpathy** | 1. **Context = RAM:** Load only `AGENTS.md`, `ACTIVE_PLAN.json`, `crsi-status --context-budget 800`, active ticket, and direct target files.<br>2. **Zero-Dep Core Discipline:** 100% Python `3.11+` stdlib core.<br>3. **Tight Eval Loop:** Treat candidate rules & retrieval configs as versioned hyperparameters tested against frozen independent oracles.<br>4. **Anti-Drift Diff Discipline:** Scoped diffs, explicit pre-flight assumptions, personal diff review on evaluator/firewall/security/schema edits. |

---

## 4. Existing Codebase Reuse Map (Zero Duplicate Frameworks)

| AEGL Need | Reused `crsi_kit/` Module (`lines`) | Strategy (Respecting `module_size_ratchet`) |
| :--- | :--- | :--- |
| Paired arm runner & isolated env | `control_observer.py` (`462L`) | Reuse `build_control_env`, `validate_observer_record`, `append_observer_record`; put new 3-arm runner in `crsi_kit/aegl_runner.py` (`<= 450L`). |
| Matched arm comparison | `trial_compare.py` (`430L`) | Reuse `compare_trial_runs`, `compare_observer_logs`, `normalize_evidence_tier`. |
| Descriptive & statistical gates | `learning_metrics.py` (`445L`) + `statistical_summary.py` (`451L`) | Reuse `exact_two_sided_sign_test`, `seeded_bootstrap_ci`, `evaluate_evidence_sufficiency`; put pure fail-closed gate in `crsi_kit/aegl_gate.py` (`<= 450L`). |
| Quarantine & lineage firewall | `promotion_firewall.py` (`360L`) + `rule_store.py` (`1612L`) | Reuse `tag_unverified_candidate`, `verify_promotion_gates`, `verify_memory_lineage`. **Do NOT bloat `rule_store.py` (`>40 KB` legacy monolith);** run `/how` trace first and place candidate store/proposer in `crsi_kit/aegl_candidates.py` (`<= 450L`). |
| Live observable UI & exports | `live_learning_monitor.py` (`405L`) + `ui_proof.py` (`446L`) + `scorecard_export.py` (`447L`) | Extend existing Studio/Proof surfaces via thin `crsi_kit/aegl_feed.py` (`<= 450L`) + existing `ui_assets/proof_ui.js` — **no second dashboard**. |
| Existing transfer & blind-audit tooling | `examples/cognitive_transfer_bench/` (`plan10_blind_audit.py`, `plan10_ood_benchmark.py`, `plan10_independent_replication.py`) | Reuse for Phase 5 automated closure; keep synthetic suites strictly tagged `mechanism_test` / `retrieval_diagnostic`. |

---

## 5. Master Sequence Diagram (Progressive Self-Dogfooding)

```mermaid
flowchart TD
    P0["Phase 0: Activate AEGL & Preregister<br/>0.1 ADR-0005 + Repo Sync + Active Pointer<br/>0.2 Preregistration + Reuse Audit (Neon High)"]
    P0 -->|Push + 8/8 CI Green| P1["Phase 1: Thin Live Feed + 2-Stage Hybrid Benchmark<br/>1.1 Live AEGL Feed in crsi-ui (Neon Med)<br/>1.2 Freeze Stage A Local + Stage B OSS Splits & Leak Tests (Neon High)"]
    P1 -->|Used live by P2 + 8/8 CI| P2["Phase 2: Paired Live-Agent Baseline<br/>2.1 3-Arm Runner: No-SIM / Current / Sham (Neon Med)<br/>2.2 Dev Baseline Run streamed into crsi-ui (Neon High)"]
    P2 -->|Used live by P3 + 8/8 CI| P3["Phase 3: Auto Candidate Proposer & Quarantine<br/>3.1 Candidate Store + Post-Task Proposer Hook (Neon Med)<br/>3.2 Adversarial Quarantine Suite + Live UI Feed (Neon High)"]
    P3 -->|Used live by P4 + 8/8 CI| P4["Phase 4: Replay, Fail-Closed Gate & Atomic Rollback<br/>4.1 Statistical Gate + Atomic Versioned Rollback (Neon Med)<br/>4.2 Dev Replay -> One-Shot Holdout -> Live UI Verdict (Neon High)"]
    P4 -->|Used live by P5 + 8/8 CI| P5["Phase 5: Automated Closure of Plan 10.4 / 11.4 & 11.6 Packet<br/>5.1 Automated Blinded 10.4 + Paired 11.4 Remainder (Neon High)<br/>5.2 Human-Verifiable 11.6 Closure Bundle in crsi-ui (Neon High)"]
    P5 -->|Human Verify + Plan 12 Unlocked + 8/8 CI| P6["Phase 6: Clean-Room Replication & Bounded Rollout<br/>6.1 Independent Clean-Room + Stage B OSS Replication (Neon High)<br/>6.2 Shadow/Canary Mode + Rollback Drill + Auto-Promote Go/No-Go (Neon High)"]
```

---

## 6. Detailed Phased & Sequenced Execution Plans

### Phase 0 — Roadmap Activation, Repo Sync & Preregistration
- **Ticket `0.1` — Activate AEGL, Reconcile Drift & Commit Plan `[DOCS / HUMAN GATE]`** *(Gemini Neon High · `<= 50K` tokens)*
  - **What it does:**
    - Reconcile and clean current dirty items honestly (`CONVERSATION_LOG.md`, commit `docs/plans/plans_PROPOSED_AUTOMATED_EVIDENCE_GATED_LEARNING.md`, save this approved master plan as `docs/plans/AEGL_PHASED_EXECUTION_PLAN.md`, and note the `204 → 206` SIM count truthfully without falsifying history).
    - Ratify `docs/adr/0005-aegl-activation-and-automated-verification.md`: activates AEGL immediately in `docs/plans/ACTIVE_PLAN.json` (phase `AEGL-0.2`), schedules automated + human-verified closure of `Plan 10.4` / `11.4` / `11.6` in AEGL Phase 5 (with strict evidence-tier separation), and explicitly sets **Plan 12 to unlock upon human Go/No-Go approval of AEGL Phase `5.2`**.
  - **Live improvement visible immediately:** `crsi-status` hands off directly to `AEGL-0.2` with zero drift, and `crsi-ui`'s Architecture Map renders the unified Horizon-1 + AEGL + Plan 12 dependency graph live.
  - **Done Check + Push:** `eval_suite/eval.py` `5/5`, `ruff` `0`, `git push`, `8/8` CI green.

- **Ticket `0.2` — Reuse Inventory, `/how` Trace & Frozen Preregistration `[READ-ONLY → DOCS]`** *(Gemini Neon High · `<= 60K` tokens)*
  - **What it does:**
    - Read-only `/how` trace of `rule_store.py` (`1612L`) + exact reusable API contract across all 9 `crsi_kit/` modules.
    - Verify publication metadata & licenses for primary references (arXiv `2303.11366`, `2303.17651`, `2304.03442`, `2310.06770`, SWE-bench Verified); mark any unreachable detail explicitly as unverified.
    - Check in `docs/plans/AEGL_PREREGISTRATION.md`: single primary claim, 2-stage hybrid benchmark definition (Stage A local repo-convention suite + Stage B license-reviewed external OSS subset), pinned arms (`No-SIM`, `Current-SIM`, `Candidate`), pinned model/effort (`Gemini Neon Medium` primary, optional `High` replication), practical effect threshold (MDE), sample size (`N × K`), uncertainty method (`exact_two_sided_sign_test` + `seeded_bootstrap_ci`), critical regression ceiling (`0` unreverted regressions), time/cost caps, exclusion codes, stopping rule, and evidence-tier taxonomy.
  - **Done Check + Push:** All 10 proposal invariants mapped 1:1 to executable assertions; `0` production files modified; `eval_suite/eval.py` `5/5`, `ruff` `0`, `git push`, `8/8` CI green.

---

### Phase 1 — Thin Live AEGL Evidence Feed + 2-Stage Hybrid Benchmark Freeze
- **Ticket `1.1` — Thin Live AEGL Feed in Existing `crsi-ui` `[IMPLEMENTATION]`** *(Gemini Neon Medium · `<= 70K` tokens)*
  - **Files (`<= 3` prod):** `crsi_kit/aegl_feed.py` (new, `<= 450L`), thin wiring in `crsi_kit/ui_proof.py` + `crsi_kit/ui_assets/proof_ui.js` (or small companion JS), + `tests/test_aegl_feed.py`.
  - **What it does:** Adds an **AEGL Live Evidence** section inside the existing `Proof & Governance` tab of `crsi-ui` reading structured JSONL/JSON artifacts (benchmark manifest version, split hashes, arm run counts, evidence tier, strict `null` badges for unmeasured telemetry, quarantined candidate count, gate status — never showing success-shaped fallbacks for missing/stale data).
  - **Live improvement visible immediately:** Start `crsi-ui` and watch the AEGL Feed live (honestly displaying `no runs yet / null` before Phase 2 populates it).
  - **Done Check + Push:** Unit + security/a11y tests pass (`test_plan11_security_and_a11y_audit.py` green, WCAG AA `>= 4.5:1`, `127.0.0.1` + CSRF intact); deliberate corrupt/missing artifact renders fail-closed error state; `git push`, `8/8` CI green.

- **Ticket `1.2` — Freeze & Audit 2-Stage Hybrid Benchmark (`train / dev / holdout`) `[IMPLEMENTATION / BENCHMARK]`** *(Gemini Neon High · `<= 75K` tokens)*
  - **Files (`<= 2` prod + bench):** `crsi_kit/aegl_benchmark.py` (manifest validator + automated zero-leakage checker, `<= 450L`), frozen Stage A local repo-convention suite (`examples/aegl_bench/` — non-obvious multi-file conventions where strong models don't saturate from pretraining, zero external deps), Stage B external OSS subset manifest & license/reproducibility audit report (downloaded/imported **only** after license & runner check passes), + `tests/test_aegl_benchmark.py`.
  - **What it does:** Versioned manifest (task ID, commit/version, test cmd, oracle provenance, license, SHA-256, split membership), test-discriminability audit (confirm every task fails on unpatched starter & passes on known-good oracle; log excluded flaky/ambiguous tasks), immutable grouped splits (`train` / `dev` / untouched `holdout`), and automated leakage audit. Keep existing synthetic suites labeled `mechanism_test` / `retrieval_diagnostic`.
  - **Live improvement visible immediately:** `crsi-ui` AEGL Feed (from `1.1`) immediately displays the frozen manifest ID, split counts, SHA-256 hashes, and `0 leaks` badge!
  - **Done Check + Push:** Real manifest = `0` leaks; synthetic poisoned fixture (planted holdout ID/answer token in train/dev) fails nonzero; `eval_suite/eval.py` `5/5`, `ruff` `0`, `git push`, `8/8` CI green.

---

### Phase 2 — Paired Live-Agent Baseline (Consumes Phase 1 Live!)
- **Ticket `2.1` — 3-Arm Paired Live-Agent Runner `[IMPLEMENTATION]`** *(Gemini Neon Medium · `<= 75K` tokens)*
  - **Files (`<= 2` prod):** `crsi_kit/aegl_runner.py` (`<= 450L`, reusing `control_observer.py`, `trial_compare.py`, `sandbox_adapter.py`) + `crsi_kit/sim_cli.py` / `sim_cli_parser.py` subcommand (`crsi-sim aegl-run`) + `tests/test_aegl_runner.py`.
  - **What it does:** Orchestrates paired runs across **Arm 0 (`no_sim`)**, **Arm 1 (`current_sim`)**, and **Arm 2 (`sham_candidate` / `candidate`)** with seeded randomized arm order, isolated `CRSI_HOME` / `CRSI_CONTROLLER_DIR` / git worktree / cache per arm, pinned model + thinking effort (`Gemini Neon Medium`), timeouts, retry limits, cost caps, and honest `null` for unexposed tokens/cost. Streams raw structured run records directly into Phase `1.1`'s live AEGL Feed.
  - **Done Check + Push:** Deliberate cross-arm canary leak fails nonzero; isolated host `~/.crsi/` remains untouched (`UNCHANGED = True`); `git push`, `8/8` CI green.

- **Ticket `2.2` — Run Frozen Dev Baseline + Sham Verification `[BENCHMARK / VERIFICATION]`** *(Gemini Neon High · `<= 80K` tokens)*
  - **What it does:** Runs pinned **Gemini Neon Medium** on Phase `1.2`'s frozen Stage A `dev` split across all 3 arms (`No-SIM`, `Current-SIM`, `Sham Candidate`) for preregistered repeats (`K >= 2`). Audits raw evaluator outputs, pairing keys, failure signatures, exclusions, and sham-vs-current parity.
  - **Live improvement visible immediately:** Open `crsi-ui` → watch real paired baseline rows, solve rates, repeat-error counts, wall times, `null` telemetry, and `agent_dev_signal` tier badge live!
  - **Done Check + Push:** Complete raw artifacts + pairing audit committed (sanitized, zero personal paths); `eval_suite/eval.py` `5/5`, `ruff` `0`, `git push`, `8/8` CI green.

---

### Phase 3 — Automated Candidate Proposer & Adversarial Quarantine (Live Dogfooding!)
- **Ticket `3.1` — Quarantined Candidate Store & Post-Task Proposer Hook `[IMPLEMENTATION]`** *(Gemini Neon Medium · `<= 75K` tokens)*
  - **Files (`<= 2` prod):** `crsi_kit/aegl_candidates.py` (`<= 450L`, reusing `promotion_firewall.py` + `sim_store.py` sanitization — zero bloat to `rule_store.py`), hook in `crsi_kit/gate_persistence.py` (opt-in/quarantine-only emission after evaluated tasks), + `tests/test_aegl_candidates.py`.
  - **What it does:** Generates structured **quarantined** candidate rules solely from recorded evaluated task outcomes & diffs (accepting external configured agent/model drafts as untrusted input — **zero** autonomous cloud calls, **zero** mandatory deps, **zero** auto-promotion). Enforces required fields (`when`/trigger, `action`, `rationale`, `scope`, explicit `exceptions`, `supporting_sim_ids`, `contradictory_sim_ids`, falsifiable `expected_behavior`, `ttl`/expiry), deduplication, provenance verification, sanitization, size caps, conflict reporting, and multi-evidence minimum (`single success` or `self-rationale-only` cannot leave quarantine).
  - **Live improvement visible immediately:** From this commit onward, every `crsi-run` evaluation inside `Learning_RSI` (including Phase `3.2` and Phase 4!) automatically drafts quarantined candidate rules visible in `crsi-ui` without ever polluting active `crsi-status` user context.
  - **Done Check + Push:** Active `crsi-status` returns `0` unvalidated candidates; `eval_suite/eval.py` `5/5`, `ruff` `0`, `git push`, `8/8` CI green.

- **Ticket `3.2` — Adversarial Quarantine Suite, Live CLI Wiring & Candidate Diff Feed `[VERIFICATION / UI]`** *(Gemini Neon High · `<= 75K` tokens)*
  - **Files:** `tests/test_aegl_quarantine_adversarial.py`, thin live CLI opt-in wiring of `emit_aegl_candidate` in `crsi_kit/loop_runner.py` / `crsi_kit/loop_cli.py` (closing the unwired-hook gap from `3.1`!), thin candidate-diff view update in `crsi_kit/aegl_feed.py` + `crsi_kit/ui_assets/proof_ui.js`.
  - **What it does:** Adversarial red-team suite proving malformed, unsupported, single-success, self-rationale-only, contradictory, secret/private-path, duplicate, cross-project, and overbroad candidates **cannot** become active or leak across projects. Wires `emit_aegl_candidate` opt-in end-to-end through the real `crsi-run` path with a live CLI proof test (no dead flags). Surfaces candidate rule diffs + supporting/contradicting SIM IDs live in `crsi-ui`.
  - **Live improvement visible immediately:** Open `crsi-ui` → inspect live quarantined candidate rule diffs, provenance SIM links, conflict alerts, and rejection reasons generated from real `crsi-run` executions.
  - **Done Check + Push:** 100% adversarial attacks blocked fail-closed; end-to-end CLI test proves `emit_aegl_candidate` writes a quarantined row while `crsi-status` returns `0` unvalidated candidates; `tests/test_arch_safety_nets.py` passes (`circular_pair_count <= 7`); `eval_suite/eval.py` `5/5`, `ruff` `0`, `git push`, `8/8` CI green.

---

### Phase 4 — Replay Candidates, Fail-Closed Statistical Gate & Atomic Rollback
- **Ticket `4.1` — Fail-Closed Statistical Gate & Atomic Versioned Rollback Engine `[IMPLEMENTATION]`** *(Gemini Neon Medium · `<= 80K` tokens)*
  - **Files (`<= 2` prod):** `crsi_kit/aegl_gate.py` (`<= 450L`, reusing `trial_compare.py` + `statistical_summary.py` `exact_two_sided_sign_test` / `seeded_bootstrap_ci` / `evaluate_evidence_sufficiency`) and `crsi_kit/aegl_promotion.py` (`<= 450L`, atomic temp+replace versioned pointer, audit log, one-command rollback, automatic disable/revert on post-promotion safety regression) + `tests/test_aegl_gate_and_rollback.py`.
  - **What it does:** Evaluates candidate vs `Current-SIM` & `No-SIM` using preregistered MDE, uncertainty intervals, critical regression ceiling (`0` unreverted), privacy/provenance checks, and time/cost caps. Any missing, stale, NaN, or underpowered evidence **fails closed** (`REJECT` / `INCONCLUSIVE`). Wire gate verdict + one-click rollback action into `crsi-ui` (`aegl_feed.py` / `ui_proof.py`).
  - **Done Check + Push:** Synthetic incomplete/underpowered/regressed/privacy-failing inputs all fail closed; simulated post-promotion safety regression triggers automatic rollback & audit entry; `git push`, `8/8` CI green.

- **Ticket `4.2` — Dev Replay → Frozen One-Shot Holdout Evaluation `[BENCHMARK / VERIFICATION]`** *(Gemini Neon High · `<= 80K` tokens)*
  - **What it does:** Replays Phase 3's quarantined candidates on frozen Stage A `dev` first. Once policy + candidate hash are frozen, runs the **untouched Stage A `holdout` once** (never iterate/tune on final holdout!). Emits machine-readable verdict JSON (inputs, calculations, task-level artifacts, split hashes, exact replay command) + scorecard export via `scorecard_export.py`.
  - **Live improvement visible immediately:** Open `crsi-ui` → inspect exact artifact-matched paired holdout results, confidence intervals, verdict (`PROMOTE` / `REJECT` / `INCONCLUSIVE`), and live rollback control!
  - **Done Check + Push:** Dashboard values match exported JSON byte-for-byte (`test_aegl_ui_parity.py`); `eval_suite/eval.py` `5/5`, `ruff` `0`, `git push`, `8/8` CI green.

---

### Phase 5 — Automated Closure of Legacy Plan `10.4` / `11.4` & `11.6` Verification Bundle
- **Ticket `5.1` — Automated Blinded `Plan 10.4` Audit + Paired `Plan 11.4` Remainder `[BENCHMARK / VERIFICATION]`** *(Gemini Neon High · `<= 75K` tokens)*
  - **What it does:**
    - Runs an **independent blinded automated rubric auditor** (separate isolated context with zero arm-mapping visibility) over `examples/cognitive_transfer_bench/plan10_results/` using `plan10_blind_audit.py` + `PLAN_10_BLIND_AUDIT_RUBRIC.md`, preserving `"not assessable"`, then unblinds & scores agreement. Tagged strictly `independent_agent_qa` (never `human_trial`).
    - Runs the Phase `2.1` paired live-agent harness (pinned Gemini Neon) across the deferred `Plan 11.4` tasks (`T03`, `T06`, `T12` + `T02` parity check) in isolated homes. Tagged strictly `held_out_agent_trial`, keeping the existing `2/8` genuine human `T02` rows (`SIM-0188`, `SIM-0191`) in their own separate `human_trial` table.
  - **Live improvement visible immediately:** Both automated closure reports appear side-by-side in `crsi-ui` with unmistakable provenance badges (`Human Trial 2/8` vs `Automated Paired Agent Trial` vs `Automated Blinded Audit`).
  - **Done Check + Push:** Zero arm-mapping leakage before unblinding; zero label laundering (`test_plan11_scorecard_export.py` + new anti-laundering assertion); `git push`, `8/8` CI green.

- **Ticket `5.2` — Human-Verifiable `Plan 11.6` Go/No-Go Closure Bundle `[HUMAN GATE]`** *(Gemini Neon High · `<= 60K` tokens)*
  - **What it does:** Compiles the complete Horizon-1 Closure & Verification Scorecard (`scorecard_export.py` JSON/CSV/MD + `crsi-ui` view) summarizing all Horizon-1 plans (`0–11`), automated `10.4`/`11.4` packets, honest caveats, and AEGL Phase `1–4` live evidence. You review & approve marking `Plan 10.4`, `Plan 11.4` (automated-remainder + human-verified), and `Plan 11.6` closed — **explicitly unlocking Plan 12** upon your `"Approved"` Go decision (no automatic `v1.0.0` Git tag without your explicit approval).
  - **Done Check + Push:** Signed closure record + updated `HORIZON1_PROGRESS_SNAPSHOT.md` & `ACTIVE_PLAN.json`; `git push`, `8/8` CI green.

---

### Phase 6 — Clean-Room Replication, External Stage B & Bounded Rollout
- **Ticket `6.1` — Clean-Room Replication & Stage B External OSS Evaluation `[BENCHMARK]`** *(Gemini Neon High · `<= 80K` tokens)*
  - **What it does:** Re-runs the frozen AEGL protocol from a clean isolated environment/state on both Stage A and the license-audited Stage B external OSS subset — preferably pairing an independent model/effort configuration (e.g., **Gemini Neon High** vs **Medium**, or secondary independent harness) to detect author/harness bias.
  - **Live improvement visible immediately:** Clean-room replication scorecard streams into `crsi-ui` alongside Phase 4's original holdout run for direct side-by-side comparison.
  - **Done Check + Push:** Full replication report + privacy/isolation audit (`0` host leaks); `git push`, `8/8` CI green.

- **Ticket `6.2` — Shadow/Canary Mode, Live Rollback Drill & Bounded Rollout Gate `[IMPLEMENTATION / HUMAN GATE]`** *(Gemini Neon High · `<= 70K` tokens)*
  - **What it does:**
    - Runs opt-in **shadow/canary mode** inside `Learning_RSI` where candidate retrieval is logged live without affecting task execution; compares expected vs actual gate outcomes.
    - Executes a live **rollback drill** (promote → inject safety regression → verify automatic disable/revert + audit trail + UI reflection).
    - Presents final privacy/safety audit + explicit maintainer Go/No-Go to enable bounded **memory-only** automatic promotion (preserving immediate disable/rollback kill switch; executable code, evaluators, sandbox, permissions, and releases remain strictly human-gated forever).
  - **Done Check + Push:** Rollback drill passes live; `eval_suite/eval.py` `5/5`, `ruff` `0`, `git push`, `8/8` CI green; updated roadmap committed.

---

## 7. Cross-Window Handoff Prompts

### A. Master Reusable Handoff Prompt (Copy-Paste For Every New Ticket Window)
```text
You are executing AEGL Ticket <TICKET_ID> (<TICKET_TITLE>) in Learning_RSI.
Model & effort: <Gemini Neon Medium | Gemini Neon High>.
Context policy: Smart Zone (target 40K-80K tokens; stop & hand off at ~100K).

1. Orient first (read-only):
   - Read AGENTS.md, docs/plans/ACTIVE_PLAN.json, and ONLY Ticket <TICKET_ID> in docs/plans/AEGL_PHASED_EXECUTION_PLAN.md.
   - Run: crsi-status --query "<TICKET_KEYWORDS>" --context-budget 800
   - Inspect ONLY directly implicated files (never dump full ledgers or CONVERSATION_LOG.md; never load holdout solutions into proposer context).
   - If touching any file >40 KB (e.g. rule_store.py), output a read-only /how trace first.

2. Engineering Discipline (Pocock x Tan x Karpathy):
   - Matt Pocock: Grill any ambiguity against docs/GLOSSARY.md & ADRs first -> vertical-slice TDD (<=1-3 prod files, <=450L each) -> dual-axis review (spec adherence + repo standards).
   - Lauren Tan (pstack): Evidence before confidence — define an executable runtime Done Check + deliberate break/leak test; turn every caught failure into a permanent test/rule; concise zero-slop report.
   - Andrej Karpathy: Context = RAM; 100% Python 3.11+ stdlib core; tight Proposer -> Independent Eval -> Selector loop; scoped diffs.
   - Progressive Self-Dogfooding: Verify the previous phase's output is actively used here, and that this ticket's changes are visibly observable in crsi-ui / crsi-status immediately.

3. Plan, Approve & Execute:
   - Run crsi-sim advise --target <files> --rationale "<plan>", post exact file/change/test plan, and WAIT for explicit human "Approved" before editing.
   - Route edits via crsi-run snapshot (1-2 existing files) or crsi-run worktree start --reuse-verified-head (new/3+ files).
   - Preserve CRSI_HOME/CRSI_CONTROLLER_DIR isolation, strict null telemetry, and honest evidence tiers (never relabel automated runs as human_trial).

4. Mandatory Verification, Safety Nets, Push & Stop:
   - Run: python eval_suite/eval.py (includes tests/test_arch_safety_nets.py), ruff check crsi_kit eval_suite tests examples, python -m crsi_kit.harness_eval --project-dir ., plus this ticket's end-to-end runtime Done Check (prove real CLI/runtime wiring — no dead flags).
   - Report build_arch_graph('.') delta (circular_pair_count must stay <= 7; aim lower; every aegl_*.py <= 450L).
   - Update BOTH docs/plans/ACTIVE_PLAN.json (AEGL-<phase>.<ticket>) AND the roadmap status table in docs/plans/AEGL_PHASED_EXECUTION_PLAN.md (| A0 |..| A6 |) so crsi-ui Progress Map stays 100% synced.
   - Commit code + tests + docs + sim_ledger.json + SIM_LEDGER.md + updated ACTIVE_PLAN.json + roadmap table.
   - Push to GitHub (git push origin main) and poll live GitHub Actions until ALL 8/8 CI jobs pass (conclusion=success). Do NOT proceed to the next ticket if any check fails.
   - STOP and deliver:
     (a) Required Per-Phase Report (Section 6 of proposal),
     (b) Next-Step Reminder (what to inspect live in crsi-ui + Pocock/Tan/Karpathy checklist status + EXACT Model & Thinking Effort to select for the next window from the Per-Ticket Schedule), and
     (c) copy-pasteable Handoff Prompt for the next ticket in a fresh window (explicitly naming the next ticket's required Model, Thinking Effort, and Context Budget at the top).
```

### B. Ready-To-Run First Window Handoff Prompt (Ticket `0.1` — Historical Archive)
```text
REQUIRED WINDOW SETUP (SELECT BEFORE RUNNING):
- Model: Gemini Neon
- Thinking Effort: High
- Context Budget: Smart Zone <= 50K tokens (stop & hand off at ~100K)

You are executing AEGL Ticket 0.1 (Activate AEGL, Reconcile Drift & Commit Approved Master Plan) in Learning_RSI.

1. Orient first (read-only):
   - Read AGENTS.md, docs/plans/ACTIVE_PLAN.json, docs/HORIZON1_PROGRESS_SNAPSHOT.md, and docs/plans/plans_PROPOSED_AUTOMATED_EVIDENCE_GATED_LEARNING.md.
   - Read the finalized v2.1 master plan artifact (archived; committed at docs/plans/AEGL_PHASED_EXECUTION_PLAN.md).
   - Run: crsi-status --query "AEGL Phase 0.1 activation ADR-0005" --context-budget 800; git status --short

2. Scope (docs & roadmap activation only — 0 production code edits):
   - Save the finalized v2.1 master plan into docs/plans/AEGL_PHASED_EXECUTION_PLAN.md (with clean relative repo links and zero personal absolute paths so tests/test_hygiene.py passes 100%).
   - Draft docs/adr/0005-aegl-activation-and-automated-verification.md ratifying:
     (a) immediate activation of AEGL in docs/plans/ACTIVE_PLAN.json (pointing next to AEGL Ticket 0.2 — Gemini Neon High),
     (b) automated + human-verified closure of Plan 10.4 & remaining Plan 11.4 inside AEGL Phase 5 with strict honest evidence-tier separation (never relabeling automated runs as human_trial),
     (c) Plan 12 unlocking explicitly after human Go/No-Go approval of AEGL Phase 5.2, and
     (d) honest reconciliation of the 204 -> 206 SIM count drift + committing docs/plans/plans_PROPOSED_AUTOMATED_EVIDENCE_GATED_LEARNING.md cleanly.
   - Apply Matt Pocock (align to docs/GLOSSARY.md & ADRs), Lauren Tan / pstack (explicit Done Check proving crsi-status shows AEGL 0.2 and hygiene passes), and Andrej Karpathy (RAM-style minimal reads, zero silent drift).
   - Run crsi-sim advise, post your exact file/change/test plan, and WAIT for explicit human "Approved" before editing any file.

3. Verification, Push & Stop:
   - Route changes via crsi-run worktree start --reuse-verified-head --fast-eval-cmd "python eval_suite/eval.py --fast-only" --eval-cmd "python eval_suite/eval.py".
   - Verify: python eval_suite/eval.py (5/5), ruff check crsi_kit eval_suite tests examples (0), python -m crsi_kit.harness_eval --project-dir . (6/6), and confirm crsi-status shows AEGL Ticket 0.2 as active.
   - Commit code/docs + sim_ledger.json + SIM_LEDGER.md, run git push origin main, and watch ALL 8/8 GitHub Actions CI jobs finish with conclusion=success.
   - STOP and output:
     (a) Required Per-Phase Report (Section 6 of proposal),
     (b) Next-Step Reminder telling the user what to verify and explicitly stating the next window's Model + Thinking Effort (Ticket 0.2: Gemini Neon High, <= 60K tokens), and
     (c) a ready-to-paste Handoff Prompt for Ticket 0.2 in a fresh window.
```

---

## 8. Final Sign-Off Record (Locked `2026-12-20`)

- **Plan 12 Unlock Rule:** Unlocks after **AEGL Phase `5.2`** human Go/No-Go sign-off on the automated `10.4` / `11.4` / `11.6` verification bundle.
- **Execution Mode:** Fresh window per ticket; every guiding agent & handoff prompt explicitly declares the exact **Model + Thinking Effort + Context Budget** (Section 2 Per-Ticket Schedule).
- **Activation Record:** Activated in `Learning_RSI` via `docs/adr/0005-aegl-activation-and-automated-verification.md` (Ticket `0.1`); active pointer advanced to `AEGL-0.2`.
