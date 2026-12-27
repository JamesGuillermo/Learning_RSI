# Workflow Skill: wf_aegl_p1_1_thin_live_feed

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0213
- **Gist Refs:** GIST-0075, GIST-0046, GIST-0009, GIST-0015, GIST-0057

## Summary
Verified workflow for AEGL_P1_1_THIN_LIVE_FEED: Keep both aegl_feed.py (426L <= 450L) and proof_ui.js (435L < 450L) within strict module/frontend line caps while wiring fail-closed /api/proof/aegl-feed and Proof tab AEGL Live Ev

## When To Use
When resolving AEGL_P1_1_THIN_LIVE_FEED touching crsi_kit/aegl_feed.py, crsi_kit/ui_assets/proof_ui.js, crsi_kit/ui_proof.py, doc

## Steps
1. Keep both aegl_feed.py (426L <= 450L) and proof_ui.js (435L < 450L) within strict module/frontend line caps while wiring fail-closed /api/proof/aegl-feed and Proof tab AEGL Live Ev

## Avoid (Paired Rejected Pitfalls)
- Add fail-closed crsi_kit/aegl_feed.py (<=450L stdlib), wire GET /api/proof/aegl-feed in ui_proof.py and AEGL Live Evidence panel in proof_ui.js inside Proof & Governance tab with s
- Compact crsi_kit/aegl_feed.py from 533L down to 426L (under 450L cap) to resolve SIM-0211 module_size_ratchet while preserving fail-closed JSON/JSONL parsing, strict null telemetry
- nonzero_exit_code
- module_size_ratchet: module size cap exceeded: aegl_feed.py (533 > 500 lines)
- unit_tests: 1/85 module(s) failed (63.7s): test_plan11_proof_ui_frontend.py: exit=1 (0.7s): Ran 8 tests in 0.287s | | …
