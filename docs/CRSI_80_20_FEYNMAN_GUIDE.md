# `crsi-kit` Explained Simply — The 80/20 Feynman Guide (`v0.9.2.1` · Horizon-1)

> **Need the step-by-step PC setup, multi-project folder setup, or a tab-by-tab tour of the `crsi-ui` Web Studio?** See **[docs/SETUP_AND_USER_GUIDE.md](SETUP_AND_USER_GUIDE.md)** and **[docs/HORIZON1_PROGRESS_SNAPSHOT.md](HORIZON1_PROGRESS_SNAPSHOT.md)**.

> **For:** Anyone (including the maintainer!) who wants to truly understand what `crsi-kit` does, why it is **much more than a logbook**, where every file and byte of data goes, and how to test it yourself in 10 minutes.  
> **Synced to:** `v0.9.1+` stabilization (includes honest `crsi-sim calibrate`, `eval_suite/eval.py --card` + module-size ratchet, thin CLI modules, and dogfooded `crsi_rules.jsonl`).  
> **Interactive version:** Open [CRSI_80_20_FEYNMAN_GUIDE.html](CRSI_80_20_FEYNMAN_GUIDE.html) in any browser for clickable flowcharts and step-by-step data tracing.

---

## 1. Feynman Explanation: What Is This System Actually?

If you explain `crsi-kit` to a friend in 30 seconds without jargon:

> **It is NOT just a notebook that records what happened.**  
> **It is a Safety Harness + Automatic Airbag + 3-Shelf Memory Brain wrapped around an AI coding assistant.**

Think of an AI coding agent like a brilliant contractor who **loses their memory every time they leave the room** (new chat or model switch):
1. Without `crsi-kit`, the contractor walks in, edits your files directly, breaks something, says *"Looks good to me!"*, and next week a new contractor tries the **exact same broken idea** again.
2. With `crsi-kit`:
   - **Before editing (Memory + Pre-Flight Check):** The contractor reads a short briefing (`crsi-status`) and checks if their plan repeats a known dead-end (`crsi-sim advise`).
   - **During editing (Seatbelt / Sandbox):** The contractor works on a backed-up copy (`crsi-run snapshot`) or a detached Git branch folder (`crsi-run worktree`).
   - **After editing (Independent Inspector + Airbag):** A neutral script (`eval_suite/eval.py`) tests the work. If it breaks anything, **`crsi-kit` automatically snaps your files back byte-for-byte** and writes down *why* it failed so no future AI repeats it.

**Key distinction:** `crsi-kit` does **not** change an LLM's internal weights. It changes the **environment, guardrails, and memory** around the LLM.

---

## 2. The 80/20 Rule (Pareto Principle)

You do **not** need to memorize 7 CLIs or 26 Python files. **20% of the system delivers 80% of the real value:**

### The Vital 20% (Learn These 4 Things First)

| # | Command | Plain-English Job | When You Use It |
| :-: | :--- | :--- | :--- |
| **1** | `crsi-status --query "<topic>" --context-budget 800` | **"Brief the AI."** Gives a fresh chat the current state, active plan, open failed ideas, and relevant rules in <1 second. | Start of every new chat or model switch. |
| **2** | `crsi-sim advise --target <files> --rationale "<plan>"` | **"Check for traps before touching code."** Warns if the plan overlaps a past failure, touches a sensitive file, or triggers an active Conditional Rule. | Before any non-trivial edit. |
| **3** | `crsi-run snapshot` *(1–2 files)* or `crsi-run worktree start` *(3+ / new files)* → edit → `evaluate` | **"The Airbag + Inspector."** Saves a verified baseline, runs tests on the edit, keeps it if it passes, **auto-reverts byte-for-byte** if it fails, and logs the outcome. | Every code, test, or rule change. |
| **4** | `python eval_suite/eval.py --fast-only --card` | **"5-line health card."** Checks syntax, privacy hygiene, and the anti-spaghetti file-size ratchet in ~1 second. | Anytime you want a quick human sanity check. |

