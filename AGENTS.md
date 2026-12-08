# Repository Agent Instructions (`Learning_RSI` / `crsi-kit`)

<!-- CRSI-SIM:START -->
## CRSI + SIM Self-Hosting Rule (Mandatory)

This repository develops `crsi-kit` **using `crsi-kit` itself**. Every code, test, evaluator, or rule change MUST follow this loop:

1. **Orient first (new chat or model switch):**
   - Run `crsi-status --query "<task keywords>" --context-budget 800` and read open `Rejected` entries and pending snapshots/worktrees before proposing changes.
2. **Plan first & check risk:**
   - Share a plain-English plan before editing. Run `crsi-sim advise --target <files> --rationale "<plan>"` before modifying core modules or evaluators.
3. **Route every edit through `crsi-run`:**
   - **1–2 existing files:** `crsi-run snapshot --target <files> --fast-eval-cmd "python eval_suite/eval.py --fast-only" --eval-cmd "python eval_suite/eval.py" --cache-eval` → make ONE focused edit → `crsi-run evaluate ...`.
   - **New files or 3+ files:** `crsi-run worktree start --fast-eval-cmd "python eval_suite/eval.py --fast-only" --eval-cmd "python eval_suite/eval.py" --timeout 300` → edit inside worktree → `crsi-run worktree evaluate ...`.
   - Use `--allow-eval-change` strictly when intentionally updating `eval_suite/eval.py`.
4. **Never hide failures & commit memory with code:**
   - Failed attempts are logged as `Rejected` (auto-reverted/discarded) so future models do not repeat them.
   - Commit updated `sim_ledger.json` and `SIM_LEDGER.md` alongside code changes.
5. **Privacy & zero-dep invariants:**
   - Base `crsi-kit` stays 100% zero-dependency Python 3.11+ stdlib (`crsi-kit[ml]` is strictly opt-in).
   - Never commit personal paths, emails, API keys, or Drive IDs (`tests/test_hygiene.py` is a hard `blocking_failures` gate).
6. **Session-End Gist Distillation (Always Active for `Learning_RSI`):**
   - Before closing any chat on `Learning_RSI`, distill 1–2 abstract mental models, decisions, or open curiosity threads (`<=400` chars, no raw transcripts/private paths) via `crsi-sim gist add --kind ... --source-mode chat_distill` (or `gist revise` / `reinforce`) so the Conversation/Gist Replay log (`crsi-sim gist export --md` / `crsi-ui`) stays live. _(Other projects bootstrapped via `crsi-init` keep Box 2b opt-in by default.)_
7. **Human Conversation Journal (Layer C, Forward-Only, Zero AI Bloat):**
   - Log substantive new turns moving forward via `crsi-sim convo add --prompt "..." --prompt-what "..." --insight "..." --facts "..." --pareto "..." --thinking-effort <low|medium|high> [--why ... --how ... --why-this ... --why-now ... --where ... --who ...] --sync-md` (skip `--prompt-what` and non-constructable 5W1H fields on trivial turns like `"yes"`).
   - **Never** scan or dump the full conversation journal into AI context; if past conversation context is explicitly needed, use weighted relevance search (`crsi-sim convo query "<topic>" --limit 3`).
<!-- CRSI-SIM:END -->

<!-- CRSI-LEARNED-RULES:START -->
## Learned Rules (Promoted from SIM)
- **[SIM-0018 · `FILE_LOCK_DELETE_PENDING`]** Do: Retry transient PermissionError (DELETE_PENDING race) in file_lock acquire and unlock on Windows _(verified: Passed 24-thread Windows stress test and 3/3 windows-latest CI jobs)_
- **[SIM-0023 · `API_SIGNATURE_MISUSE`]** Avoid: Call init_ledger(project=...) and append_entry(**kwargs) from memory without checking function signatures _(pitfall: TypeError on init_ledger and append_entry during v0.6.0 Phase 4 verification)_
- **[SIM-0024 · `NO_DOGFOODING_V03_V06`]** Avoid: Implement v0.3.0 through v0.6.0 edits directly in workspace without routing through crsi-run _(pitfall: Root sim_ledger.json stayed at 7 legacy entries and lost all v0.3-v0.6 bug-fix memory; fixed by mandatory Self-Hostin...)_
<!-- CRSI-LEARNED-RULES:END -->
