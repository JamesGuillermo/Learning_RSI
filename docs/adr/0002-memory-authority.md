# ADR 0002: Memory Authority, Privacy Firewall, and Honest Telemetry

- **Status:** Accepted (Ratified by Human — Plan 0, Phase `0.2`)
- **Date:** 2026-12-12
- **Plan Reference:** `docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md` (Section 3 Defaults #3, #5; Plan 4)
- **Scope:** Horizon 1 (Plans 0–11)

---

## 1. Context

`crsi-kit` persists multiple memory artifacts (SIM ledgers, learned rules, gists, conversation journals, and a unified SQLite FTS5 search index). Without explicit authority boundaries, derived indexes risk diverging from canonical files, corrupt journal lines can vanish silently, private conversations can leak into Git or global stores, and missing token/cost telemetry can be misreported as `0`.

---

## 2. Decisions

### 2.1 Canonical Files vs. Derived SQLite Index

- **Canonical Source of Truth:** Human-readable repository/local files (JSON, JSONL, Markdown) are the sole authoritative stores.
- **Derived View Only:** The SQLite FTS5 index is strictly a derived, rebuildable retrieval cache. Rebuilding the SQLite index from canonical files MUST leave all canonical files bit-identical.
- **Non-Destructive Versioning:** Superseding a memory record uses explicit `superseded_by` links rather than destructive in-place deletion of history.
- **Fail-Loud Corruption Handling:** Store loaders (including `convo_store.py`) MUST never silently drop malformed JSON lines or rows missing required IDs. Corrupt lines MUST be reported with exact line numbers and quarantined non-destructively into a sidecar recovery artifact.

### 2.2 CoALA 4x3 Memory Taxonomy & Promotion Firewall

All memory records map onto four cognitive types and four privacy/sharing scopes:

- **Memory Types (4):**
  - `working` — Ephemeral active-session context, plans, and pending snapshots/worktrees.
  - `episodic` — Timestamped run outcomes, SIM ledger entries, and private conversation turns.
  - `semantic` — Distilled facts, ADRs, and exploratory gists.
  - `procedural` — SIM-backed learned rules and verified workflows.
- **Scopes (4, governed across 3 isolation tiers: local-only, candidate, verified-global):**
  - `project_private` — Strictly scoped to one local repository.
  - `user_profile` — Local user-level preferences and private history under `$CRSI_HOME`.
  - `global_candidate` — Scrubbed candidate knowledge awaiting verification/approval.
  - `global_verified` — Cross-project verified knowledge eligible for reuse.
- **Promotion Rule:** No `project_private` record may enter `global_verified` without (a) secret/PII scrubbing, (b) verifiable provenance linking back to verified SIM/evidence records, and (c) an explicit human approval gate.

### 2.3 Conversation Privacy Default (Default #5)

- Raw conversation journals (Layer C) are **strictly local-only** (`project_private` / `user_profile`).
- Raw conversation logs MUST **never** be auto-exported, synced to cloud storage, or committed to Git.
- Exporting conversation data requires an explicit user opt-in command that applies redaction/sanitization and documents redaction limits.
- All automated tests MUST enforce `CRSI_HOME` and `CRSI_CONTROLLER_DIR` isolation and never read, print, or export real user conversation logs.

### 2.4 Dual-Channel Token & Cost Telemetry (Default #3)

- **Provider-Reported Channel (`actual_tokens`, `actual_cost_usd`):** Populate only when directly exposed by the model provider or runtime. When unavailable, store `null` — **never** `0`, empty string, or a fabricated fallback.
- **Estimated Channel (`estimated_tokens`):** Kept strictly separate from provider-reported totals. Estimation error (`token_estimate_error`) is computed only when both channels exist and `actual_tokens > 0`.

---

## 3. Consequences

- **Positive:** Git-auditable canonical memory with zero vendor lock-in; corruption is surfaced immediately instead of silently degrading recall; private prompts and local paths stay off Git and out of cross-project memory; cost metrics remain scientifically honest.
- **Trade-offs:** Rebuilding derived indexes requires deterministic schema maintenance; cross-project promotion adds an explicit human approval step rather than automatic global sharing.
