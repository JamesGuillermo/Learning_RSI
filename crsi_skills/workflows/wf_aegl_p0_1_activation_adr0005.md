# Workflow Skill: wf_aegl_p0_1_activation_adr0005

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0209
- **Gist Refs:** GIST-0072, GIST-0095, GIST-0080, GIST-0003, GIST-0060

## Summary
Verified workflow for AEGL_P0_1_ACTIVATION_ADR0005: Resolve SIM-0208 arch_graph collision without touching code/tests: use AEGL-0.2 phase prefix in ACTIVE_PLAN.json and add 6-column Horizon-1+AEGL Roadmap Status Table to AEGL_PHASED

## When To Use
When resolving AEGL_P0_1_ACTIVATION_ADR0005 touching docs/HORIZON1_PROGRESS_SNAPSHOT.md, docs/adr/0005-aegl-activation-and-automated-

## Steps
1. Resolve SIM-0208 arch_graph collision without touching code/tests: use AEGL-0.2 phase prefix in ACTIVE_PLAN.json and add 6-column Horizon-1+AEGL Roadmap Status Table to AEGL_PHASED

## Avoid (Paired Rejected Pitfalls)
- AEGL Ticket 0.1 (docs-only): ratify ADR-0005 activating AEGL in ACTIVE_PLAN.json (next: Ticket 0.2), commit finalized v2.1 AEGL_PHASED_EXECUTION_PLAN.md and hygiene-clean source pr
- Fix SIM-0207 hygiene violation by avoiding literal slash-delimited phrase quote in ADR-0005 while activating AEGL in ACTIVE_PLAN.json (next: Ticket 0.2), committing finalized v2.1
- privacy_hygiene_failed
- nonzero_exit_code
- privacy_hygiene: exit=1 (1.0s): Ran 2 tests in 0.903s | | FAILED (failures=1)
- unit_tests: 1/84 module(s) failed (64.5s): test_arch_graph_ui.py: exit=1 (1.1s): Ran 5 tests in 0.688s | | FAILED (fai…
