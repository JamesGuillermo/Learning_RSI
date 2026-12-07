# Start Prompt (`Learning_RSI` / `crsi-kit`)

## Box 0 — New Chat / Model-Switch Orientation (Paste First!)

```text
Before doing anything:
1. Read `AGENTS.md` and `START_PROMPT.md`.
2. Run `crsi-status --query "<a few words about today's task>" --context-budget 800` and read the output (episodes, active Conditional Rules + any `⚠️ Exception applies:` warnings, and clearly separated exploratory gists). Outside a code repo, run `crsi-status --global --query "<topic>" --context-budget 600` (leaves `0` stray files in your folder).
3. If `crsi-status` shows an **Active plan**, open that exact plan file/phase instead of guessing open editor tabs; if it shows **HEAD status: verified clean**, skip redundant baseline evals.
4. If it shows a pending snapshot or worktree, stop and report it (`crsi-run status` / `crsi-run worktree status`).
5. Summarize in 5 bullets what you learned (open Rejected ideas, recent changes, active plan/phase, anything relevant to my task).
Do NOT edit any files yet.
```

## Box 1 — Plan First (5W1H Grill Check) & Execute via `crsi-run`

```text
My goal: <describe your goal>.
Relevant files: <file1>, <file2>.

Stage 1 — Plan First + 5W1H Pre-Build Grill Check (No Code Yet):
- Run `crsi-sim advise --target <files> --rationale "<plan>"`.
- Clarify **What, Why, Who, Where, When, How, and Done Criteria** in plain English.
- Ask clarifying questions on any ambiguity or edge case BEFORE editing, then wait for my "Go".

Stage 2 — Execute via CRSI + SIM (After I Approve):
- For 1–2 existing files: `crsi-run snapshot --target <files> --fast-eval-cmd "python eval_suite/eval.py --fast-only" --eval-cmd "python eval_suite/eval.py" --cache-eval` -> edit -> `crsi-run evaluate --problem-id <ID> --model "<your-model>" --rationale "..." --predicted "..."`.
- For new files or 3+ files: `crsi-run worktree start --reuse-verified-head --fast-eval-cmd "python eval_suite/eval.py --fast-only" --eval-cmd "python eval_suite/eval.py" --timeout 300` -> edit -> `crsi-run worktree evaluate ...`.
```

## Box 2 — Session End Checklist

```text
Before closing this chat:
1. Run `crsi-status` and confirm zero pending snapshots or worktrees.
2. Confirm today's attempts (including any Rejected failures) are logged in `sim_ledger.json`.
3. Commit `sim_ledger.json` and `SIM_LEDGER.md` together with the code changes.
```

## Box 2b — Chat-End Conversation-Gist Distillation & Visual Replay (Always Active for `Learning_RSI`; Opt-In for Other Users)

```text
Before closing any chat on `Learning_RSI` (always active here; opt-in by default in other `crsi-init` projects):
1. Distill 1–2 abstract mental models, decisions, or open curiosity threads (<=400 chars each, no raw transcripts or private paths).
2. Save in 1 line to `$CRSI_HOME/.crsi/gists.jsonl` (or refine via `gist revise` / `gist reinforce`):
   - `crsi-sim gist add --kind mental_model --summary "<5W1H takeaway>" --concepts tag_one tag_two --open-question "<optional>" --epistemic grounded_note --source-mode chat_distill`
3. Export a compact, token-efficient visual replay anytime without bloating AI context:
   - `crsi-sim gist export --md` (compact Markdown table) or `crsi-sim gist export --csv gists_replay.csv` (or browse in `crsi-ui`).
4. In any future chat (even outside Git), recall across projects via `crsi-status --global --query "<topic>" --context-budget 600`.
```
