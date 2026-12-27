# Workflow Skill: wf_plan5_phase52_command_wrapper

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0148
- **Gist Refs:** GIST-0031, GIST-0014, GIST-0026, GIST-0025, GIST-0003

## Summary
Verified workflow for PLAN5_PHASE52_COMMAND_WRAPPER: Resolve SIM-0147 line cap by compacting stdlib-only crsi_kit/control_wrapper.py to 425 lines (<450) with dataclass CommandObserverSession, extend control_observer.py (462 lines) wi

## When To Use
When resolving PLAN5_PHASE52_COMMAND_WRAPPER touching crsi_kit/control_observer.py, crsi_kit/control_wrapper.py, tests/test_plan5_comm

## Steps
1. Resolve SIM-0147 line cap by compacting stdlib-only crsi_kit/control_wrapper.py to 425 lines (<450) with dataclass CommandObserverSession, extend control_observer.py (462 lines) wi

## Avoid (Paired Rejected Pitfalls)
- Add fail-closed command_event schema fields to control_observer.py and implement stdlib-only non-interfering command wrapper in control_wrapper.py preserving exact stdout/stderr/ex
- nonzero_exit_code
- module_size_ratchet: module size cap exceeded: control_wrapper.py (524 > 500 lines)
