# Workflow Skill: wf_plan07_phase73_how_map

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0161
- **Gist Refs:** GIST-0037, GIST-0014, GIST-0038, GIST-0090, GIST-0004

## Summary
Verified workflow for PLAN07_PHASE73_HOW_MAP: Implement Plan 7 Phase 7.3 /how advisory suggestion output in crsi_kit/how_map.py with 5-line register_how_args/dispatch_how_args hook in crsi_kit/status.py (staying under 1429-lin

## When To Use
When resolving PLAN07_PHASE73_HOW_MAP touching crsi_kit/how_map.py, crsi_kit/status.py, tests/test_plan7_how_map.py

## Steps
1. Implement Plan 7 Phase 7.3 /how advisory suggestion output in crsi_kit/how_map.py with 5-line register_how_args/dispatch_how_args hook in crsi_kit/status.py (staying under 1429-lin

## Avoid (Paired Rejected Pitfalls)
- Implement Plan 7 Phase 7.3 /how-style advisory human and agent suggestion output (crsi_kit/how_map.py + crsi-status --how CLI wiring + tests/test_plan7_how_map.py)
- nonzero_exit_code
- module_size_ratchet: module size cap exceeded: status.py (1441 > 1429 lines)
