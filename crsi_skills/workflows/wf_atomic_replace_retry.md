# Workflow Skill: wf_atomic_replace_retry

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0016
- **Gist Refs:** GIST-0014, GIST-0004, GIST-0009, GIST-0011, GIST-0013

## Summary
Verified workflow for ATOMIC_REPLACE_RETRY: Raise atomic_write_text os.replace retries to 20 with linear backoff on PermissionError

## When To Use
When resolving ATOMIC_REPLACE_RETRY touching crsi_kit/sim_store.py

## Steps
1. Raise atomic_write_text os.replace retries to 20 with linear backoff on PermissionError

## Avoid (Paired Rejected Pitfalls)
- Use only 5 os.replace retries in atomic_write_text under Windows Defender lock contention
- PermissionError: os.replace
