# Workflow Skill: wf_plan11_phase11_2a_proof_ui_api

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0185
- **Gist Refs:** GIST-0031, GIST-0090, GIST-0003, GIST-0014, GIST-0080

## Summary
Verified workflow for PLAN11_PHASE11_2A_PROOF_UI_API: Plan 11 Phase 11.2a: Add crsi_kit/ui_proof.py (446 lines) + ui_server.py/ui_dashboard.py wiring + tests/test_plan11_proof_ui_api.py, and fix Plan 11 active status wording in PLAN_0

## When To Use
When resolving PLAN11_PHASE11_2A_PROOF_UI_API touching crsi_kit/ui_dashboard.py, crsi_kit/ui_proof.py, crsi_kit/ui_server.py, docs/plan

## Steps
1. Plan 11 Phase 11.2a: Add crsi_kit/ui_proof.py (446 lines) + ui_server.py/ui_dashboard.py wiring + tests/test_plan11_proof_ui_api.py, and fix Plan 11 active status wording in PLAN_0

## Avoid (Paired Rejected Pitfalls)
- Plan 11 Phase 11.2a: Add crsi_kit/ui_proof.py (446 lines) and wire ui_server.py/ui_dashboard.py for validated Proof Scorecard APIs (strict log allowlist), zero-mutation fail-closed
- nonzero_exit_code
- unit_tests: 1/78 module(s) failed (67.8s): test_arch_graph_ui.py: exit=1 (1.2s): Ran 5 tests in 0.682s | | FAILED (fai…
