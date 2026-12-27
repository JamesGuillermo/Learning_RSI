# Workflow Skill: wf_v085_phase2_crash_consistency

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0057
- **Gist Refs:** GIST-0009, GIST-0031, GIST-0041, GIST-0011, GIST-0013

## Summary
Verified workflow for V085_PHASE2_CRASH_CONSISTENCY: Preserve status.py compatibility by keeping corrupt strictly for malformed/missing JSON while flagging unverified workspace state tampered+incomplete, alongside per-session backup

## When To Use
When resolving V085_PHASE2_CRASH_CONSISTENCY touching crsi_kit/controller_store.py, crsi_kit/git_isolation.py, crsi_kit/loop_runner.py

## Steps
1. Preserve status.py compatibility by keeping corrupt strictly for malformed/missing JSON while flagging unverified workspace state tampered+incomplete, alongside per-session backup

## Avoid (Paired Rejected Pitfalls)
- Use per-session controller backup dirs with post-commit pruning, controller-first commit ordering with rollback in snapshot_baseline and create_worktree_session, incomplete-state s
- unit_tests: exit=1 (57.5s): Ran 87 tests in 56.971s | | FAILED (failures=1)
