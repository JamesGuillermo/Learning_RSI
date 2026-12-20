# ADR 0005: AEGL Activation, Automated Horizon-1 Verification & Drift Reconciliation

- **Status:** Accepted (Ratified by Human — AEGL Ticket `0.1` `[DOCS / HUMAN GATE]`)
- **Date:** 2026-12-20
- **Plan Reference:** `docs/plans/AEGL_PHASED_EXECUTION_PLAN.md` (Ticket `0.1`)
- **Source Proposal:** `docs/plans/plans_PROPOSED_AUTOMATED_EVIDENCE_GATED_LEARNING.md`
- **Prior Roadmap References:** `docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md`, `docs/HORIZON1_PROGRESS_SNAPSHOT.md`, `docs/GLOSSARY.md`, `docs/adr/0001..0004`
- **Scope:** Roadmap sequencing, evidence-tier governance, active pointer activation, and repository state reconciliation (`0` production code changes)

---

## 1. Context

At commit `c1aee4b` (`2026-12-20`), Horizon-1 engineering and remote CI verification reached `8/8` GitHub Actions green (run `50567972536`, commit `38e09c8`, `478` unit tests, `0` Ruff errors, `204` SIM entries). Immediately afterward, commit `c0e1a94` upgraded `CRSI_80_20_FEYNMAN_GUIDE.html` (`SIM-0205`, `SIM-0206`), bringing `sim_ledger.json` to `206` entries (`167` Accepted, `36` Rejected, `3` Baseline) while `docs/HORIZON1_PROGRESS_SNAPSHOT.md` still cited `204` entries.

Meanwhile, `docs/plans/ACTIVE_PLAN.json` remained parked on `Plan 10.4` (manual blind human audit rubric scoring), with `Plan 11.4` partial (`2/8` genuine human `T02` sessions) and `Plan 11.6` (Horizon-1 Go/No-Go) pending before unlocking `Plan 12`.

The maintainer reviewed the **Automated Evidence-Gated Learning (AEGL)** proposal (`docs/plans/plans_PROPOSED_AUTOMATED_EVIDENCE_GATED_LEARNING.md`) and finalized the progressive self-dogfooding execution roadmap (`docs/plans/AEGL_PHASED_EXECUTION_PLAN.md`, v2.1) to build a bounded, reproducible, evidence-gated memory loop and use its verified pipeline to close `Plan 10.4` and the remaining `Plan 11.4` tasks automatically for human verification — without blocking progress on manual scoring upfront and without compromising scientific or epistemic honesty.

---

## 2. Decisions Ratified

### 2.1 Immediate AEGL Activation in `ACTIVE_PLAN.json`
- Activate **Automated Evidence-Gated Learning (AEGL)** immediately as the active execution track.
- Commit the finalized v2.1 execution plan at `docs/plans/AEGL_PHASED_EXECUTION_PLAN.md`, including a 6-column **Master Roadmap & Architecture-Map Status Tracker** (Section 0) so `crsi_kit/arch_graph.py` renders the unified Horizon-1 + AEGL + Plan 12 roadmap live in `crsi-ui` with `0` production or test code edits.
- Update `docs/plans/ACTIVE_PLAN.json` (conforming to `crsi_kit/plan_store.py` schema) to point directly to `docs/plans/AEGL_PHASED_EXECUTION_PLAN.md`, `current_phase: "AEGL-0.2"` (`AEGL Ticket 0.2: Reuse Inventory, /how Trace & Frozen Preregistration (Gemini Neon High)`), `status: "pending"`.
- **Collision-Free Phase-ID Convention:** AEGL active-plan pointers use `AEGL-<phase>.<ticket>` (`AEGL-0.2`, `AEGL-1.1`, ..., `AEGL-6.2`) so `crsi_kit/arch_graph.py` (`Plan {active_major}`) maps cleanly to `Plan AEGL-0`..`Plan AEGL-6` without colliding with completed Horizon-1 `Plan 0`–`Plan 11` assertions in `tests/test_arch_graph_ui.py`.
- Enforce the one-ticket-per-fresh-window discipline, mandatory `crsi-run` self-hosting, local verification (`eval_suite/eval.py` `5/5`, `ruff` `0`, `harness_eval` `6/6`), and `8/8` remote CI green before advancing any ticket.

### 2.2 Automated + Human-Verified Closure of `Plan 10.4` & Remaining `Plan 11.4` in AEGL Phase 5 (Strict Evidence-Tier Separation)
- Re-sequence closure of legacy `Plan 10.4` (blind rubric scoring of `examples/cognitive_transfer_bench/plan10_results/`) and the deferred `Plan 11.4` tasks (`T03`, `T06`, `T12`, plus `T02` parity check) into **AEGL Phase 5 (`5.1`–`5.2`)**, executed through the verified AEGL paired-trial and blinded-audit pipeline and presented for explicit human verification.
- **Non-Negotiable Evidence-Tier Separation (Zero Label Laundering):** Every report, scorecard export, and Studio UI badge MUST keep evidence tiers strictly distinct, aligning `docs/GLOSSARY.md` and the AEGL proposal taxonomy:

| AEGL / Closure Label | Glossary Mapping (`docs/GLOSSARY.md`) | Establishes | Strictly Forbidden |
| :--- | :--- | :--- | :--- |
| `mechanism_test` | `mechanism_test` | Deterministic harness, isolation, firewall, or hygiene mechanics. | Claiming live agent effectiveness. |
| `retrieval_diagnostic` | `mechanism_test` / `dev_signal` | Fixed-query memory ranking / surfacing behavior. | Claiming end-to-end task completion improvement. |
| `agent_dev_signal` | `dev_signal` | Live agent behavior on a frozen development split. | Claiming held-out generalization. |
| `independent_agent_qa` *(+ `human_verified: true` after sign-off)* | Isolated blinded automated rubric QA | Blinded independent AI-judge scoring of `Plan 10.4` packets with zero arm-mapping visibility before unblinding. | Relabeling as `human_trial` or `paired_human_trial`. |
| `held_out_agent_trial` *(+ `human_verified: true` after sign-off)* | `held_out_single_run` / `held_out_repeated_runs` | Paired automated live-agent outcomes on frozen unseen tasks (including deferred `Plan 11.4` `T03`/`T06`/`T12`). | Merging into or relabeling as `human_trial` / `paired_human_trial`. |
| `human_trial` | `paired_human_trial` | Genuine observed human-in-the-loop sessions (`2/8` existing `T02` rows: `SIM-0188`, `SIM-0191`). | Fabricating, inferring, or backfilling via automation. |

- Dual-channel telemetry remains strictly enforced per `docs/GLOSSARY.md`: unexposed provider `actual_tokens` and `actual_cost_usd` stay `null`; estimates are labeled estimates.

### 2.3 Explicit `Plan 12` Unlock Gate (AEGL Phase `5.2`)
- **Plan 12** (Horizon-2 multi-project LCOS control plane, MCP hub, local LLM, gated vectors) remains **strictly locked** until explicit human Go/No-Go sign-off on the **AEGL Phase `5.2`** Horizon-1 Closure Bundle (`Plan 10.4` automated blinded audit + `Plan 11.4` automated remainder alongside separate `2/8` human rows + `Plan 11.6` scorecard + AEGL Phases `1–4` evidence).
- Bounded autonomy invariants remain permanent: no autonomous edits to executable code, evaluators, trust boundaries (`ADR 0001`), memory authority (`ADR 0002`), scope quarantine (`ADR 0003`), `/how` advisory policy (`ADR 0004`), or benchmark truth; no automatic `v1.0.0` Git tags, releases, or pushes without explicit human approval.

### 2.4 Honest Reconciliation of Drift & Repository Artifacts
- **SIM Count Reconciliation (`204 → 206`):** Preserve the historical `c1aee4b` / `38e09c8` checkpoint facts in `docs/HORIZON1_PROGRESS_SNAPSHOT.md` verbatim and append an explicit reconciliation section noting that commit `c0e1a94` added `SIM-0205` and `SIM-0206` (bringing the pre-AEGL baseline ledger to `206` entries: `167` Accepted, `36` Rejected, `3` Baseline) before AEGL Ticket `0.1`'s own `crsi-run` entries.
- **Source Proposal Commit:** Commit `docs/plans/plans_PROPOSED_AUTOMATED_EVIDENCE_GATED_LEARNING.md` cleanly into Git as the provenance-preserving source proposal, with a single minimal punctuation adjustment on line 52 (changing the slash-delimited "memory / home / controller state" phrase to "memory, home, and controller state") so `tests/test_hygiene.py`'s `unix_home_path` scanner passes without weakening any security/privacy rule.
- **Layer C Log Sync:** Commit pending `CONVERSATION_LOG.md` updates cleanly alongside `sim_ledger.json` and `SIM_LEDGER.md`.

---

## 3. Rationale

- **Removes manual bottleneck without sacrificing rigor:** Re-sequencing `10.4` and remaining `11.4` execution into AEGL Phase 5 lets the repository verify its own memory-gating infrastructure first, then produce reproducible, auditable artifacts for human review rather than manual scoring overhead.
- **Preserves scientific and operational integrity:** Keeping `human_trial` (`2/8` `T02` rows) strictly separate from `independent_agent_qa` and `held_out_agent_trial` preserves full honesty while allowing automated verification to proceed cleanly.
- **Eliminates silent state drift:** Synchronizing `ACTIVE_PLAN.json`, `HORIZON1_PROGRESS_SNAPSHOT.md`, `AEGL_PHASED_EXECUTION_PLAN.md`, and the source proposal ensures `crsi-status` hands off unambiguously to `AEGL-0.2` and `crsi-ui`'s Architecture Map reflects the active roadmap accurately.

---

## 4. Consequences

- **Positive:** Immediate clarity in `crsi-status` (`ACTIVE_PLAN.json` → `AEGL-0.2`), live Architecture Map rendering in `crsi-ui`, zero privacy-hygiene regressions, explicit `Plan 12` unlock contract, and a single auditable trail linking Horizon-1 completion to AEGL.
- **Trade-offs & Boundaries:** `Plan 10.4`, remaining `Plan 11.4`, and `Plan 11.6` remain explicitly `[~]` / pending until AEGL Phase `5.2` human sign-off; Ticket `0.1` introduces `0` production code changes and makes no efficacy claim (evidence tier: `mechanism_test` / roadmap governance only).
