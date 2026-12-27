# Workflow Skill: wf_plan1_phase13_eval_templates

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0121
- **Gist Refs:** GIST-0010, GIST-0011, GIST-0045, GIST-0008, GIST-0009

## Summary
Verified workflow for PLAN1_PHASE13_EVAL_TEMPLATES: Resolve SIM-0120: upgrade crsi-init evaluator template and eval_suite/eval.py to strict crsi.eval.v1 JSON AND align test_v092_eval_speed.py and test_v092_verification_gate.py asser

## When To Use
When resolving PLAN1_PHASE13_EVAL_TEMPLATES touching crsi_kit/init_project.py, eval_suite/eval.py, tests/test_evaluator_contract.py,

## Steps
1. Resolve SIM-0120: upgrade crsi-init evaluator template and eval_suite/eval.py to strict crsi.eval.v1 JSON AND align test_v092_eval_speed.py and test_v092_verification_gate.py asser

## Avoid (Paired Rejected Pitfalls)
- Upgrade crsi-init generated evaluator template and repo self-evaluator eval_suite/eval.py to emit strict crsi.eval.v1 JSON, keeping init_project.py within 811-line cap and preservi
- unit_tests: 1/40 module(s) failed (48.5s): test_v092_eval_speed.py: exit=1 (1.4s): Ran 2 tests in 1.070s | | FAILED (f…
