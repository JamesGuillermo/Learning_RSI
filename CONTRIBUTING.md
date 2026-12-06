# Contributing to crsi-kit

Thank you for contributing! To keep this repository clean, cross-platform, and safe for everyone:

1. **Never commit personal data:** Do not commit personal emails, API keys, `.env` files, Google Drive IDs, or hardcoded home directory paths.
2. **Run tests & hygiene checks before opening a PR:**
   ```bash
   python -m unittest discover -s tests -v
   ```
3. **Follow CRSI + SIM:** Make focused, verifiable changes with clear rationales and passing evaluators.
4. **Keep `crsi_kit/` zero-dependency:** Core modules should rely only on the Python 3.11+ standard library so anyone can install and run them anywhere.
5. **Independent Adversarial QA Gate (Before Tagging Releases):** Before tagging a release, run an adversarial verification in a clean temporary sandbox (`CRSI_HOME` and `CRSI_CONTROLLER_DIR` isolated) using inputs **not** copied from the author's unit tests (e.g., `drive.google.com` + `docs.google.com` URLs, spaced Windows/POSIX home paths, malformed JSONL, cycle graphs, loopback URLs, and host `~/.crsi/` zero-leakage checks).
