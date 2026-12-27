# Workflow Skill: wf_plan1_phase1_2_fail_closed_parser

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0119
- **Gist Refs:** GIST-0009, GIST-0011, GIST-0010, GIST-0008, GIST-0045

## Summary
Verified workflow for PLAN1_PHASE1_2_FAIL_CLOSED_PARSER: Fix test_risk_ml_and_harness quoting and test_worktree_and_cache --legacy-eval CLI flag so all 40/40 unit test modules and 65/65 readiness_sim checks pass with strict crsi.eval.v1

## When To Use
When resolving PLAN1_PHASE1_2_FAIL_CLOSED_PARSER touching crsi_kit/eval_contract.py, crsi_kit/git_isolation.py, crsi_kit/loop_cli.py, crsi

## Steps
1. Fix test_risk_ml_and_harness quoting and test_worktree_and_cache --legacy-eval CLI flag so all 40/40 unit test modules and 65/65 readiness_sim checks pass with strict crsi.eval.v1

## Avoid (Paired Rejected Pitfalls)
- Implement strict crsi.eval.v1 fail-closed parser in crsi_kit/eval_contract.py, wire explicit --legacy-eval opt-in with deprecation warning across loop_runner, loop_cli, and git_iso
- unit_tests: 2/40 module(s) failed (35.0s): test_risk_ml_and_harness.py: exit=1 (8.3s): Ran 8 tests in 8.057s | | FAILE…
