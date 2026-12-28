# LocalCortex (`crsi-kit` `v1.0.0`) — Local Memory, Safety Airbag & Auto-Undo for AI Assistants

**In plain English:** AI coding assistants are brilliant, but they get **amnesia** every time you open a new chat or switch models—so they forget your rules, break working files, and repeat the exact same failed edits.

**LocalCortex** is a `crsi-kit` local memory, safety airbag, and auto-undo harness that wraps three calm, 100% local safety layers around your AI assistant *(Antigravity, VS Code, Cursor, Gemini Web, or terminal workflows)* without modifying LLM weights or requiring paid APIs:

1. **Persistent Memory (`crsi-mcp` + SIM Diary):** Automatically briefs every new chat with only the top relevant lessons, proven rules, and short takeaways—no giant prompt dumps.
2. **Safety Airbag & Auto-Undo (`crsi-run`):** Saves a clean copy (or isolated Git worktree) before edits, runs your real checks, keeps verified wins, and **automatically undoes** anything that breaks.
3. **Self-Documenting Local Web Studio (`crsi-ui`):** A free, offline browser dashboard (`127.0.0.1`) with a built-in **Visual Guide** tab and inline `?` plain-English explainers so you always know what every chart, badge, and score means.

> **A Note from the Creator (Hobbyist & Curious Builder):** I am a tech-savvy hobbyist—**not** a professional AI research lab or formal benchmark organization. I built `crsi-kit` to solve my own daily frustrations with AI assistants (forgetting rules across chats, repeating broken edits, burning context) and out of genuine curiosity. I share it openly under MIT with honest numbers—including what is *not* proven yet—in case it helps other solo or budget-constrained builders too.

---

## Start Here — Pick Your Path (Don't Read Everything!)

| Who You Are | Open This Only | What You Actually Do |
| :--- | :--- | :--- |
| **Non-Coder (No Terminal / No Editor)** | [non_coder_pack/README_NON_CODERS.md](non_coder_pack/README_NON_CODERS.md) | 3 clicks: Google Sheet + Gemini Web prompt + zero-install offline viewer. |
| **First-Time / Feeling Overwhelmed** | [SIMPLE_GUIDE.md](SIMPLE_GUIDE.md) | 2-minute plain-English overview—only 2–3 commands; your AI runs the rest. |
| **Visual Learner (80/20 Feynman Guide)** | [docs/CRSI_80_20_FEYNMAN_GUIDE.md](docs/CRSI_80_20_FEYNMAN_GUIDE.md) | Plain-English mental model + clickable offline [HTML Handbook](docs/CRSI_80_20_FEYNMAN_GUIDE.html). |
| **Fresh PC Setup & Full User Guide** | [docs/SETUP_AND_USER_GUIDE.md](docs/SETUP_AND_USER_GUIDE.md) | Step-by-step Windows/macOS/Linux setup, multi-project usage & 6-tab Studio tour. |
| **Developer (Daily Workflow)** | **Daily Use (10-Line Card)** below | Install once → connect `crsi-mcp` → initialize any repo & launch `crsi-ui`. |
| **Upgrading an Older Version** | [docs/UPGRADE_GUIDE.md](docs/UPGRADE_GUIDE.md) | Backup-first `crsi-sim upgrade` (100% zero memory loss across versions & PCs). |
| **Deep Technical Reference (20%)** | [docs/TECHNICAL_REFERENCE.md](docs/TECHNICAL_REFERENCE.md) | Full CLI flags, `crsi.eval.v1`, SHA-256 chain, Wilson math, MCP JSON-RPC & trust model. |

---

## See It Live — Local Web Studio (`crsi-ui` · Dark Theme, 100% Local, Zero CDNs)

<!-- V100_SCREENSHOTS:START -->
**1. Live Verified Memory Scoreboard (`Overview & Learning` — Dark Theme, Real SHA-256 Outcomes)**
![CRSI Studio — Live Verified Memory Scoreboard](screenshots_images/crsi_ui_overview_dark_v100.png)

