# ADR 0003: Scope Quarantine Manifest (Horizon 1)

- **Status:** Accepted (Ratified by Human — Plan 0, Phase `0.4`)
- **Date:** 2026-12-12
- **Plan Reference:** `docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md` (Section 1 Rule 10; Plan 0, Phase `0.4`)
- **Scope:** Horizon 1 (Plans 0–11)

---

## 1. Context

The repository contains exploratory and companion directories outside the core Horizon-1 LCOS runtime (`crsi_kit/`), test suite (`tests/`), and self-evaluator (`eval_suite/`). Allowing Horizon-1 agents to edit, refactor, or index these non-core directories introduces unnecessary scope creep, distracts repository context retrieval (Plan 7), and risks unrelated regressions during core trust and measurement work.

---

## 2. Decision

The following three directories are formally **frozen and quarantined** for the duration of Horizon 1 (Plans 0–11):

| Quarantined Directory | Role / Contents | Horizon-1 Status |
| :--- | :--- | :--- |
| `experiments/latent_bridge/` | Experimental latent-space / math research prototypes | **Frozen — Non-Core** |
| `non_coder_pack/` | Non-coder starter templates and companion guides | **Frozen — Non-Core** |
| `workflows/` | Google Workspace companion workflow packs | **Frozen — Non-Core** |

### Quarantine Rules

1. **No Modifications or Refactors:** Horizon-1 agents MUST NOT edit, reformat, lint-fix, or refactor files inside the quarantined directories.
2. **Excluded From Context Retrieval:** Plan 7 (`repository_context.py`) and agent context selection MUST exclude these directories by default so they do not burn token budget or pollute relevance rankings.
3. **Excluded From Core Decomposition:** Plan 9 refactoring targets apply strictly to core `crsi_kit/` modules and never touch quarantined directories.
4. **Non-Destructive Freeze:** **No files are deleted** by this decision. Existing tests that reference quarantined math or packs remain intact and untouched unless explicitly changed by a separate human-approved decision.

---

## 3. Unfreeze Conditions

Any directory listed above may only be unfrozen, modified, migrated out of the repo, or deleted after:

- Reaching the **Plan 11 Go/No-Go Gate** (entering Horizon 2 / Plan 12), **or**
- An explicit human-approved ADR superseding `ADR 0003`.

---

## 4. Consequences

- **Positive:** Tighter Horizon-1 blast radius, cleaner context retrieval benchmarks in Plan 7, and zero wasted token spend on non-core packs.
- **Trade-offs:** Companion packs in `non_coder_pack/` and `workflows/` will remain at their `v0.9.2.1` state until Horizon 1 completes.
