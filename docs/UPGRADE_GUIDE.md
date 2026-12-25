# Safe Upgrade Guide — Keeping 100% of Your Memory Across Versions & PCs

> **Short answer:** Upgrading `crsi-kit` from **any** older version (`v0.5`, `v0.6`, `v0.7`, `v0.8`, or future `v0.9` / `v1.0+`) **NEVER deletes your memory** when you follow the 3 steps below.

---

## 1. What Is Permanent Memory vs. Disposable Cache?

AI assistants sometimes warn against upgrading because they confuse disposable caches with permanent memory. Here is the exact contract guaranteed across **every** `crsi-kit` release:

| Category | Exact Files | What Happens During an Upgrade? |
| :--- | :--- | :--- |
| **Permanent Project Memory** *(Commit to Git)* | `sim_ledger.json`, `SIM_LEDGER.md`, `AGENTS.md` (`<!-- CRSI-LEARNED-RULES:START -->`), `eval_suite/eval.py`, `crsi_rules.jsonl`, `CONVERSATION_LOG.md` *(if committed)* | **Strictly preserved.** Schema upgrades are additive-only (never drop old entries or custom fields) and backed up automatically first. |
| **Permanent Personal / PC Memory** *(Outside Git, in `~/.crsi/`)* | `~/.crsi/lessons.jsonl`, `~/.crsi/profiles.json`, `~/.crsi/device.json`, `~/.crsi/environment.md`, `~/.crsi/gists.jsonl`, `~/.crsi/global_rules.jsonl`, `~/.crsi/conversations.jsonl` | **Strictly preserved.** Updating the Python package never touches `~/.crsi/`. |
| **Disposable Local Caches** *(Gitignored)* | `.crsi_index.sqlite`, `.crsi_eval_cache.json`, `.crsi_events.jsonl` | **Safe to clear & auto-rebuild.** Rebuilt cleanly from your permanent JSON/JSONL files whenever index schemas change. |

---

## 2. The 3-Step Safe Upgrade Recipe (Any PC, Any Old Version → `v1.0.0`)

### Step 1 — Finish or Undo Any Pending Snapshot/Worktree First
Inside each project you plan to upgrade, run:
```bash
crsi-status
```
- If it reports a **pending snapshot** or **pending worktree**, finish it (`crsi-run evaluate ...` / `crsi-run worktree evaluate ...`) or undo it (`crsi-run abort` / `crsi-run worktree abort`) first.
- `crsi-sim upgrade` will **refuse to run** (fail closed) while a session is pending so in-flight edits can never be corrupted.

### Step 2 — Update the `crsi-kit` Package & MCP Setup on This PC
In your `Learning_RSI` folder:
```bash
cd <path-to-Learning_RSI>
git pull
pip install -e . --no-deps --no-build-isolation
crsi-setup --install-mcp
```
*(Optional: also run `crsi-setup --install-antigravity` if you use global Antigravity skills.)*
- Check installed version anytime:
  ```bash
  python -c "import crsi_kit; print(crsi_kit.__version__)"
  ```
- **Zero memory is touched in Step 2.** Your project ledgers and `~/.crsi/*` files remain completely untouched.

