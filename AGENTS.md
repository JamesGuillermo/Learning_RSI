# Repository Agent Instructions (`Learning_RSI` / `crsi-kit`)

<!-- CRSI-SIM:START -->
## CRSI + SIM Self-Hosting Rule (Mandatory)

Every code, test, evaluator, or rule change in `Learning_RSI` MUST follow this loop:

1. **Orient & retrieve via MCP first:** Call `crsi_orient` + `crsi_retrieve` via `crsi-mcp` (or `crsi-status --query "<task>" --context-budget 800`) before every `crsi-run` cycle so `Learning_RSI`'s own Verified Memory Scoreboard tracks live eval outcomes; check open `Rejected` entries and pending snapshots/worktrees.
2. **Plan & check risk:** Share a plain-English plan and run `crsi-sim advise --target <files> --rationale "<plan>"` before editing.
3. **Route edits via `crsi-run`:** Use `crsi-run snapshot` (1–2 existing files) or `crsi-run worktree start --reuse-verified-head` (new/3+ files; parallel: `--session <name> --owned-paths <paths>`) with `--fast-eval-cmd "python eval_suite/eval.py --fast-only" --eval-cmd "python eval_suite/eval.py"`, and `--auto-commit` for scoped commits. Pass `--allow-eval-change` only for intentional evaluator/test edits.
4. **Never hide failures & commit memory:** Log failed attempts as `Rejected` (auto-reverted/discarded) and commit `sim_ledger.json` + `SIM_LEDGER.md` with code changes.
5. **Enforced gates (privacy & zero-dep):** Base `crsi-kit` is 100% Python 3.11+ stdlib (`crsi-kit[ml]` opt-in) with zero personal paths/secrets/Drive IDs (enforced by `tests/test_hygiene.py` and `tests/test_plan8_no_prose_audit.py`).
6. **Session-end gist distillation (always active here):** Before closing a chat, distill 1–2 abstract takeaways (`<=400` chars, no raw transcripts/private paths) via `crsi-sim gist add --kind ... --source-mode chat_distill` (or `gist revise`/`reinforce`).
7. **Conversation journal (Layer C):** Log substantive turns via `crsi-sim convo add --prompt "..." --insight "..." --facts "..." --pareto "..." --thinking-effort <low|medium|high> --sync-md` (include `--prompt-what` and constructable 5W1H flags when substantive). Never dump the full journal into AI context; retrieve via `crsi-sim convo query "<topic>" --limit 3`.
8. **Plan 13 skills/taste/handoff:** Honor `crsi-sim taste show`, use `crsi-sim skill` / `crsi_skills`, and save `crsi-sim handoff save`.
<!-- CRSI-SIM:END -->

<!-- CRSI-LEARNED-RULES:START -->
## Learned Rules (Promoted from SIM)
- **[SIM-0018 · `FILE_LOCK_DELETE_PENDING`]** Do: Retry transient Windows PermissionError (DELETE_PENDING) on lock acquire/unlock.
- **[SIM-0023 · `API_SIGNATURE_MISUSE`]** Avoid: Calling `init_ledger`/`append_entry` from memory without checking signatures.
- **[SIM-0024 · `NO_DOGFOODING_V03_V06`]** Avoid: Editing workspace directly without routing through `crsi-run`.
- **[SIM-0201 · `CRSI_HOME_ISO`]** Do: Bind `CRSI_HOME` to temp dir; grep siblings (`RULE-0005`).
- **[SIM-0202 · `PY311_PEP701`]** Do: Avoid `{expr!r }`; run `test_py311_compat` (`RULE-0006`).
<!-- CRSI-LEARNED-RULES:END -->
