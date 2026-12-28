# LocalCortex (`crsi-kit`) Explained Simply — The 80/20 Feynman Guide (`v1.0.0`)

> **Need fresh PC setup, multi-project folder setup, or a 6-tab tour of `crsi-ui`?** See **[SETUP_AND_USER_GUIDE.md](SETUP_AND_USER_GUIDE.md)** and **[TECHNICAL_REFERENCE.md](TECHNICAL_REFERENCE.md)**.  
> **Interactive offline handbook:** Open [CRSI_80_20_FEYNMAN_GUIDE.html](CRSI_80_20_FEYNMAN_GUIDE.html) in any browser for clickable flowcharts, branch simulations, and an active-recall quiz (zero CDNs).

---

## 1. Feynman Explanation: What Is This System Actually?

If you explain `crsi-kit` to a friend in 30 seconds without jargon:

> **It is NOT just a notebook that records what happened.**  
> **It is a Safety Harness + Automatic Airbag + Verified Memory Brain wrapped around an AI coding assistant.**

Think of an AI coding agent like a brilliant contractor who **loses their memory every time they leave the room** (new chat or model switch):
1. Without `crsi-kit`, the contractor walks in, edits your files directly, breaks something, says *"Looks good to me!"*, and next week a new contractor tries the **exact same broken idea** again.
2. With `crsi-kit`:
   - **Before editing (Auto-Orient + Pre-Flight Check):** `crsi-mcp` (`crsi_orient` + `crsi_retrieve`) hands the AI only the top relevant lessons and rules—no full-ledger dumps—and `crsi-sim advise` checks for known dead ends.
   - **During editing (Seatbelt / Isolation):** The AI edits a backed-up copy (`crsi-run snapshot`) or a detached Git worktree (`crsi-run worktree`).
   - **After editing (Neutral Inspector + Airbag + Verified Scoring):** A deterministic script (`eval_suite/eval.py`) tests the work. If anything breaks, **`crsi-kit` automatically restores your files byte-for-byte** and logs `Rejected`. If it passes, Python updates a tamper-evident **SHA-256 Verified Memory Scoreboard** so proven rules climb toward **Hardened Skills**.

**Key distinction:** `crsi-kit` does **not** change an LLM's internal weights. It changes the **environment, guardrails, and verified memory** around the LLM.

---

## 2. The 80/20 Rule (Pareto Principle)

You do **not** need to memorize 8 CLIs or 50+ Python files. **20% of the system delivers 80% of the real value:**

### The Vital 20% (Learn These 4 Habits First)

| # | Tool / Command | Plain-English Job | When You Use It |
| :-: | :--- | :--- | :--- |
| **1** | `crsi_orient` + `crsi_retrieve` *(via `crsi-mcp`)* or `crsi-status --query "<topic>" --context-budget 800` | **"Brief the AI sparsely."** Pulls only the top matching rules, open failed ideas, and active plan in <1 second—leaving `0` stray files outside initialized repos. | Start of every new chat, model switch, or edit cycle. |
| **2** | `crsi_advise` or `crsi-sim advise --target <files> --rationale "<plan>"` | **"Spot traps before touching code."** Warns if the plan overlaps a past `Rejected` run, touches a sensitive path, or hits an active Conditional Rule. | Before any non-trivial edit. |
| **3** | `crsi-run snapshot` *(1–2 files)* or `crsi-run worktree start` *(3+ / new files)* → edit → `evaluate` | **"The Airbag + Inspector + Scorer."** Saves a verified baseline, runs tests, keeps verified wins, **auto-reverts** failures, and updates the Verified Memory Scoreboard. | Every code, test, or rule change. |
| **4** | `crsi-ui` *(or `python eval_suite/eval.py --fast-only --card`)* | **"See everything clearly."** Opens the 6-tab local Web Studio with a built-in **Visual Guide** tab, inline `?` explainers, live Code Map, and Verified Memory Scoreboard. | Anytime you want a visual check or health card. |

### The Optional 80% (Ignore Until You Actually Need Them)
- **Living 2-Tier Skills & Lifecycle (`crsi-sim skill` / `crsi_skills`)** — Auto-compiled Tier-1 Markdown workflows (`crsi_skills/workflows/`) from paired `Accepted`/`Rejected` ledger entries + Tier-2 SHA-256 read-only Python helpers (`crsi_skills/`), ranked by pure-stdlib ACT-R activation + Wilson utility (unused verified skills demote to dormant stubs and reactivate fast — never hard-deleted).
- **Persistent User Taste, External Router & Handoff (`crsi-sim taste`, `crsi-sim skill external`, `crsi-sim handoff`)** — Compact `<= 200`-token style/proof preferences carried across every chat window, reference-only `SKILL.md` lookup with zero copied code, and copy-paste next-window baton prompts.
- **Cloud Sync (`crsi-sync`)** — Optional Google Drive/Sheets export and sanitized community sharing.
- **Layer B Gists (`crsi-sim gist`) & Layer C Session Notes (`crsi-sim convo`)** — Cross-project takeaways and human decision logs outside AI prompt bloat.
- **Calibration (`crsi-sim calibrate`)** — Honest check of whether risk advisor thresholds are calibrated (`crsi-kit[ml]` opt-in).
- **Safe Upgrader (`crsi-sim upgrade`)** — Backup-first upgrades with 100% memory retention.

---

## 3. What / Why / Where / How / When (One-Glance Table)