**2. Built-In Visual Guide Tab (`100% Offline`, Numbered Callouts + Good vs. Warning Examples)**
![CRSI Studio — Built-In Visual Guide](screenshots_images/crsi_ui_visual_guide_dark_v100.png)

<details>
<summary><strong>More Dark-Theme Screenshots: Code Map (0-Token AST) &amp; 6-Node Safety Pipeline</strong></summary>

**3. Zero-Token Code Map &amp; Plan 0–12 Roadmap (`Code Map`)**
![CRSI Studio — Zero-Token Code Map](screenshots_images/crsi_ui_codemap_dark_v100.png)

**4. Live 6-Node Safety Loop, Score Trajectory &amp; Pre-Edit Risk Check (`Full Controls &amp; Memory`)**
![CRSI Studio — Full Controls and Safety Pipeline](screenshots_images/crsi_ui_controls_or_proof_dark_v100.png)

</details>
<!-- V100_SCREENSHOTS:END -->

`crsi-ui` opens locally at `http://127.0.0.1:8765` with **6 plain-English tabs** (Light & Dark themes, zero external CDNs, plus a **Hide Local Path** privacy toggle for clean screenshots):
- **Overview & Learning** — 5-line Health Card, rolling 10-run pass/rollback trends, and the live **Verified Memory Scoreboard**.
- **Visual Guide** — Built-in annotated tour with numbered callouts (`1–4`), *Good vs. Warning* examples, and *When It Updates* triggers (plus inline `?` buttons on key cards).
- **Proof & Approvals** — Auditable scorecards, Human Approval Queue for cross-project rules, and 1-click data Inspect/Export/Delete.
- **Code Map** — Zero-token live Python AST dependency diagram, blast-radius inspector, and Plan 0–12 roadmap.
- **Session Notes** — Private Layer C human decision log (5W1H + 80/20 Pareto) kept out of AI context bloat.
- **Full Controls & Memory** — Live 6-node safety pipeline, before/after diffs, Pre-Edit Risk Advisor, and BM25 search.

---

## What `crsi-kit` Can Do For You

- **Auto-Orienting Memory Across Chats & Models (`crsi-mcp`):** One setup command connects a local MCP server (`crsi_orient`, `crsi_retrieve`, `crsi_advise`, `crsi_log_turn`, `crsi_skills`) so your AI reads only the top matching rules and lessons—leaving `0` stray files in uninitialized folders.
- **Safe Auto-Undo Edits (`crsi-run`):** Snapshots 1–2 files or spins up an isolated Git worktree for multi-file edits. If your tests fail or a security gate trips, `crsi-kit` restores your exact baseline automatically and logs the failure as `Rejected`.
- **Code-Verified Memory Scores (Zero AI Self-Grading):** New rules and lessons start honestly **`Unscored (null)`**. Whenever your AI retrieves a memory (`crsi_retrieve`) and runs a real `crsi-run` test cycle, Python computes a tamper-evident **SHA-256-chained** score (`0–100`) from real pass/fail outcomes—never LLM opinions.
- **Living 2-Tier Skills & Algorithmic Lifecycle (Plan 13):** Proven `Accepted`/`Rejected` ledger patterns auto-compile into portable **Tier-1 workflow skills** (`crsi_skills/workflows/`), while deterministic helpers graduate via isolated `unittest` + SHA-256 read-only locks into **Tier-2 hardened Python skills** (`crsi_skills/`), ranked with pure-stdlib ACT-R activation + Wilson utility (`crsi-sim skill list|queue|compile|harden|lifecycle|run`).
- **Persistent User Taste, External Skill Router & Handoff:** Compact cross-window style/verification preferences (`<= 200` tokens, `crsi-sim taste show|set|reset`), reference-only external `SKILL.md` search with zero copied code (`crsi-sim skill external --query "<topic>"`), and copy-paste next-window handoff prompts (`crsi-sim handoff show|save|prompt`).
- **100% Zero-Dependency Core & Privacy-First:** Pure Python 3.11+ standard library (with built-in SQLite FTS5), local-only storage, and an automated privacy gate (`tests/test_hygiene.py`) that blocks personal paths, emails, keys, or Drive IDs from leaking into Git.

