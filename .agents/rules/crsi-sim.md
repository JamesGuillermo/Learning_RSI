# CRSI + SIM Self-Hosting Rule (`Learning_RSI`)

Follow `AGENTS.md` strictly:
- Start every new chat or model switch with `crsi-status --query "<task>" --context-budget 800`.
- Run `crsi-sim advise` before editing `crsi_kit/` or `eval_suite/`.
- Route 1–2 existing-file edits through `crsi-run snapshot` and new/3+ file edits through `crsi-run worktree`, using `python eval_suite/eval.py --fast-only` (Tier 1) and `python eval_suite/eval.py` (Tier 2).
- Never bypass `tests/test_hygiene.py` or hide `Rejected` attempts.
