# LCOS / `crsi-kit` Glossary

- **Status:** Accepted (Ratified by Human — Plan 0, Phase `0.2`)
- **Date:** 2026-12-12
- **Plan Reference:** `docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md`

---

## Core System Terms

- **LCOS (Local Cognitive Operating System):** The target Horizon 1–2 architecture of `crsi-kit` — a local-first developer/researcher cognitive hub providing persistent memory, fail-closed verification, reversible execution, and human-auditable proof for coding agents.
- **CRSI (Continual Recursive Self-Improvement):** The disciplined loop of orienting from memory, planning, editing inside an isolated snapshot or git worktree, evaluating with independent gates, and recording accepted or rejected outcomes.
- **SIM (Self-Improvement Memory):** The append-only, evidence-backed ledger (`sim_ledger.json` + rendered `SIM_LEDGER.md`) recording every verified Accepted, Rejected, or Baseline run so agents do not repeat past failures.
- **Gist:** A concise, distilled abstract mental model, architectural decision, or open thread (`<=400` chars, free of raw transcripts or private paths) stored in the semantic memory layer.
- **Layer C (Conversation Journal):** The local-only, forward-only human conversation journal recording prompts, key insights, facts, and Pareto summaries. Never dumped wholesale into AI context; queried selectively by relevance when needed.

---

## Memory Taxonomy (CoALA 4x3)

- **Working Memory (`working`):** Short-lived active session state (active plan pointer, pending snapshot/worktree metadata, current task context).
- **Episodic Memory (`episodic`):** Time-ordered records of what happened — run telemetry, SIM ledger episodes, and private conversation turns.
- **Semantic Memory (`semantic`):** Distilled durable knowledge — ADRs, verified facts, and exploratory gists.
- **Procedural Memory (`procedural`):** Actionable rules and workflows promoted from verified SIM evidence (e.g., Learned Rules in `AGENTS.md`).
- **Scope — `project_private`:** Data strictly confined to a single local repository; never promoted globally without scrubbing, provenance, and explicit approval.
- **Scope — `user_profile`:** Local user-scoped preferences and history under `$CRSI_HOME`; never committed to project Git repositories.
- **Scope — `global_candidate`:** Sanitized cross-project memory candidate awaiting verification/human approval.
- **Scope — `global_verified`:** Approved, provenance-backed cross-project memory eligible for retrieval across repositories.
- **Canonical Source vs. Derived View:** Canonical sources are human-readable files (JSON, JSONL, Markdown) that own ground truth. Derived views (such as the SQLite FTS5 index) exist solely for fast retrieval and can be rebuilt bit-identically from canonical sources.

---

## Trust Boundary & Verification Terms

- **Fail-Closed Gate:** A verification or security check that rejects/aborts whenever input is missing, malformed, ambiguous, or its required backend is unavailable — never silently passing or downgrading.
- **Strict Evaluator Contract:** The default versioned JSON output schema required from evaluators (`schema`, finite `score` in `[0.0, 1.0]`, `passed`, `evaluator_type`, `eval_role`, `checks`, `blocking_failures`, `summary`).
- **Legacy Eval (`--legacy-eval`):** Opt-in, deprecation-warned compatibility mode (1 minor release window) permitting legacy exit-0 / `CRSI_SCORE` parsing.
- **Trusted Execution (`--trusted-exec`):** Explicit opt-in flag required when running evaluators without an OS filesystem/network sandbox (e.g., on Windows or for shell-dependent commands). Always logged with a visible warning.
- **OS Sandbox (`bwrap`):** Linux `bubblewrap` isolation backend providing empty tmpfs root, read-only system binds, workspace-only writes, `--unshare-all`, and `--die-with-parent`.

---

## Measurement, Evidence & Process Terms

- **Evidence Tier:** Mandatory label attached to every benchmark or verification claim:
  1. `mechanism_test` — Deterministic unit, integration, or hygiene check proving a mechanism works.
  2. `dev_signal` — Rapid iterative signal during development; not an independent benchmark claim.
  3. `held_out_single_run` — Single-attempt evaluation on held-out tasks (tagged descriptive / insufficient evidence).
  4. `held_out_repeated_runs` — Multi-attempt (2–3+ runs) evaluation on pre-registered held-out tasks across matched arms.
  5. `paired_human_trial` — Matched human-in-the-loop comparison trial.
- **Comparison Arms:**
  - **Arm A (No-CRSI / Zero-Memory Control):** Agent runs with zero CRSI memory reads, zero SIM/gist/rule injection, isolated `$CRSI_HOME`.
  - **Arm B (SQLite FTS5-Only):** Agent has access to plain FTS5 text search over artifacts without CRSI gates, promotion firewall, or structured SIM loop.
  - **Arm C (Full CRSI):** Full LCOS workflow with fail-closed evaluation, reversible execution, and CoALA memory retrieval.
- **Dual-Channel Telemetry:** Strict separation between provider-reported `actual_tokens` / `actual_cost_usd` (`null` if unavailable) and locally computed `estimated_tokens`.
- **Human Gate (`[HUMAN GATE]`):** A mandatory pause point in the backlog requiring explicit human review and approval before advancing or committing.
- **Scope Quarantine:** Explicit freeze of non-core directories (`experiments/latent_bridge/`, `non_coder_pack/`, `workflows/`) excluding them from Horizon-1 edits, refactors, and context retrieval without deleting files.
- **P-Stack `/no-prose` Audit:** Converting enforceable natural-language rules in agent instruction files into deterministic Python checks/tests and pruning prose that burns tokens without improving measured outcomes.
