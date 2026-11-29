# Full-Stack Web Guardrail Kit (`TypeScript` / `Next.js` / `Vercel` / `Firebase` / `Supabase` / `Convex`)

Use this kit to run **CRSI + SIM** cycles on JavaScript/TypeScript and full-stack cloud repositories without rewriting your app tests in Python.

## 1. What `eval_stack.py` Checks Automatically
- **Secret & Key Hygiene:** Flags hardcoded API keys or private keys in source files and verifies `.env` files are in `.gitignore`.
- **Fixture PII Guardrail:** Flags real-looking personal consumer emails in test/fixture folders (reminds you to use `@example.com` for clinic/patient test data).
- **Config Validation:** Checks `package.json`, `tsconfig.json`, `vercel.json`, `firebase.json`, and `convex.json`.
- **Firebase:** Checks `firestore.rules` for `rules_version` and blocks wide-open `allow read, write: if true;` rules.
- **Supabase:** Blocks `SUPABASE_SERVICE_ROLE_KEY` inside client folders (`src/`, `app/`, `pages/`, `components/`) and flags unapproved `DISABLE ROW LEVEL SECURITY` SQL statements.
- **Optional Typecheck (`--run-tsc`):** Runs local `tsc --noEmit` when `node_modules/.bin/tsc` is present.

## 2. Run on Any Repo
```bash
crsi-init /path/to/your-web-repo
python path/to/eval_stack.py --project-dir /path/to/your-web-repo
```

## 3. Pair With `crsi-run` on TypeScript/Backend Repos
```bash
# Snapshot a target file (e.g. firestore.rules or src/auth.ts)
crsi-run snapshot --target firestore.rules --eval-cmd "python path/to/eval_stack.py --project-dir ."

# Make ONE focused change, then evaluate & log with stack tags:
crsi-run evaluate \
  --problem-id "FIRESTORE_AUTH_GUARD" \
  --model "Gemini 4 Hydrogen (High)" \
  --stack-tags firebase typescript \
  --rationale "Require request.auth != null instead of open wildcard access" \
  --predicted "All fullstack checks pass (1.000)"
```
