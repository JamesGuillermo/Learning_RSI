# Contributing to crsi-kit

Thank you for contributing! To keep this repository clean, cross-platform, and safe for everyone:

1. **Never commit personal data:** Do not commit personal emails, API keys, `.env` files, Google Drive IDs, or hardcoded home directory paths.
2. **Run tests & hygiene checks before opening a PR:**
   ```bash
   python -m unittest discover -s tests -v
   ```
3. **Follow CRSI + SIM:** Make focused, verifiable changes with clear rationales and passing evaluators.
4. **Keep `crsi_kit/` zero-dependency:** Core modules should rely only on the Python 3.10+ standard library so anyone can install and run them anywhere.
