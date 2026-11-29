# Gmail + Google Calendar Triage Workflow Kit

Safely triages unread emails and checks calendar conflicts while enforcing **draft-only** guardrails (no automatic email sending).

## 1. Verify Local Guardrails
```powershell
python workflows/gmail_calendar/eval.py
```

## 2. Antigravity Daily Triage Prompt
Paste this into Antigravity (or pair with `/schedule` for a morning check):

```text
Run a read-only Gmail + Calendar triage:
1. Inspect today's unread important messages (`gmail`) and today's agenda (`gcalendar`).
2. Group results using the rules in `workflows/gmail_calendar/triage_rules.json` (filter out `noreply@`, flag urgent/reply items, detect calendar overlaps).
3. Present proposed reply drafts and rescheduling options for my approval—never send an email or delete/move a calendar event without my explicit confirmation.
```