### Step 3 — Run `crsi-sim upgrade` Inside Each Existing Project
Preview first (changes zero files), then apply:
```bash
cd <path-to-your-project>
crsi-sim upgrade --dry-run
crsi-sim upgrade
```
Optional: if you also want to refresh the CRSI protocol block inside your project's `AGENTS.md` / `.github/copilot-instructions.md` / `.agents/rules/crsi-sim.md` / `.cursor/rules/crsi-sim.mdc` to the newest instructions (while **strictly preserving** your `<!-- CRSI-LEARNED-RULES:START -->` rules, custom instructions, and custom `eval_suite/eval.py`):
```bash
crsi-sim upgrade --refresh-templates
```
What `crsi-sim upgrade` does automatically:
1. **Creates a timestamped backup** under `.crsi_local/upgrade_backups/upgrade_<timestamp>/` (with a SHA-256 `backup_manifest.json`) **before modifying a single byte**.
2. **Rescues legacy `v0.5 / v0.6` ledgers:** If `.crsi_local/sim_ledger.json` exists, merges every entry by ID into canonical root `sim_ledger.json` and verifies zero entries were lost.
3. **Migrates schemas additively:** Upgrades `sim_ledger.json` (`1.0 / 1.1 → 1.2 → future`), keeps all existing entries and any custom fields intact, and regenerates `SIM_LEDGER.md`.
4. **Verifies byte-for-byte preservation** of `AGENTS.md` Learned Rules and `eval_suite/eval.py` (automatically restoring from backup if any integrity check fails).
5. **Rebuilds disposable caches** (`.crsi_eval_cache.json` cleared, `.crsi_index.sqlite` rebuilt cleanly) and prints a **Memory Retention Receipt** (`entries_before -> entries_after`, backup path, and `~/.crsi/` inventory).

Finally, commit the migrated ledger files in Git:
```bash
git add sim_ledger.json SIM_LEDGER.md .gitignore
git commit -m "chore: upgrade crsi-kit project metadata safely"
```

---

## 3. Syncing Memory Across Multiple PCs When Upgrading

If you worked on **PC 1** (`v0.7`) and **PC 2** (`v0.8+`) in parallel:
1. **Project ledger (`sim_ledger.json`):**
   - Normally `git pull` carries `sim_ledger.json` and `SIM_LEDGER.md` automatically.
   - If both PCs logged entries offline, copy the second file temporarily and merge cleanly by entry ID without losing anything:
     ```bash
     crsi-sim merge path/to/other_pc_sim_ledger.json
     ```
   - *(Tip: set `CRSI_ID_MODE=multi-device` on machines that log offline to generate collision-free `SIM-<device>-<ts>-<rand4>` IDs.)*
2. **Cross-project personal lessons (`~/.crsi/lessons.jsonl`):**
   ```bash
   # On PC 1 (export sanitized global lessons):
   crsi-sync lessons export --out global_lessons.jsonl
   # On PC 2 (merge non-destructively into ~/.crsi/lessons.jsonl):
   crsi-sync lessons import --in global_lessons.jsonl
   ```
3. **Cloud profiles (`~/.crsi/profiles.json`):** Stored outside Git per PC. Re-check with `crsi-setup --status`; your existing Drive/Sheet IDs remain intact across upgrades.

---

## 4. Commands to AVOID During an Upgrade

| Do NOT Run During Upgrade | Why | Safe Replacement |
| :--- | :--- | :--- |
| `crsi-sim init --force` | Resets `sim_ledger.json` to an empty 0-entry ledger! | `crsi-sim upgrade` |
| `crsi-init . --overwrite-templates` | Overwrites custom checks in `eval_suite/eval.py` and `START_PROMPT.md`! *(Learned Rules in `AGENTS.md` are now protected as of `v0.8.7`, but `eval_suite/eval.py` is still replaced when `--overwrite-templates` is passed.)* | `crsi-sim upgrade --refresh-templates` |
| Deleting `~/.crsi/` | Deletes your cross-project lessons, cloud profiles, device alias, and personal memory! | Leave `~/.crsi/` untouched |

---

## 5. How to Roll Back an Upgrade Backup

Every non-dry-run `crsi-sim upgrade` writes a complete pre-upgrade snapshot to `.crsi_local/upgrade_backups/upgrade_<timestamp>_<hex>/`:
- `project/` holds exact pre-upgrade copies of `sim_ledger.json`, `SIM_LEDGER.md`, `AGENTS.md`, `START_PROMPT.md`, `.gitignore`, IDE rule files, and any legacy `.crsi_local/sim_ledger.json`.
- `home_crsi/` holds exact pre-upgrade copies of your `~/.crsi/` files.
- `backup_manifest.json` lists SHA-256 hashes of every backed-up file.