### The Optional 80% (Ignore Until You Actually Need Them)
- **Local Web Studio (`crsi-ui`)** — Visual browser dashboard if you prefer clicking over terminal output.
- **Cloud Sync (`crsi-sync`)** — Optional Google Drive/Sheets export for multi-device sharing.
- **Generalized Gists (`crsi-sim gist`) & `crsi-status --global`** — Cross-project personal notes/mental models that work even outside a Git repo.
- **Calibration (`crsi-sim calibrate`)** — Checks whether the risk advisor's thresholds are actually calibrated or lying (currently flags `uncalibrated` honestly).
- **Safe Upgrader (`crsi-sim upgrade`)** — Upgrades older `crsi-kit` projects without losing memory.

---

## 3. What / Why / Where / How / When (One-Glance Table)

| Question | Plain-English Answer |
| :--- | :--- |
| **WHAT is it?** | A zero-dependency Python 3.11+ CLI + local memory + auto-revert evaluation controller for AI-assisted development. |
| **WHY does it exist?** | Because AI agents have amnesia across chats, silently break unrelated code, repeat failed approaches, and write spaghetti when unchecked. |
| **WHERE does it live?** | **Project memory** lives in your repo (`sim_ledger.json`, `SIM_LEDGER.md`, `crsi_rules.jsonl`, git-tracked). **Personal cross-project memory & tamper-proof locks** live outside the repo in `~/.crsi/` (or `$CRSI_HOME/.crsi/`). **Search cache** (`.crsi_index.sqlite`) is local and 100% disposable. |
| **HOW does it work?** | `Orient` → `Advise` → `Isolate (snapshot or worktree)` → `Edit` → `Evaluate (deterministic script)` → `Keep or Auto-Revert` → `Record to Memory`. |
| **WHEN should you use it?** | Whenever an AI agent is editing code, tests, rules, or configs where regressions or repeated mistakes cost you time. **Skip it** for read-only questions or 1-word typo fixes. |

---

## 4. The Complete Workflow Flowchart

```mermaid
flowchart TD
    A["1. Start Chat / Switch Model<br/>crsi-status --query '...'"] --> B["2. Plan & Check Traps<br/>crsi-sim advise --target ..."]
    B --> C{"How many files?"}
    C -->|"1-2 existing files"| D1["3a. crsi-run snapshot<br/>(backup + baseline score)"]
    C -->|"New or 3+ files"| D2["3b. crsi-run worktree start<br/>(isolated Git folder)"]
    D1 --> E["4. Make ONE Focused Edit"]
    D2 --> E
    E --> F["5. crsi-run evaluate<br/>(Tier 1 fast gate -> Tier 2 full eval)"]
    F --> G{"Did all checks pass<br/>with 0 blocking failures?"}
    G -->|"YES (Accepted)"| H["Keep / Promote Edit<br/>Log Accepted to sim_ledger.json"]
    G -->|"NO (Rejected)"| I["AUTO-REVERT / DISCARD<br/>Restore exact baseline<br/>Log Rejected to sim_ledger.json"]
    H --> J["6. Commit code + sim_ledger.json + SIM_LEDGER.md"]
    I --> K["Next attempt reads Rejected lesson<br/>and tries a different approach"]
    K --> B
```

---

## 5. The 3-Shelf Memory Brain (Why It's Smarter Than One Giant Log)

`crsi-kit` strictly separates **3 types of memory** so unverified guesses never masquerade as proven engineering rules:

