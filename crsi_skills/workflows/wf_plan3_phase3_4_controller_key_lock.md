# Workflow Skill: wf_plan3_phase3_4_controller_key_lock

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0140
- **Gist Refs:** GIST-0016, GIST-0066, GIST-0004, GIST-0009, GIST-0011

## Summary
Verified workflow for PLAN3_PHASE3_4_CONTROLLER_KEY_LOCK: Guard cold-start controller.key creation in controller_store._load_or_create_hmac_key() with double-checked file_lock to prevent concurrent multi-project HMAC overwrite race (net -

## When To Use
When resolving PLAN3_PHASE3_4_CONTROLLER_KEY_LOCK touching crsi_kit/controller_store.py

## Steps
1. Guard cold-start controller.key creation in controller_store._load_or_create_hmac_key() with double-checked file_lock to prevent concurrent multi-project HMAC overwrite race (net -

## Avoid (Paired Rejected Pitfalls)
- Guard cold-start controller.key creation in controller_store._load_or_create_hmac_key() with double-checked file_lock to prevent concurrent multi-project HMAC overwrite race (net -
- nonzero_exit_code
- unit_tests: 1/47 module(s) failed (45.0s): test_arch_graph_ui.py: exit=1 (0.8s): Ran 5 tests in 0.457s | | FAILED (fai…