To roll back, simply copy any file from `.crsi_local/upgrade_backups/<folder>/project/` back into your project root and run `crsi-status`.

---

## 6. Version-Specific Upgrade Notes

- **`v1.0.0` Official Release (Plans 0–12 + AEGL 0–5 + Built-In `crsi-ui` Visual Guide):** Upgrading from `v0.9.x` or Horizon-1 preserves 100% of `sim_ledger.json`, `crsi_rules.jsonl`, `AGENTS.md` Learned Rules, and `~/.crsi/*`. Run `crsi-setup --install-mcp` once per PC to register the local `crsi-mcp` stdio server (auto-orienting new chats and populating the SHA-256 **Verified Memory Scoreboard** whenever `crsi_retrieve` precedes `crsi-run`), then run `crsi-sim upgrade` inside each project. In `crsi-ui`, open the new **Visual Guide** tab (or click any **`?`** button) for a built-in plain-English tour.
- **Horizon-1 (`v0.9.2.1` + Plans 0–11, `2026-12-13`):** The previous pre-Horizon-1 `main` (`6d9c898`, `v0.9.2.1`) is archived at branch `archive/v0.9.2.1-pre-horizon1` and tag `v0.9.2.1`. Upgrading preserves 100% of your `sim_ledger.json`, `crsi_rules.jsonl`, and `~/.crsi/*` files, and adds the fail-closed `crsi.eval.v1` contract, OS-honest execution boundaries (`--trusted-exec` on Windows), Proof & Approvals UI, Live Learning Monitor, and Code Map (`crsi_kit/arch_graph.py`). See [docs/SETUP_AND_USER_GUIDE.md](SETUP_AND_USER_GUIDE.md) and [docs/HORIZON1_PROGRESS_SNAPSHOT.md](HORIZON1_PROGRESS_SNAPSHOT.md).

- **Upgrading from `v0.5 / v0.6 → v0.8.7+`:**
  - Older `v0.5/v0.6` setups sometimes kept `sim_ledger.json` in `.crsi_local/sim_ledger.json` or ignored `sim_ledger.json` in `.gitignore`.
  - `crsi-sim upgrade` automatically merges `.crsi_local/sim_ledger.json` into root `sim_ledger.json`, upgrades schema `1.0/1.1 → 1.2`, and ensures `.gitignore` ignores only temporary caches (never `sim_ledger.json`). Check `.gitignore` manually if you previously added `sim_ledger.json` to it so Git tracks your ledger across PCs.
- **Upgrading from `v0.7 → v0.8.7+`:**
  - Your `sim_ledger.json` (v1.2), `AGENTS.md` Learned Rules, and `~/.crsi/lessons.jsonl` carry over 100% intact. `crsi-sim upgrade` rebuilds `.crsi_index.sqlite` (v1 → v2) and clears old `.crsi_eval_cache.json`.
- **Upgrading from `v0.8.7 / v0.9.0 → v0.9.1`:**
  - `sim_ledger.json` (stays byte-for-byte identical when already `v1.2`), `AGENTS.md` Learned Rules, custom `eval_suite/eval.py`, `crsi_rules.jsonl`, `~/.crsi/lessons.jsonl`, `~/.crsi/global_rules.jsonl`, and `~/.crsi/gists.jsonl` are preserved byte-for-byte.
  - `crsi-sim upgrade` cleanly rebuilds disposable `.crsi_index.sqlite` from **Schema `v2 → v3`** (unifying Episodes, Conditional Rules, and Exploratory Gists in strictly separated tables, auto-healing even corrupt legacy cache files).
- **Future upgrades (`v0.9.1 → v0.9.5 → v1.0.0+`):**
  - Every cognitive-memory store (`crsi_rules.jsonl`, `~/.crsi/gists.jsonl`, `~/.crsi/global_rules.jsonl`) stays strictly additive and covered by automated CI upgrade regression tests (`tests/test_v087_upgrade_compatibility.py`).
