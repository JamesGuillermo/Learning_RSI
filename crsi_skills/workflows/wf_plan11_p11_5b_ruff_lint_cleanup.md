# Workflow Skill: wf_plan11_p11_5b_ruff_lint_cleanup

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0199
- **Gist Refs:** GIST-0066, GIST-0031, GIST-0009, GIST-0011, GIST-0044

## Summary
Verified workflow for PLAN11_P11_5B_RUFF_LINT_CLEANUP: Resolve all 151 CI-blocking ruff lint errors across 17 files while keeping crsi_kit/arch_graph.py < 300 lines, examples/real_transfer_trial/plan11_human_trial.py < 450 lines, and c

## When To Use
When resolving PLAN11_P11_5B_RUFF_LINT_CLEANUP touching crsi_kit/arch_graph.py, crsi_kit/controller_store.py, crsi_kit/eval_contract.py,

## Steps
1. Resolve all 151 CI-blocking ruff lint errors across 17 files while keeping crsi_kit/arch_graph.py < 300 lines, examples/real_transfer_trial/plan11_human_trial.py < 450 lines, and c

## Avoid (Paired Rejected Pitfalls)
- Resolve all 151 CI-blocking ruff lint errors across 17 files (5 crsi_kit, 5 examples, 7 tests) while preserving backward-compat re-exports, module_size_ratchet caps (controller_sto
- nonzero_exit_code
- unit_tests: 2/84 module(s) failed (72.2s): test_arch_graph_ui.py: exit=1 (1.2s): Ran 5 tests in 0.658s | | FAILED (fai…
