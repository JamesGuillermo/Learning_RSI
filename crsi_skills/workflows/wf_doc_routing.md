# Workflow Skill: wf_doc_routing

- **Tier:** `workflow` | **Verified Count:** `1`
- **Source SIM IDs:** SIM-0004
- **Gist Refs:** GIST-0044, GIST-0041, GIST-0045, GIST-0078, GIST-0007

## Summary
Verified workflow for DOC_ROUTING: Avoiding SIM-0002 broad 'google' match; place specific 'google doc'/'gdocs' route before gcalendar's 'meeting' keyword

## When To Use
When resolving DOC_ROUTING touching examples/workspace_triage_eval/harness_rules.json

## Steps
1. Avoiding SIM-0002 broad 'google' match; place specific 'google doc'/'gdocs' route before gcalendar's 'meeting' keyword

## Avoid (Paired Rejected Pitfalls)
- Add broad keyword 'google' at top of app_routes to catch Google Doc tasks