| Question | Plain-English Answer |
| :--- | :--- |
| **WHAT is it?** | A zero-dependency Python 3.11+ MCP server, memory brain, auto-revert test runner, and 6-tab local Web Studio for AI coding assistants. |
| **WHY does it exist?** | Because AI agents have amnesia across chats, silently break unrelated files, repeat failed ideas, and burn tokens scanning giant histories. |
| **WHERE does it live?** | **Project memory** lives in Git (`sim_ledger.json`, `SIM_LEDGER.md`, `crsi_rules.jsonl`). **Personal cross-project memory & HMAC locks** live in `~/.crsi/` (or `$CRSI_HOME/.crsi/`). **Local traces & caches** live in `.crsi_local/` and `.crsi_index.sqlite` (gitignored). |
| **HOW does it work?** | `Orient & Retrieve (MCP)` → `Advise` → `Isolate (snapshot or worktree)` → `Edit` → `Evaluate (deterministic script)` → `Keep or Auto-Revert` → `Code-Only SHA-256 Score Update`. |
| **WHEN should you use it?** | Whenever an AI edits code, tests, rules, or configs where regressions or repeated mistakes waste your time. **Skip it** for pure Q&A or 1-word typos. |

---

## 4. The Complete Workflow Flowchart

```mermaid
flowchart TD
    A["1. Orient & Retrieve (crsi-mcp)<br/>crsi_orient + crsi_retrieve"] --> B["2. Plan & Check Traps<br/>crsi_advise / crsi-sim advise"]
    B --> C{"How many files?"}
    C -->|"1-2 existing files"| D1["3a. crsi-run snapshot<br/>(backup + baseline score)"]
    C -->|"New or 3+ files"| D2["3b. crsi-run worktree start<br/>(isolated Git folder)"]
    D1 --> E["4. Make ONE Focused Edit"]
    D2 --> E
    E --> F["5. crsi-run evaluate<br/>(Tier 1 fast gate -> Tier 2 full eval)"]
    F --> G{"Did all checks pass<br/>with 0 blocking failures?"}
    G -->|"YES (Accepted)"| H["Keep / Promote Edit<br/>Log Accepted + Update SHA-256 Scoreboard"]
    G -->|"NO (Rejected)"| I["AUTO-REVERT / DISCARD<br/>Restore exact baseline + Log Rejected"]
    H --> J["6. Scoped commit (--auto-commit)<br/>verified code + sim_ledger.json + SIM_LEDGER.md"]
    I --> K["Next attempt reads Rejected lesson<br/>and tries a different approach"]
    K --> B
```

> **Parallel Agent Windows:** Multiple agents can work on the same repo simultaneously using `--session <name> --owned-paths <paths...>` on `crsi-run worktree start` and `--session <name> --auto-commit` on `worktree evaluate` (each gets an isolated worktree, ownership checks, and a scoped `git commit --only`).

---

## 5. The 4-Shelf Memory Brain & Verified Scoreboard

`crsi-kit` separates memory by **evidence strength** so casual chat ideas never masquerade as proven engineering rules:

```mermaid
flowchart LR
    subgraph S1["Shelf 1: Episodes (Raw History)"]
        E1["sim_ledger.json + ~/.crsi/lessons.jsonl"]
        E2["Accepted / Rejected / score / error signatures"]
    end
    subgraph S2["Shelf 2: Conditional Rules (Proven Laws)"]
        R1["crsi_rules.jsonl + ~/.crsi/global_rules.jsonl"]
        R2["WHEN X -> DO Y / AVOID Z + EXCEPTIONS"]
    end
    subgraph S3["Shelf 3: Generalized Gists & Layer C Notes"]
        G1["~/.crsi/gists.jsonl + conversations.jsonl"]
        G2["<=400-char takeaways & human 5W1H logs"]
    end
    S1 -->|"Human approves"| S2
    S1 & S2 & S3 --> MCP["crsi-mcp + .crsi_index.sqlite<br/>Sparse Top-K Retrieval"]
    MCP -->|"Logs retrieval_trace.jsonl"| SCORE["Verified Memory Scoreboard<br/>(SHA-256 Wilson 0-100)"]
    SCORE -->|">=3 wins, >=85.0, 0 reg"| SKILL["Hardened Skills<br/>(Read-Only SHA-256 Tools)"]
```

### When Does the Verified Memory Scoreboard Populate?
- **Starts honestly `Unscored (null)` (`mcp_events_attached: false`):** No fake default scores.
- **Populates on real work:** Calling `crsi_retrieve` via `crsi-mcp` logs `.crsi_local/retrieval_trace.jsonl`; finishing `crsi-run evaluate` / `worktree evaluate` attaches the real test verdict into `.crsi_local/memory_outcomes.jsonl` (`mcp_events_attached: true`, SHA-256 chained).
- **Graduates proven habits:** Conservative Wilson lower-bound scoring climbs smoothly with repeated verified wins; at `>= 3` wins, `>= 85.0`, and `0` regressions, a memory turns **`Compile Ready`** for graduation into a read-only **Hardened Skill**.

---

## 6. Your 5-Minute Hands-On Tour

1. **Check workspace health in 1 second:**
   ```bash
   python eval_suite/eval.py --fast-only --card
   ```
2. **Launch the 6-tab Local Web Studio & open Visual Guide:**
   ```bash
   crsi-ui
   ```
   Click the **Visual Guide** tab (or any **`?`** button on a card) for numbered callouts, *Good vs. Warning* examples, and exact *When It Updates* triggers.
3. **See pre-edit trap spotting live:**
   ```bash
   crsi-sim advise --target crsi_kit/sim_store.py --rationale "update windows file lock retry"
   ```
4. **Dive deeper only if needed:** Full CLI flags, JSON schemas, Wilson math, and trust boundaries live in **[TECHNICAL_REFERENCE.md](TECHNICAL_REFERENCE.md)**.