```mermaid
flowchart LR
    subgraph S1["Shelf 1: Episodes (Raw History)"]
        E1["sim_ledger.json<br/>+ ~/.crsi/lessons.jsonl"]
        E2["What happened on each run:<br/>Accepted / Rejected / score / error"]
    end
    subgraph S2["Shelf 2: Conditional Rules (Proven Laws)"]
        R1["crsi_rules.jsonl<br/>+ ~/.crsi/global_rules.jsonl"]
        R2["WHEN X -> DO Y / AVOID Z<br/>Backed by real SIM-XXXX proof<br/>+ explicit EXCEPTIONS"]
    end
    subgraph S3["Shelf 3: Generalized Gists (Ideas)"]
        G1["~/.crsi/gists.jsonl"]
        G2["Short <=400-char mental models<br/>& curiosities (works outside Git)<br/>Labeled [Exploratory - Unverified]"]
    end
    S1 -->|"Human approves<br/>proven pattern"| S2
    S1 & S2 & S3 --> IDX[".crsi_index.sqlite (Schema v3)<br/>Fast local search cache<br/>Auto-rebuilds on 1-byte change"]
    IDX --> OUT["crsi-status & crsi-sim advise<br/>(Surfaced calmly under token budget)"]
```

- **Why the strict wall matters:** If you chat about a half-baked idea (*Shelf 3 Gist*), it stays labeled `[Exploratory — Unverified]`. Only a rule backed by real evaluator evidence (`SIM-XXXX`) and human approval enters *Shelf 2 (`crsi_rules.jsonl`)*.

---

## 6. Exact Execution & Data Passage (Where Every Byte Lands)

Here is what actually happens under the hood when a single `crsi-run` cycle runs:

1. **You or the AI run `crsi-status --query "file lock"`:**
   - **Code path:** `status.py` → `memory_index.py` (`search_unified_memories()`).
   - **Reads:** `sim_ledger.json`, `crsi_rules.jsonl`, `docs/plans/ACTIVE_PLAN.json`, `~/.crsi/lessons.jsonl`, `~/.crsi/gists.jsonl`.
   - **Writes:** Rebuilds `.crsi_index.sqlite` only if any source file's SHA-256 hash changed (100% disposable cache).
   - **Output:** Calm Markdown briefing trimmed to `--context-budget`.
2. **You or the AI run `crsi-sim advise --target crsi_kit/sim_store.py --rationale "..."`:**
   - **Code path:** `sim_cli.py` → `sim_cli_parser.py` → `risk_advisor.py` (`assess_edit_risk()`).
   - **Reads:** `sim_ledger.json` (duplicate-rejection guard + hotspot history), `crsi_rules.jsonl` (active Conditional Rules + exception matcher), `.crsi_index.sqlite`.
   - **Writes:** Nothing (read-only).
   - **Output:** Risk score, reasons, matched active rules, and any `Exception may apply` warnings.
3. **AI runs `crsi-run snapshot` (or `crsi-run worktree start`):**
   - **Code path:** `loop_cli.py` → `loop_runner.py` (`snapshot_baseline()`) or `git_isolation.py` (`create_worktree_session()`) → `controller_store.py`.
   - **What it does:**
     - Hashes target files, evaluator scripts (`eval_suite/eval.py`), and `tests/*.py` (anti-tamper protection).
     - Runs the baseline evaluator (or reuses verified `HEAD` with `--reuse-verified-head` in ~6 seconds).
   - **Where data lands:**
     - Backup copies → `.crsi_backups/` (or isolated Git folder `.crsi_worktrees/wt_.../`).
     - Session state → `.crsi_state.json` (or `.crsi_worktree_state.json`).
     - **HMAC-signed tamper-proof receipt** → `~/.crsi/sessions/` (outside the workspace, so a buggy agent cannot fake its own baseline!).
