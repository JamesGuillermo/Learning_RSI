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
<!-- CRSI-SIM:END -->

<!-- CRSI-LEARNED-RULES:START -->
## Learned Rules (Promoted from SIM)

_Use `crsi-sim promote <SIM-id>` to graduate proven lessons here._
<!-- CRSI-LEARNED-RULES:END -->
