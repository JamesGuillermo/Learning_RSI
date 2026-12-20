# Repository Agent Instructions (`Learning_RSI` / `crsi-kit`)

<!-- CRSI-SIM:START -->
## CRSI + SIM Self-Hosting Rule (Mandatory)

Every code, test, evaluator, or rule change in `Learning_RSI` MUST follow this loop:

1. **Orient first:** Run `crsi-status --query "<task>" --context-budget 800`; check open `Rejected` entries and pending snapshots/worktrees before proposing changes.
2. **Plan & check risk:** Share a plain-English plan and run `crsi-sim advise --target <files> --rationale "<plan>"` before editing.
3. **Route edits via `crsi-run`:** Use `crsi-run snapshot` (1–2 existing files) or `crsi-run worktree start --reuse-verified-head` (new/3+ files) with `--fast-eval-cmd "python eval_suite/eval.py --fast-only" --eval-cmd "python eval_suite/eval.py"`. Pass `--allow-eval-change` only when intentionally editing evaluators or protected tests.
4. **Never hide failures & commit memory:** Log failed attempts as `Rejected` (auto-reverted/discarded) and commit `sim_ledger.json` + `SIM_LEDGER.md` with code changes.
5. **Enforced gates (privacy & zero-dep):** Base `crsi-kit` is 100% Python 3.11+ stdlib (`crsi-kit[ml]` opt-in) with zero personal paths/secrets/Drive IDs (enforced by `tests/test_hygiene.py` and `tests/test_plan8_no_prose_audit.py`).
6. **Session-end gist distillation (always active here):** Before closing a chat, distill 1–2 abstract takeaways (`<=400` chars, no raw transcripts/private paths) via `crsi-sim gist add --kind ... --source-mode chat_distill` (or `gist revise`/`reinforce`).
7. **Conversation journal (Layer C):** Log substantive turns via `crsi-sim convo add --prompt "..." --insight "..." --facts "..." --pareto "..." --thinking-effort <low|medium|high> --sync-md` (include `--prompt-what` and constructable 5W1H flags when substantive). Never dump the full journal into AI context; retrieve via `crsi-sim convo query "<topic>" --limit 3`.
<!-- CRSI-SIM:END -->

<!-- CRSI-LEARNED-RULES:START -->
## Learned Rules (Promoted from SIM)
- **[SIM-0018 · `FILE_LOCK_DELETE_PENDING`]** Do: Retry transient PermissionError (DELETE_PENDING race) in file_lock acquire and unlock on Windows _(verified: Passed 24-thread Windows stress test and 3/3 windows-latest CI jobs)_
- **[SIM-0023 · `API_SIGNATURE_MISUSE`]** Avoid: Call init_ledger(project=...) and append_entry(**kwargs) from memory without checking function signatures _(pitfall: TypeError on init_ledger and append_entry during v0.6.0 Phase 4 verification)_
- **[SIM-0024 · `NO_DOGFOODING_V03_V06`]** Avoid: Implement v0.3.0 through v0.6.0 edits directly in workspace without routing through crsi-run _(pitfall: Root sim_ledger.json stayed at 7 legacy entries and lost all v0.3-v0.6 bug-fix memory; fixed by mandatory Self-Hostin...)_
- **[SIM-0201 · `PLAN11_P11_5B_OOD_CRSI_HOME_FIX`]** Do: Isolate CRSI_HOME to m_home during Arm B/C distractor-hardened ledger seeding and retrieval evaluation in plan10_ood_benchmark.py (matching SIM-0200) to prevent host ~/.crsi/device.json writes in clean-HOME CI _(verified: 5/5 self-eval (full) checks passed (score=1.000))_
- **[SIM-0202 · `PLAN11_P11_5B_PY311_FSTRING_FIX`]** Do: Remove PEP 701 trailing space inside f-string {!r } at tests/test_plan3_crash_point_recovery.py line 203 to fix SyntaxError on Python 3.11 CI runners _(verified: 5/5 self-eval (full) checks passed (score=1.000))_
<!-- CRSI-LEARNED-RULES:END -->
