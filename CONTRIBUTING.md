# Contributing to `crsi-kit` (`v1.0.0`)

Thank you for contributing! To keep `crsi-kit` clean, cross-platform, privacy-safe, and beginner-friendly:

1. **Never commit personal data:** No personal emails, API keys, `.env` files, Google Drive IDs, or hardcoded home directory paths (`tests/test_hygiene.py` is a blocking gate).
2. **Orient via `crsi-mcp` & follow CRSI + SIM:** Call `crsi_orient` + `crsi_retrieve` (or `crsi-status`) before proposing edits, check risk with `crsi-sim advise`, and route code/test/doc changes through `crsi-run snapshot` or `crsi-run worktree` so outcomes are verified and logged to `sim_ledger.json` + `SIM_LEDGER.md`.
3. **Keep `crsi_kit/` 100% zero-dependency Python 3.11+ stdlib:** Base modules must import only Python 3.11+ stdlib (`crsi-kit[ml]` stays strictly opt-in). New Python modules must stay `<= 500` lines (`module_size_ratchet`), and new `crsi-ui` JS must use `escHtml()`, zero CDNs, and pass `node --check`.
4. **Run all verification gates before opening a PR:**
   ```bash
   python eval_suite/eval.py
   ruff check crsi_kit eval_suite tests
   python -m unittest tests/test_py311_compat.py tests/test_hygiene.py tests/test_plan8_no_prose_audit.py -v
   ```
5. **Isolate tests with `CRSI_HOME`:** Every test that touches user-level memory (`~/.crsi/`) must inherit `IsolatedCRSITestCase` or bind `CRSI_HOME` to a temp directory so host `~/.crsi/` is never written.
6. **Independent Adversarial QA Gate (Before Tagging Releases):** Run adversarial checks in a clean temp sandbox (`CRSI_HOME` and `CRSI_CONTROLLER_DIR` isolated) covering malformed JSONL, path/URL redaction, cycle graphs, loopback auth/CSRF guards, and zero host `~/.crsi/` leakage.