### When Does the Verified Memory Scoreboard Populate?
1. **Starts honestly empty (`Unscored (null)`, `mcp_events_attached: false`):** `crsi-kit` never invents fake starting scores.
2. **Retrieve before editing:** Your AI calls `crsi_retrieve` via `crsi-mcp` (logging a local retrieval trace in `.crsi_local/retrieval_trace.jsonl`).
3. **Evaluate via `crsi-run`:** Running `crsi-run evaluate` or `crsi-run worktree evaluate` attaches real test results into the SHA-256-chained `.crsi_local/memory_outcomes.jsonl` log (`mcp_events_attached: true`).
4. **Watch scores climb to `Compile Ready`:** Consistent verified wins raise a memory's conservative score (`0–100`); at `>= 3` wins, `>= 85.0`, and `0` regressions, it qualifies to graduate into a **Hardened Skill**.

---

## 3-Step Quickstart & Daily Use (10-Line Card)

Requires **Python 3.11+** and **Git** (Windows, macOS, or Linux; zero third-party runtime dependencies).

```bash
# 1. One-time PC install
git clone https://github.com/JamesGuillermo/LocalCortex.git && cd LocalCortex
pip install -e . --no-deps --no-build-isolation
crsi-setup --install-mcp                               # Register local crsi-mcp + global rule

# 2. One-time per project & live Studio
crsi-init . --gitignore-convo-log                      # Diary, eval_suite/eval.py & START_PROMPT.md
crsi-ui                                                # Local 6-tab Studio (http://127.0.0.1:8765)

# 3. Daily safe loop (your AI runs these once you paste Box 0 from START_PROMPT.md)
crsi-status --query "<task>" --context-budget 800      # Or crsi_orient + crsi_retrieve via crsi-mcp
crsi-sim advise --target <file> --rationale "<plan>"   # Pre-edit risk check before modifying code
crsi-run snapshot --target <file> --eval-cmd "<cmd>"   # 1-2 files -> edit -> crsi-run evaluate [--auto-commit] ...
crsi-run worktree start --eval-cmd "<cmd>"             # New/3+ files -> edit -> crsi-run worktree evaluate [--auto-commit] ...
crsi-run worktree start --session track-a --owned-paths src/a/ --eval-cmd "<cmd>"  # Parallel agents (disjoint ownership + scoped git commit --only)
```

*(Want to use Google Sheets + Gemini Web without a terminal? See [non_coder_pack/README_NON_CODERS.md](non_coder_pack/README_NON_CODERS.md).)*

---

## Honest `v1.0.0` Proof Summary

We publish real verification results alongside explicit caveats—**no inflated claims**:

- **Engineering & Architecture Complete:** **Plans 0–13** and **AEGL Phases 0–5** are implemented and self-hosted inside `Learning_RSI` itself (zero-dependency Python 3.11+ stdlib core, fail-closed `crsi.eval.v1`, CoALA 4×3 memory firewall, local MCP server, SHA-256 verified memory scoring, living 2-tier skills with ACT-R/Wilson lifecycle, persistent user taste, reference-only external skill router, and the self-documenting 6-tab Web Studio).
- **Automated CI (`8/8` Green):** Every push runs modular unit tests, privacy hygiene, Python 3.11 compatibility checks, workflow evaluators, and the 65-check Readiness Simulator across **Ubuntu & Windows × Python 3.11, 3.12, and 3.13**, plus `ruff` lint + coverage and optional `scikit-learn` ML jobs ([.github/workflows/ci.yml](.github/workflows/ci.yml)).
- **Offline Mechanism Check:** Run `python examples/sim_ab_benchmark/run_ab_benchmark.py` (< 3s) — a deterministic **scripted** mechanism regression benchmark verifying duplicate blocking (`11 -> 0`) and auto-revert (`1 -> 0` unreverted regressions), explicitly labeled as a mechanism check rather than an empirical live-LLM claim.
- **Honest Caveats (What Is *Not* Claimed):**
  - Unmeasured real LLM provider token/USD costs stay strictly **`null` (`not_assessable`)**—local file-size ratios are labeled as estimates only.
  - Plan `10.4` blind scoring was closed via dual isolated automated auditors (`independent_agent_qa`, `120/120` exact match); `human_scoring_status` remains explicitly `"pending"`. Plan `11.4` keeps genuine human trials (`2/8` on `T02`) strictly separate from automated paired agent runs (`8/8`).
  - Optional **AEGL-6.1 Stage B** (live benchmark expansion) is intentionally paused on branch `wip/aegl-6.1` and is not required for `v1.0.0`.
  - On Windows and macOS, `crsi-run` enforces argv/process-tree/timeout boundaries (`host-argv` / `--trusted-exec`), not OS filesystem/network sandboxing (`--sandbox` requires Linux `bubblewrap` and fails closed everywhere else).

---

## Documentation Map

| Guide | Best For |
| :--- | :--- |
| [SIMPLE_GUIDE.md](SIMPLE_GUIDE.md) | 2-minute plain-English start & folder decoder |
| [docs/CRSI_80_20_FEYNMAN_GUIDE.md](docs/CRSI_80_20_FEYNMAN_GUIDE.md) & [HTML](docs/CRSI_80_20_FEYNMAN_GUIDE.html) | Visual 80/20 Feynman mental model & interactive flow simulator |
| [docs/SETUP_AND_USER_GUIDE.md](docs/SETUP_AND_USER_GUIDE.md) | Fresh PC install, multi-project workflow & 6-tab `crsi-ui` walkthrough |
| [STEP_BY_STEP_PLAYBOOK.md](STEP_BY_STEP_PLAYBOOK.md) | Stack-specific recipes (Sheets/Apps Script, Full-Stack Web, Gmail, Docs/Slides, Colab, WSL) |
| [docs/UPGRADE_GUIDE.md](docs/UPGRADE_GUIDE.md) | Zero-loss `crsi-sim upgrade` across versions and multiple PCs |
| [docs/HORIZON1_PROGRESS_SNAPSHOT.md](docs/HORIZON1_PROGRESS_SNAPSHOT.md) | Full `v1.0.0` release status & historical Horizon-1 / Plan 12 audit trail |
| [docs/TECHNICAL_REFERENCE.md](docs/TECHNICAL_REFERENCE.md) | Full CLI flags, schemas, Wilson scoring math, MCP JSON-RPC & repo map |
| [docs/COGNITIVE_MEMORY_ARCHITECTURE.md](docs/COGNITIVE_MEMORY_ARCHITECTURE.md) | CoALA 4×3 dual-layer memory schema, salience decay & promotion firewall |
| [docs/EVALUATOR_CONTRACT.md](docs/EVALUATOR_CONTRACT.md) | Strict `crsi.eval.v1` JSON schema & anti-tamper rules |
| [docs/EXECUTION_THREAT_MODEL.md](docs/EXECUTION_THREAT_MODEL.md) & [SECURITY.md](SECURITY.md) | Trust boundaries, Linux `bwrap` sandbox spec & vulnerability reporting |
| [docs/GLOSSARY.md](docs/GLOSSARY.md) & [CONTRIBUTING.md](CONTRIBUTING.md) | Terms reference and contributor/PR checklist |

Licensed under the [MIT License](LICENSE).
