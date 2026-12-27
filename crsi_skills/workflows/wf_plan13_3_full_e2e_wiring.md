# Workflow Skill: wf_plan13_3_full_e2e_wiring

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0257
- **Gist Refs:** GIST-0009, GIST-0099, GIST-0011, GIST-0045, GIST-0087

## Summary
Verified workflow for PLAN13_3_FULL_E2E_WIRING: Plan 13 Wave 3 (13.3) v2: wire handoff.py, skill_cli.py, mcp_skill_ops.py, skill_dashboard.py, skills_panel.js, CLI/MCP/loop_runner/UI/global-rules with ENFORCE_WAVE3_REACHABILITY=

## When To Use
When resolving PLAN13_3_FULL_E2E_WIRING touching crsi_kit/handoff.py, crsi_kit/init_project.py, crsi_kit/loop_runner.py, crsi_kit

## Steps
1. Plan 13 Wave 3 (13.3) v2: wire handoff.py, skill_cli.py, mcp_skill_ops.py, skill_dashboard.py, skills_panel.js, CLI/MCP/loop_runner/UI/global-rules with ENFORCE_WAVE3_REACHABILITY=

## Avoid (Paired Rejected Pitfalls)
- Plan 13 Wave 3 (13.3): add handoff.py, skill_cli.py, mcp_skill_ops.py, skill_dashboard.py, skills_panel.js; wire CLI, MCP, loop_runner post-eval hook, crsi-ui, global rule template
- nonzero_exit_code
- unit_tests: 1/107 module(s) failed (82.8s): test_plan12_mcp_server.py: exit=1 (2.3s): Ran 9 tests in 1.790s | | FAILED…
