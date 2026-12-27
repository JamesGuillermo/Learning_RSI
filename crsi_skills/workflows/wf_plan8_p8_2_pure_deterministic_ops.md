# Workflow Skill: wf_plan8_p8_2_pure_deterministic_ops

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0167
- **Gist Refs:** GIST-0041, GIST-0044, GIST-0010, GIST-0040, GIST-0045

## Summary
Verified workflow for PLAN8_P8_2_PURE_DETERMINISTIC_OPS: Fix SIM-0166: keep allow_blocking_failures=True default in is_eval_result_cacheable so deterministic exit_code=0 contract checks (test_v082_phase2) stay cacheable while rejecting t

## When To Use
When resolving PLAN8_P8_2_PURE_DETERMINISTIC_OPS touching crsi_kit/eval_cache.py, crsi_kit/plan_store.py, crsi_kit/sim_store.py, tests/tes

## Steps
1. Fix SIM-0166: keep allow_blocking_failures=True default in is_eval_result_cacheable so deterministic exit_code=0 contract checks (test_v082_phase2) stay cacheable while rejecting t

## Avoid (Paired Rejected Pitfalls)
- Plan 8 Phase 8.2: Extract pure deterministic operations with backward-compatible wrappers in eval_cache.py (is_eval_result_cacheable, build_eval_cache_key_payload), plan_store.py (
- nonzero_exit_code
- unit_tests: 1/65 module(s) failed (56.3s): test_v082_phase2.py: exit=1 (0.9s): Ran 1 test in 0.627s | | FAILED (failur…
