# Workflow Skill: wf_win_ci_tsc_probe

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0014
- **Gist Refs:** GIST-0004, GIST-0005, GIST-0014, GIST-0016, GIST-0051

## Summary
Verified workflow for WIN_CI_TSC_PROBE: Move tsc from VERSION_PROBE_TOOLS to LOCATE_ONLY_TOOLS so crsi-status locates without spawning slow tsc.cmd

## When To Use
When resolving WIN_CI_TSC_PROBE touching crsi_kit/status.py

## Steps
1. Move tsc from VERSION_PROBE_TOOLS to LOCATE_ONLY_TOOLS so crsi-status locates without spawning slow tsc.cmd

## Avoid (Paired Rejected Pitfalls)
- Probe tsc --version during crsi-status CLI check on 2-vCPU Windows CI
- ci_windows_tsc_timeout
