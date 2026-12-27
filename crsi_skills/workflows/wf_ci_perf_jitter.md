# Workflow Skill: wf_ci_perf_jitter

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0020
- **Gist Refs:** GIST-0093, GIST-0015, GIST-0034, GIST-0057, GIST-0059

## Summary
Verified workflow for CI_PERF_JITTER: Apply _CI_SCALE headroom on both Linux (2.0x) and Windows (2.5x) CI runners while keeping 1.0x strict locally

## When To Use
When resolving CI_PERF_JITTER touching examples/readiness_sim/run_readiness_sim.py

## Steps
1. Apply _CI_SCALE headroom on both Linux (2.0x) and Windows (2.5x) CI runners while keeping 1.0x strict locally

## Avoid (Paired Rejected Pitfalls)
- Scale CI performance budget only on Windows runners leaving Linux CI at tight 2.0s local cap
- AssertionError: 2.13s >= 2.00s budget
