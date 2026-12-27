# Workflow Skill: wf_v090_harden_p1_reuse_verified_head

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0080
- **Gist Refs:** GIST-0009, GIST-0025, GIST-0013, GIST-0014, GIST-0094

## Summary
Verified workflow for V090_HARDEN_P1_REUSE_VERIFIED_HEAD: Add ignore_cleanup_errors=True for Windows git-tempdir teardown reliability alongside idempotent init_ledger, exported check_head_verification, and fail-closed --reuse-verified-hea

## When To Use
When resolving V090_HARDEN_P1_REUSE_VERIFIED_HEAD touching crsi_kit/git_isolation.py, crsi_kit/loop_runner.py, crsi_kit/sim_store.py, crsi_

## Steps
1. Add ignore_cleanup_errors=True for Windows git-tempdir teardown reliability alongside idempotent init_ledger, exported check_head_verification, and fail-closed --reuse-verified-hea

## Avoid (Paired Rejected Pitfalls)
- Export check_head_verification from status.py and add fail-closed --reuse-verified-head option to crsi-run worktree start (skipping redundant full baseline only when working tree i
- Make init_ledger truly idempotent (avoid rewriting updated_at in sim_ledger.json/SIM_LEDGER.md on no-op calls so worktree start/abort never dirties clean Git repos), export check_h
- unit_tests: exit=1 (142.0s): Ran 143 tests in 140.569s | | FAILED (failures=1)
- unit_tests: exit=1 (104.2s): Ran 143 tests in 103.399s | | FAILED (errors=1)
