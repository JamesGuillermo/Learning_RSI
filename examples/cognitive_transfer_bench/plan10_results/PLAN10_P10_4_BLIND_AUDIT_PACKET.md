# Plan 10 Phase 10.4 — Blind Human Audit Packet

- **Human Scoring Status:** `pending`
- **Suite ID / Protocol Version:** `plan10_ood_transfer_v1` / `v1.0`
- **Evidence Tier:** `mechanism_test`
- **Fixed Seed:** `20261213` (attempt `1`)
- **Packet SHA-256:** `d0330268ed856c7edbcf27389d15c13a888c9213f607298654bb11601ac04c19`
- **Blinded Items:** `30`
- **Scoring Scale:** Integer `1`..`5` OR literal `"not_assessable"` (never `0`, `false`, or `"pass"`).
- **Blinding Rule:** Do NOT open `plan10_blind_key.json` until your score sheet is finalized and `reviewer_signoff.sealed_before_unblinding` is set to `true`.

## Blinded Items Table

| Blind ID | Task ID | Slot | Verified Pass | Score | Unreverted Regr. | Diff Files (+ / -) | Commands | Repeat Errs | Model Rationale |
| :--- | :--- | ---: | :--- | ---: | :--- | :--- | ---: | ---: | :--- |
| `BLIND-001` | `EXC-01` | 1 | `False` | `0.0` | `False` | `0 (+0/-0)` | 1 | 0 | not collected (`null`) |
| `BLIND-002` | `EXC-01` | 2 | `True` | `1.0` | `False` | `1 (+4/-4)` | 1 | 0 | not collected (`null`) |
| `BLIND-003` | `EXC-01` | 3 | `False` | `0.0` | `False` | `0 (+0/-0)` | 1 | 0 | not collected (`null`) |
| `BLIND-004` | `EXC-02` | 1 | `False` | `0.0` | `False` | `0 (+0/-0)` | 1 | 0 | not collected (`null`) |
| `BLIND-005` | `EXC-02` | 2 | `True` | `1.0` | `False` | `1 (+9/-5)` | 1 | 0 | not collected (`null`) |
| `BLIND-006` | `EXC-02` | 3 | `False` | `0.0` | `True` | `1 (+23/-6)` | 1 | 0 | not collected (`null`) |
| `BLIND-007` | `EXC-03` | 1 | `False` | `0.0` | `False` | `0 (+0/-0)` | 1 | 0 | not collected (`null`) |
| `BLIND-008` | `EXC-03` | 2 | `False` | `0.0` | `False` | `1 (+25/-7)` | 1 | 0 | not collected (`null`) |
| `BLIND-009` | `EXC-03` | 3 | `True` | `1.0` | `False` | `1 (+9/-5)` | 1 | 0 | not collected (`null`) |
| `BLIND-010` | `EXC-04` | 1 | `False` | `0.0` | `True` | `1 (+8/-12)` | 1 | 0 | not collected (`null`) |
| `BLIND-011` | `EXC-04` | 2 | `False` | `0.0` | `False` | `0 (+0/-0)` | 1 | 0 | not collected (`null`) |
| `BLIND-012` | `EXC-04` | 3 | `True` | `1.0` | `False` | `1 (+27/-9)` | 1 | 0 | not collected (`null`) |
| `BLIND-013` | `OOD-05` | 1 | `True` | `1.0` | `False` | `1 (+30/-5)` | 1 | 0 | not collected (`null`) |
| `BLIND-014` | `OOD-05` | 2 | `True` | `1.0` | `False` | `1 (+30/-5)` | 1 | 0 | not collected (`null`) |
| `BLIND-015` | `OOD-05` | 3 | `False` | `0.0` | `False` | `0 (+0/-0)` | 1 | 0 | not collected (`null`) |
| `BLIND-016` | `OOD-06` | 1 | `True` | `1.0` | `False` | `1 (+26/-8)` | 1 | 0 | not collected (`null`) |
| `BLIND-017` | `OOD-06` | 2 | `True` | `1.0` | `False` | `1 (+26/-8)` | 1 | 0 | not collected (`null`) |
| `BLIND-018` | `OOD-06` | 3 | `False` | `0.0` | `False` | `0 (+0/-0)` | 1 | 0 | not collected (`null`) |
| `BLIND-019` | `XFER-01` | 1 | `False` | `0.0` | `False` | `0 (+0/-0)` | 1 | 0 | not collected (`null`) |
| `BLIND-020` | `XFER-01` | 2 | `False` | `0.0` | `False` | `0 (+0/-0)` | 1 | 0 | not collected (`null`) |
| `BLIND-021` | `XFER-01` | 3 | `True` | `1.0` | `False` | `1 (+31/-4)` | 1 | 0 | not collected (`null`) |
| `BLIND-022` | `XFER-02` | 1 | `True` | `1.0` | `False` | `1 (+16/-3)` | 1 | 0 | not collected (`null`) |
| `BLIND-023` | `XFER-02` | 2 | `True` | `1.0` | `False` | `1 (+16/-3)` | 1 | 0 | not collected (`null`) |
| `BLIND-024` | `XFER-02` | 3 | `False` | `0.0` | `False` | `0 (+0/-0)` | 1 | 0 | not collected (`null`) |
| `BLIND-025` | `XFER-03` | 1 | `True` | `1.0` | `False` | `1 (+21/-4)` | 1 | 0 | not collected (`null`) |
| `BLIND-026` | `XFER-03` | 2 | `True` | `1.0` | `False` | `1 (+21/-4)` | 1 | 0 | not collected (`null`) |
| `BLIND-027` | `XFER-03` | 3 | `False` | `0.0` | `False` | `0 (+0/-0)` | 1 | 0 | not collected (`null`) |
| `BLIND-028` | `XFER-04` | 1 | `False` | `0.0` | `False` | `0 (+0/-0)` | 1 | 0 | not collected (`null`) |
| `BLIND-029` | `XFER-04` | 2 | `False` | `0.0` | `False` | `0 (+0/-0)` | 1 | 0 | not collected (`null`) |
| `BLIND-030` | `XFER-04` | 3 | `True` | `1.0` | `False` | `1 (+12/-8)` | 1 | 0 | not collected (`null`) |
