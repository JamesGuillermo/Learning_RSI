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

## Box 1 — Plan First & Execute via `crsi-run`

```text
My goal: <describe your goal>.
Relevant files: <file1>, <file2>.

Stage 1 — Plan First (No Code Yet):
- Run `crsi-sim advise --target <files> --rationale "<plan>"` and share a plain-English plan. Wait for my approval.

Stage 2 — Execute via CRSI + SIM:
- For 1–2 existing files: `crsi-run snapshot --target <files> --fast-eval-cmd "python eval_suite/eval.py --fast-only" --eval-cmd "python eval_suite/eval.py" --cache-eval` -> edit -> `crsi-run evaluate --problem-id <ID> --model "<your-model>" --rationale "..." --predicted "..."`.
- For new files or 3+ files: `crsi-run worktree start --fast-eval-cmd "python eval_suite/eval.py --fast-only" --eval-cmd "python eval_suite/eval.py" --timeout 300` -> edit -> `crsi-run worktree evaluate ...`.
```

## Box 2 — Session End Checklist

```text
Before closing this chat:
1. Run `crsi-status` and confirm zero pending snapshots or worktrees.
2. Confirm today's attempts (including any Rejected failures) are logged in `sim_ledger.json`.
3. Commit `sim_ledger.json` and `SIM_LEDGER.md` together with the code changes.
```

## Box 2b — Optional Chat-End Gist Distillation (Works With or Without Git)

```text
Before closing this chat (optional — skip if nothing generalizable emerged):
1. Distill 1–2 abstract mental models, preferences, or open curiosity threads (<=400 chars each, no raw transcripts or private paths).
2. Save or update in `$CRSI_HOME/.crsi/gists.jsonl`:
   - `crsi-sim gist add --kind mental_model --summary "..." --concepts tag_one tag_two --epistemic grounded_note --source-mode chat_distill`
   - Or refine an existing gist with `crsi-sim gist revise GIST-XXXX ...` / strengthen with `crsi-sim gist reinforce GIST-XXXX`.
3. In any future chat (even outside a Git repo), recall across projects via `crsi-status --global --query "<topic>" --context-budget 600`.
```
