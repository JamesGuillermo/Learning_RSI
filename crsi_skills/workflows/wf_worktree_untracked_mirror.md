# Workflow Skill: wf_worktree_untracked_mirror

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0022
- **Gist Refs:** GIST-0009, GIST-0014, GIST-0059, GIST-0094, GIST-0097

## Summary
Verified workflow for WORKTREE_UNTRACKED_MIRROR: Also copy git ls-files --others --exclude-standard into isolated worktrees at session start

## When To Use
When resolving WORKTREE_UNTRACKED_MIRROR touching crsi_kit/git_isolation.py

## Steps
1. Also copy git ls-files --others --exclude-standard into isolated worktrees at session start

## Avoid (Paired Rejected Pitfalls)
- Mirror only tracked git diff HEAD into isolated worktrees skipping untracked non-ignored files
- worktree_missing_untracked_files
