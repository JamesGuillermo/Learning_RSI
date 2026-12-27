# Workflow Skill: wf_docs_worktree_multisession_autocommit

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0250
- **Gist Refs:** GIST-0094, GIST-0097, GIST-0006, GIST-0044, GIST-0002

## Summary
Verified workflow for DOCS_WORKTREE_MULTISESSION_AUTOCOMMIT: Document named multi-session worktrees (--session, --owned-paths), scoped --auto-commit, and Windows core.longpaths across README, compact AGENTS.md (passing >25% byte-reduction r

## When To Use
When resolving DOCS_WORKTREE_MULTISESSION_AUTOCOMMIT touching AGENTS.md, README.md, START_PROMPT.md, crsi_kit/init_project.py, docs/CRSI_80_20

## Steps
1. Document named multi-session worktrees (--session, --owned-paths), scoped --auto-commit, and Windows core.longpaths across README, compact AGENTS.md (passing >25% byte-reduction ra

## Avoid (Paired Rejected Pitfalls)
- Document named multi-session worktrees (--session, --owned-paths), scoped --auto-commit (git commit --only), and Windows core.longpaths across README.md, AGENTS.md, START_PROMPT.md
- nonzero_exit_code
- unit_tests: 1/101 module(s) failed (82.7s): test_plan8_no_prose_audit.py: exit=1 (1.3s): Ran 8 tests in 0.910s | | FAI…
