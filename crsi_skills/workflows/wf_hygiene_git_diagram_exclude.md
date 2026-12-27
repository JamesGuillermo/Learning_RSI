# Workflow Skill: wf_hygiene_git_diagram_exclude

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0107
- **Gist Refs:** GIST-0004, GIST-0095, GIST-0005, GIST-0010, GIST-0008

## Summary
Verified workflow for HYGIENE_GIT_DIAGRAM_EXCLUDE: Exclude git_diagram/ from privacy hygiene scan with --allow-eval-change

## When To Use
When resolving HYGIENE_GIT_DIAGRAM_EXCLUDE touching tests/test_hygiene.py

## Steps
1. Exclude git_diagram/ from privacy hygiene scan with --allow-eval-change

## Avoid (Paired Rejected Pitfalls)
- Exclude git_diagram/ from privacy hygiene scan to fix false-positive email matches on diagram.png and greptile.md
- test_tampered