4. **AI edits code, then runs `crsi-run evaluate` (or `crsi-run worktree evaluate`):**
   - **Code path:** `loop_cli.py` → `loop_runner.py` (`evaluate_and_select()`) / `git_isolation.py` (`evaluate_worktree_session()`) → `eval_suite/eval.py` → `sim_store.py` (`append_entry()`).
   - **Gate check:**
     - Tier 1 (`--fast-only`): `py_compile` + `module_size_ratchet` + `privacy_hygiene` (~1.3s). If Tier 1 fails, stops immediately!
     - Tier 2 (full): all unit tests (`175+` tests) + `readiness_sim` (`65` checks).
   - **Decision:**
     - **If Accepted:** Keeps edited files (or promotes from worktree to main), deletes temp backups/worktree, appends an `Accepted` entry to `sim_ledger.json`, regenerates `SIM_LEDGER.md`, appends a sanitized lesson to `~/.crsi/lessons.jsonl`, and logs an event to `.crsi_events.jsonl`.
     - **If Rejected:** Restores target files **byte-for-byte** (or deletes the worktree), leaves unrelated user files untouched, and logs a `Rejected` entry so the failure is never forgotten.

---

## 7. Repository Structure Map (In 5 Human Buckets)

Instead of memorizing 26 files in `crsi_kit/`, group them into **5 simple buckets**:

| Bucket | Files in `crsi_kit/` | One-Line Purpose |
| :--- | :--- | :--- |
| **1. Thin CLI Front Doors** | `loop_cli.py`, `sim_cli.py`, `sim_cli_parser.py`, `sim_memory_cli.py`, `setup_wizard.py`, `init_project.py` | Parse terminal flags and call the core engines cleanly. |
| **2. Safety & Isolation Engine** | `loop_runner.py`, `git_isolation.py`, `controller_store.py`, `eval_cache.py`, `events.py`, `stack_detector.py` | Snapshots, Git worktrees, HMAC tamper protection, rollback, and eval caching. |
| **3. The 3-Shelf Memory Brain** | `sim_store.py`, `rule_store.py`, `gist_store.py`, `memory_index.py`, `plan_store.py`, `status.py` | Episodes, Conditional Rules, Generalized Gists, SQLite v3 search, and `crsi-status` briefings. |
| **4. Risk, Health & Upgrades** | `risk_advisor.py`, `ml_advisor.py`, `harness_eval.py`, `upgrader.py` | Pre-edit risk checks, honest calibration, harness checks, and zero-loss upgrades. |
| **5. Optional UI & Sync** | `ui_server.py`, `workspace_sync.py`, `profiles.py` | Local browser dashboard (`crsi-ui`) and optional Drive/Sheets sync (`crsi-sync`). |

**Other key folders:**
- `eval_suite/eval.py` — The neutral inspector (`--fast-only`, full mode, `--card` 5-line summary, module-size ratchet).
- `tests/` — 34 test suites proving safety, privacy, crash recovery, retrieval, and fault injection.
- `examples/` — Benchmarks (`sim_ab_benchmark/`, `cognitive_transfer_bench/`, `readiness_sim/`, `real_transfer_trial/`).
- `docs/` — Plans (`docs/plans/`), architecture, upgrade guide, and this 80/20 guide.

---

## 8. Your 10-Minute Hands-On Test (Try It Yourself Right Now!)

You don't need to trust anyone's opinion — test it yourself in 10 minutes on a throwaway folder and judge with your own eyes:

1. **Check this repo's health in 1 second:**
   ```powershell
   python eval_suite/eval.py --fast-only --card
   ```
2. **See the 3-shelf memory in action:**
   ```powershell
   crsi-sim advise --target crsi_kit/sim_store.py --rationale "update windows file lock retry"
   ```
   *(Watch `RULE-0001`–`RULE-0003` and past `SIM-0017` appear automatically!)*
3. **See honest calibration (no sugar-coating):**
   ```powershell
   crsi-sim calibrate
   ```
4. **Watch the Airbag catch a deliberate mistake in a real coding session:**
   - Open a fresh chat on any real small task in a project (or use `examples/real_transfer_trial/PROTOCOL.md`).
   - Paste **Box 0** from `START_PROMPT.md`.
   - Ask the AI to make 1 small real change via `crsi-run`.
   - Ask yourself honestly afterward: **Did `crsi-status` + `crsi-sim advise` + `crsi-run` save me time and stress, or did it feel like extra friction?**

That honest human answer is the single most valuable data point for deciding where `Learning_RSI` goes next.
