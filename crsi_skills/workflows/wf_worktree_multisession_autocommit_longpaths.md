# Workflow Skill: wf_worktree_multisession_autocommit_longpaths

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0248
- **Gist Refs:** GIST-0094, GIST-0097, GIST-0009, GIST-0011, GIST-0079

## Summary
Verified workflow for WORKTREE_MULTISESSION_AUTOCOMMIT_LONGPATHS: Zero-cycle leaf module crsi_kit/worktree_sessions.py with named multi-session worktrees (--session, --owned-paths), scoped --auto-commit via git commit --only, and Windows -c

## When To Use
When resolving WORKTREE_MULTISESSION_AUTOCOMMIT_LONGPATHS touching crsi_kit/controller_store.py, crsi_kit/git_isolation.py, crsi_kit/loop_cli.py, c

## Steps
1. Zero-cycle leaf module crsi_kit/worktree_sessions.py with named multi-session worktrees (--session, --owned-paths), scoped --auto-commit via git commit --only, and Windows -c core.

## Avoid (Paired Rejected Pitfalls)
- Add Windows -c core.longpaths=true in _run_git, opt-in --auto-commit via git commit --only on verified paths + SIM ledger, and named multi-session worktrees (--session, --owned-pat
- Extract named multi-session worktree helpers, owned-path overlap/scope guards, and scoped git commit --only auto-commit into crsi_kit/worktree_sessions.py (staying under module_siz
- Modular worktree_sessions.py with named multi-session worktrees (--session, --owned-paths), scoped --auto-commit via git commit --only, and Windows -c core.longpaths=true in _run_g
- Add crsi_kit/worktree_sessions.py with named multi-session worktrees (--session, --owned-paths), scoped --auto-commit via git commit --only, and Windows -c core.longpaths=true in _
- Zero-cycle leaf module crsi_kit/worktree_sessions.py with named multi-session worktrees (--session, --owned-paths), scoped --auto-commit via git commit --only, and Windows -c core.
- nonzero_exit_code
- module_size_ratchet: module size cap exceeded: controller_store.py (796 > 732 lines), git_isolation.py (1481 > 1290 lin…
- unit_tests: 7/101 module(s) failed (123.0s): test_aegl_quarantine_adversarial.py: exit=1 (1.5s): Ran 8 tests in 1.046s …
