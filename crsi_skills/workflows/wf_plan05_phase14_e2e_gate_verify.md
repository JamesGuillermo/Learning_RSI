# Workflow Skill: wf_plan05_phase14_e2e_gate_verify

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0125
- **Gist Refs:** GIST-0011, GIST-0045, GIST-0015, GIST-0092, GIST-0093

## Summary
Verified workflow for PLAN05_PHASE14_E2E_GATE_VERIFY: Add Phase 1.4 end-to-end crsi-run gate verification tests using loop_cli.main() in disposable fixtures (halving Windows subprocess contention while exercising real evaluator subpro

## When To Use
When resolving PLAN05_PHASE14_E2E_GATE_VERIFY touching tests/test_evaluator_contract.py

## Steps
1. Add Phase 1.4 end-to-end crsi-run gate verification tests using loop_cli.main() in disposable fixtures (halving Windows subprocess contention while exercising real evaluator subpro

## Avoid (Paired Rejected Pitfalls)
- Add Phase 1.4 end-to-end crsi-run gate verification tests in disposable fixtures covering strict fake exit-0 rejection/revert, deterministic passing/failing/llm_judge mapping, and
- Retry Phase 1.4 end-to-end crsi-run gate verification tests after unrelated transient parallel timeout flake in test_v085_phase1_snapshot_ordering.py (SIM-0122, verified 4/4 pass s
- Run Phase 1.4 end-to-end crsi-run gate verification tests uncached (resolving SIM-0122 transient parallel timeout flake and SIM-0123 cached replay)
- nonzero_exit_code
- unit_tests: 1/40 module(s) failed (45.0s): test_v085_phase1_snapshot_ordering.py: exit=1 (8.0s): Ran 4 tests in 7.473s …
- unit_tests: 1/40 module(s) failed (45.4s): test_v085_phase1_snapshot_ordering.py: exit=1 (7.6s): Ran 4 tests in 7.080s …
