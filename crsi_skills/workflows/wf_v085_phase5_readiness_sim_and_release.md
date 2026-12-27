# Workflow Skill: wf_v085_phase5_readiness_sim_and_release

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0062
- **Gist Refs:** GIST-0013, GIST-0014, GIST-0051, GIST-0003, GIST-0004

## Summary
Verified workflow for V085_PHASE5_READINESS_SIM_AND_RELEASE: Fix Web Studio readiness check to assert 401 on unauthenticated GET /api/state (403 on spoofed Host/Origin, 200 with token), complete 52-check readiness_sim, bump version to 0.8.5

## When To Use
When resolving V085_PHASE5_READINESS_SIM_AND_RELEASE touching README.md, SIMPLE_GUIDE.md, STEP_BY_STEP_PLAYBOOK.md, crsi_kit/__init__.py, exam

## Steps
1. Fix Web Studio readiness check to assert 401 on unauthenticated GET /api/state (403 on spoofed Host/Origin, 200 with token), complete 52-check readiness_sim, bump version to 0.8.5,

## Avoid (Paired Rejected Pitfalls)
- Add 4 v0.8.5 hardening checks to readiness_sim (48->52), bump crsi-kit version to 0.8.5, and update README, SIMPLE_GUIDE, and STEP_BY_STEP_PLAYBOOK
- readiness_sim: exit=1 (26.2s): VERDICT: NEEDS FIXES BEFORE ROLLOUT | --------------------------------------------------…
