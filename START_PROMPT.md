# Start Prompt (`Learning_RSI` / `crsi-kit` `v1.0.0`)

## Box 0 — New Chat / Model-Switch Orientation (Paste First!)

```text
Before doing anything:
1. Read `AGENTS.md` and `START_PROMPT.md`.
2. Call `crsi_orient` + `crsi_retrieve` via `crsi-mcp` (or run `crsi-status --query "<today's task>" --context-budget 800`) so Verified Memory Scoreboard tracks real eval outcomes; check `crsi-sim taste show` & `crsi-sim skill list --tier all`. Outside a code repo, use `crsi_orient` or `crsi-status --global --query "<topic>" --context-budget 600` (`0` stray files).
3. If an **Active plan** is shown, open that exact plan/phase; if **HEAD status: verified clean**, reuse verified HEAD.
4. If a pending snapshot or worktree is active, stop and report it (`crsi-run status` / `crsi-run worktree status`).
5. Summarize in 5 bullets what you learned (open Rejected ideas, active rules/exceptions, active plan/phase, relevant context).
Do NOT edit any files yet.
```

## Box 1 — Plan First (5W1H Grill Check) & Execute via `crsi-run`

```text
My goal: <describe your goal>.
Relevant files: <file1>, <file2>.

Stage 1 — Plan First + 5W1H Pre-Build Grill Check (No Code Yet):
- Call `crsi_advise` (or `crsi-sim advise --target <files> --rationale "<plan>"`).
- Clarify **What, Why, Who, Where, When, How, and Done Criteria** in plain English.
- Ask clarifying questions on any ambiguity or edge case BEFORE editing, then wait for my "Go".

Stage 2 — Execute via CRSI + SIM (After I Approve):
- 1–2 existing files: `crsi-run snapshot --target <files> --fast-eval-cmd "python eval_suite/eval.py --fast-only" --eval-cmd "python eval_suite/eval.py" --cache-eval` -> edit -> `crsi-run evaluate --problem-id <ID> --model "<model>" --rationale "..." --predicted "..." [--auto-commit]`.
- New or 3+ files: `crsi-run worktree start --reuse-verified-head --fast-eval-cmd "python eval_suite/eval.py --fast-only" --eval-cmd "python eval_suite/eval.py" --timeout 300` -> edit -> `crsi-run worktree evaluate ... [--auto-commit]`.
- Parallel agent windows (disjoint files/dirs): `crsi-run worktree start --session <track> --owned-paths <paths...> --eval-cmd "python eval_suite/eval.py"` -> edit -> `crsi-run worktree evaluate --session <track> --auto-commit ...` (scoped `git commit --only`, never pushes).
```

## Box 2 — Session End Checklist

```text
Before closing this chat:
1. Run `crsi-status` (or `crsi_orient`) and confirm zero pending snapshots or worktrees.
2. Confirm today's attempts (including any Rejected failures) are logged in `sim_ledger.json`.
3. Commit `sim_ledger.json` and `SIM_LEDGER.md` together with the code changes, and save `crsi-sim handoff save` for the next window.
```

## Box 2b — Chat-End Gist Distillation & Visual Replay (Active for `Learning_RSI`; Opt-In Elsewhere)

```text
Before closing any chat on `Learning_RSI` (opt-in by default in other `crsi-init` projects):
1. Distill 1–2 abstract mental models, decisions, or open questions (<=400 chars each, no raw transcripts/private paths).
2. Save via `crsi-sim gist add --kind mental_model --summary "<5W1H takeaway>" --concepts tag_one tag_two --open-question "<optional>" --epistemic grounded_note --source-mode chat_distill`.
3. Export compact replay anytime: `crsi-sim gist export --md` or `crsi-sim gist export --csv gists_replay.csv` (or view in `crsi-ui`).
4. Recall across projects via `crsi_orient` or `crsi-status --global --query "<topic>" --context-budget 600`.
```
