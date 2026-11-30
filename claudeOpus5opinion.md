# Independent Review of `crsi-kit` (v0.6.0)

**Reviewer:** Claude Opus 5.5
**Date:** 2026-11-30
**Scope:** The whole system (code, tests, benchmarks, docs, and how it was built) compared against its stated main goal.
**Constraint:** Review only. I changed no code or behavior. This file is the only thing I created.

---

## 0. TL;DR (The Short Answer)

| Question | Answer |
| :--- | :--- |
| Does the system match the main goal (CRSI + SIM from `arXiv:2611.18856v1`)? | **Mostly yes for the mechanics, partly for the spirit.** The Proposer → Evaluator → Selector loop, the SIM ledger, the duplicate-rejection guard, and the cross-model handoff are all real and well tested. But it has drifted from "optimize an agent **harness** across model swaps" toward "a general safety wrapper for AI code edits". That's useful, but it's a different product. |
| Is it well engineered? | **Yes, unusually so for a personal project.** It has zero dependencies, atomic writes, cross-process locks, path confinement, an evaluator anti-tamper check, 43 unit tests, a 32-check readiness sim, and a 6-job CI matrix (Ubuntu + Windows). |
| Did the system use its own tools to improve itself (v0.3 → v0.6)? | **No. This is the biggest finding.** The repo's own `sim_ledger.json` still has only **7 entries, all from 2026-11-29**, from the original triage example, and it's still on **schema `1.0`**. **None** of the Track 1–4 work (v0.3.0 → v0.6.0) went through `crsi-run snapshot/evaluate`, and none of it was logged as SIM entries. The versions were built by editing files directly and running `unittest` + the readiness sim by hand. So the version history is **not** a CRSI + SIM trace. |
| Is the "SIM vs no-SIM" benchmark proof that it works? | **No, not in a scientific sense.** It is a scripted simulation where the `no-SIM` arm is *programmed* to repeat failed attempts. It shows the mechanisms behave as designed. It doesn't measure whether real models, given SIM, actually improve. |
| Overall grade | **Engineering: A- · Alignment with research goal: B- · Evidence that it works: C · Dogfooding: F (so far)** |

---

## 1. What the Main Goal Actually Is

From `RSI_for_workflow_automation.txt` (your own research notes on the paper):

> Optimize an **agent harness** (prompts, rules, skills, tool wrappers, verification checks) rather than model weights. When you move that harness to a **new model** or a **new project**, it regresses, because the new run forgets *why* each edit was made and *what already failed*. **SIM** fixes this with a structured ledger (problem → rationale → predicted vs. observed outcome → model/context, **including failed edits**), so an outer **Proposer → Evaluator → Selector** loop keeps improving across model swaps.

Your Phase 1 plan in that file also says explicitly:
1. Build a small measurable benchmark plus a grader.
2. Run 3–5 CRSI cycles on Model A, **logging failures too**.
3. **Switch models** and run 2 more cycles that read `sim_ledger.json`, and **watch SIM stop repeated rejected edits**.

That is the bar I measure against below.

---

## 2. Alignment Scorecard

| Paper concept | What `crsi-kit` implements | Verdict |
| :--- | :--- | :--- |
| Structured SIM ledger (problem, rationale, predicted vs. observed, model, context, failures) | `sim_ledger.json` v1.2 + `SIM_LEDGER.md`, with `problem_id`, `rationale`, `predicted_outcome`, `observed_outcome`, `model`, `verdict`, telemetry, and `failure_signatures` | ✅ **Strong.** A faithful and richer version of the paper's schema. |
| Proposer → Evaluator → Selector loop | `crsi-run snapshot` → edit → `crsi-run evaluate` (gate + auto-revert + log) | ✅ **Strong.** Real, atomic, and well guarded. |
| Never repeat failed edits | Duplicate-rejection guard, `crsi-status` open-rejections list, BM25 retrieval, risk advisor | ✅ **Good.** The guard is *lexical* (word overlap), not *semantic*. A model can repeat a failed idea in different words and get past it. |
| Survive **model swaps** | `crsi-status` handoff briefing, `START_PROMPT.md`, `AGENTS.md` rules, context budget | ✅ **Good mechanics**, ⚠️ **never measured with real model swaps.** |
| Optimize the **harness** (rules, skills, prompts) | It mostly gates edits to **project code** (`src/auth.ts`, `firestore.rules`, …). Nothing proposes or evaluates changes to `.agents/rules`, skills, or `START_PROMPT.md` themselves. | ⚠️ **Drifted.** The paper's core object (the harness) is not what the loop optimizes. |
| Cross-project / cross-dataset transfer | `~/.crsi/lessons.jsonl` + `--include-global` search + community export | ✅ Present. ⚠️ It's per machine (see the multi-device section). |
| Evidence the loop improves outcomes | Scripted A/B benchmark + one real 10-case triage example (7 ledger entries) | ⚠️ **Weak.** Only the 7-entry triage example is a real CRSI trace. |
| Graduate proven fixes into rules/skills (`/learn`) | Not implemented. Accepted lessons stay in the ledger and never get promoted into `AGENTS.md`/skills automatically. | ❌ **Missing**, even though your research notes call it out. |

---

## 3. What Is Genuinely Good (Credit Where Due)

1. **Zero-dependency core.** Pure Python 3.11+ stdlib (including SQLite FTS5) means it installs anywhere with `pip install -e .`. That's a real portability advantage for your "other devices" plan.
2. **Safety engineering is serious.** It has atomic writes, Windows NTFS `DELETE_PENDING` handling, lockfiles, path confinement (`../` and symlinks blocked), SHA-256 evaluator anti-tamper, hard `blocking_failures` gates, `CI=true` + timeouts that kill hung process trees, and non-target change detection. Most AI-agent tooling skips all of this.
3. **Tests and CI are real.** 43 unit tests, a privacy hygiene scan, a 32-check end-to-end readiness sim, and a 6-job OS × Python matrix that has actually caught real Windows bugs.
4. **The handoff idea is right.** `crsi-status --query ... --context-budget N` is the best piece of the system for your actual daily problem: a new chat or new model that knows nothing.
5. **Human-friendly layers.** Plan-first prompts, a non-coder Sheets pack, an offline HTML viewer, and the localhost Studio. You clearly designed it for real people, not only for yourself.
6. **Optional ML done responsibly.** It's opt-in, has a minimum-history threshold, uses no post-edit features (no target leakage), and has a stdlib fallback. Most projects would have bolted on a heavy model instead.

---

## 4. Brutal and Honest Problems

### 4.1 The system did not eat its own cooking ❗ (Most important)
- The repo's `sim_ledger.json` holds **7 entries**, all dated **2026-11-29**, all from the Workspace triage example. It's still **schema `1.0`**. The system's own v1.2 telemetry was never applied to its own ledger.
- From v0.3.0 to v0.6.0 there were 4 tracks, about 16 phases, and several real bugs: the Windows CI failures, the `DELETE_PENDING` race, the worktree untracked-file bug, and the Phase 3 blend assertion. **None of them were logged as `Rejected`/`Accepted` SIM entries.** That was exactly the high-value failure memory the paper is about, and it was lost into chat transcripts.
- **Consequence:** If a new model picked up this repo today and ran `crsi-status`, it would learn nothing about why `file_lock` retries on `PermissionError`, why `_CI_SCALE` exists, or why worktrees mirror untracked files. The project that preaches SIM has amnesia about itself.

### 4.2 The A/B benchmark proves the mechanism by construction
- In `examples/sim_ab_benchmark/run_ab_benchmark.py`, the `no-SIM` arm is a scripted, stateless agent that *by design* re-tries known-bad attempts, and the `CRSI+SIM` arm is the same script with the guard on. The result (`1/6 → 6/6`, `11 → 0` repeats) is close to guaranteed by the setup.
- That's fine as a **regression test** for the guard, revert, and tiering behavior. It is **not** evidence that real LLMs improve with SIM. The README table currently reads like an empirical result. A skeptical reader will see through it, and it slightly undermines the project's credibility.

### 4.3 Harness drift: it became a code-edit safety wrapper
- The paper optimizes the **harness** (rules, skills, prompts, tool wrappers). `crsi-kit` mostly gates **application code** edits. Nothing in the loop measures whether a change to `AGENTS.md`, a skill, or `START_PROMPT.md` makes a *model* perform better on a task suite.
- **Result:** You built an excellent "safe AI edit" tool, but the "recursive self-improvement of the agent's own harness" part is mostly manual.

### 4.4 Enforcement depends on the AI agreeing to follow rules
- Nothing *forces* an agent to run `crsi-status`, `crsi-sim advise`, or `crsi-run`. It relies on `AGENTS.md` / `START_PROMPT.md` compliance. In practice, models skip steps, especially when a user says "just fix it". There's no pre-commit hook, no git hook, and no IDE hook that blocks an unlogged edit.
- This session is the proof: even the agent building the tool didn't route its own edits through the tool.

### 4.5 The risk advisor is hand-tuned heuristics presented with precision
- The weights (`+0.45`, `+0.20`, `+0.10`, thresholds `0.35`/`0.65`) are reasonable guesses but **uncalibrated**. Nobody measured whether "high" predicts rejection more often than "low" on real ledgers.
- The `stdlib_nb` readiness check uses **perfectly separable synthetic data** (`firestore.rules`/"wildcard bypass" vs `copy_utils.py`/"tooltip"), so `1.00 vs 0.00` says nothing about real-world accuracy.
- Realistically, most personal projects will never reach 25+ *labeled* entries per repo, so the ML path will rarely activate. It's well built, but low value right now.

### 4.6 Feature surface is larger than the evidence base
- In about 2 days, the project gained FTS5/BM25, a context budget, an eval cache, tiered eval, git worktrees, a risk advisor, an ML extra, a web studio with SSE, cloud sync, community export, five Workspace workflows, and a non-coder pack. Every feature works and is tested, but **the core hypothesis ("SIM makes real model swaps better") has one 7-entry real trace behind it.**
- Each new feature adds maintenance and cognitive load for new users. `STEP_BY_STEP_PLAYBOOK.md` is now long enough that a beginner may freeze.

### 4.7 Smaller technical concerns (worth knowing, not urgent)
- **Auto-revert is target-scoped.** Files outside `--target` are detected but not reverted (documented, but easy to forget). Worktree mode fixes this only for Git repos.
- **Lexical duplicate guard.** "Disable RLS" vs "turn off row level security" may not match. BM25 helps in `advise`, but the hard guard in `evaluate` is still overlap-based.
- **The ledger in Git across devices** will create merge conflicts on `sim_ledger.json` and `SIM_LEDGER.md` if two machines log entries in parallel. Sequential `SIM-000N` IDs will collide.
- **`~/.crsi/lessons.jsonl` is per machine.** Cross-project memory does not follow you to another PC unless you copy it or build a sync.
- **The root ledger is schema `1.0`.** Backward compatibility works, but the repo's own showcase ledger doesn't demonstrate the v1.2 fields.
- **Model names are hard-coded in docs/examples** ("Gemini 4 Hydrogen (High)", etc.) and will age quickly.

---

## 5. Recommended Improvements and Fixes (Prioritized)

> These are suggestions only. I did not implement any of them.

### P0: Do These First (Credibility and Core Goal)
1. **Dogfood from now on.** Every future change to `crsi-kit` itself should go through `crsi-run snapshot … --eval-cmd "python -m unittest discover -s tests"` → edit → `crsi-run evaluate …`, or `crsi-run worktree` for multi-file work.
2. **Backfill the lost lessons.** Add about 8–12 honest SIM entries for the real v0.3–v0.6 events: the Windows CI `tsc` timeout, the atomic-replace retries, `DELETE_PENDING` in `file_lock`, the `_CI_SCALE` Linux jitter, the worktree untracked-file bug, the blend-assertion fix, and the `init_ledger(project=…)` / `append_entry` signature mistakes made in Phase 4. Mark each one `Rejected` or `Accepted` with its real rationale.
3. **Upgrade the root ledger to schema 1.2** so the repo demonstrates its own telemetry.
4. **Relabel the A/B benchmark honestly.** Call it a *"mechanism simulation / regression benchmark"* in the README. Add one sentence: *"Scripted agents; not a measurement of real LLM behavior."*
5. **Run one real cross-model experiment** (the experiment your research notes planned): one fixed task suite (for example, the 10-case triage eval plus 5 code-repair tasks), Model A for 5 cycles, then a fresh chat on Model B for 3 cycles **with** `crsi-status`, and a fresh chat on Model B for 3 cycles **without** it. Log everything. Even an N=1 real result beats a perfect synthetic one.

### P1: Close the Gap to the Paper
6. **Harness-optimization mode.** Let `--target` officially include `AGENTS.md`, `.agents/rules/*`, skills, and `START_PROMPT.md`, with an evaluator that runs a **model** on a task suite (via `gemini-api`, or a subagent as the "Executor" role). This is the actual CRSI loop from the paper.
7. **`/learn` graduation.** Add a command like `crsi-sim promote SIM-00xx` that turns a proven `Accepted` lesson (or a repeated `Rejected` pattern) into a managed bullet in `AGENTS.md`'s CRSI block, so the harness itself evolves.
8. **Semantic duplicate guard.** In `evaluate`, also block when BM25 similarity to an open `Rejected` entry under the same `problem_id` is above a threshold, not only on word overlap.

### P2: Enforcement and Multi-Device
9. **Optional git `pre-commit` hook** (installed by `crsi-init --hooks`) that warns or blocks when tracked files changed but no SIM entry was logged since the last commit.
10. **Collision-free IDs for multi-device:** use something like `SIM-<device>-<ulid>` or a timestamp-plus-hash ID, and add a `crsi-sim merge` that unions two ledgers by ID.
11. **Portable cross-project memory:** `crsi-sync` export/import for `~/.crsi/lessons.jsonl` (with PII sanitizing already in place), so lessons follow you to a new device.
12. **Device context in entries:** record OS, Python version, and machine alias, so Windows-only lessons (like `DELETE_PENDING`) aren't misapplied on Linux.

### P3: Hygiene and Simplicity
13. **Calibrate the risk advisor** once real entries exist: report how often each risk level actually got Rejected, and adjust the weights from data.
14. **Shorter entry door:** a 10-line "Daily Use" card at the top of `README.md`. Keep the playbook as the reference, not the starting point.
15. **Replace hard-coded model names** in docs with placeholders like `<your-model>`.
16. **Freeze features for a while.** No new capabilities until P0 items 1, 2, and 5 are done. The system has enough features; it needs evidence.

---

## 6. "Does It Generate CRSI + SIM On Its Own?" (For Your Multi-Device Plan)

**Short answer: no, not yet.** Here's exactly what is and isn't true today:

| Claim | Reality |
| :--- | :--- |
| `crsi-kit` *can* record CRSI + SIM for any project, including itself | ✅ True. The tooling works. |
| The v0.2 → v0.6 history *is* a CRSI + SIM trace | ❌ False. It's a normal git history. The SIM ledger did not record it. |
| A new device will "inherit" the lessons from building v0.3–v0.6 | ❌ Not today. Those lessons live in chat transcripts and in commit messages (weakly), not in `sim_ledger.json`. |
| It self-improves autonomously | ❌ No. A human or agent must choose to run the loop. Nothing proposes improvements to `crsi-kit` on its own. |

**What to do before moving to other devices:**
1. Backfill the lost lessons (P0 #2) and upgrade the ledger to v1.2 (P0 #3), then commit.
2. From then on, route every change through `crsi-run` (P0 #1). Then `git pull` on the new device brings the full memory along.
3. Copy `~/.crsi/lessons.jsonl` (and `~/.crsi/profiles.json` if you use cloud sync) to the new device manually until P2 #11 exists.
4. On the new device, run `pip install -e . --no-deps --no-build-isolation`, `crsi-setup --install-antigravity`, and `python examples/readiness_sim/run_readiness_sim.py` to confirm 32/32 before trusting it.
5. Avoid logging entries on two devices in parallel until P2 #10 (collision-free IDs) exists. Pull before you start, push when you finish.

---

## 7. Step-by-Step: What to Do in Every New Chat Window or New Model

### Do you need to point at specific files first?
**Yes, briefly.** Rules files (`AGENTS.md`, `.agents/rules/…`) are *usually* auto-loaded by Antigravity, Cursor, and Copilot, but models often skim or skip them. Spending one opening message on orientation prevents most mistakes. You don't have to list every file. Make the agent **run `crsi-status` and read its output** before anything else.

### The 5-Step Ritual (Copy and Adapt)

**Step 1: Open the chat in the project folder** (the workspace root that contains `sim_ledger.json`).

**Step 2: Send this orientation message first, before your real request:**
> Before doing anything:
> 1. Read `AGENTS.md` and `START_PROMPT.md`.
> 2. Run `crsi-status --query "<a few words about today's task>" --context-budget 800` and read the output.
> 3. If it shows a pending snapshot or worktree, tell me. Don't start new work until we resolve it (`crsi-run status`, then `crsi-run abort` or finish with `crsi-run evaluate`).
> 4. Summarize in 5 bullets what you learned (open Rejected ideas, recent changes, anything relevant to my task).
> Do NOT edit any files yet.

**Step 3: Give your actual request and ask for a plan only:**
> My goal: <what you want>. Relevant files I know about: <file1>, <file2>.
> Give me a plain-English plan first. For any risky file, run `crsi-sim advise --target <file> --rationale "<plan>"` and show me the risk level. Wait for my approval.

**Step 4: Approve one step at a time, and insist on the loop:**
> Approved: Step 1 only. Use `crsi-run snapshot --target <files> --eval-cmd "<the test command>"`, make ONE focused change, then `crsi-run evaluate --problem-id <ID> --model "<model name>" --rationale "..." --predicted "..."`. For 3+ files, use `crsi-run worktree` instead. Show me the verdict.

**Step 5: Before you close the chat:**
> Run `crsi-status` again and confirm: no pending snapshot or worktree, and today's attempts (including failures) are in `sim_ledger.json`. Then commit `sim_ledger.json` and `SIM_LEDGER.md` with the code.

### For *this* repo (`Learning_RSI`) specifically
Add to Step 2:
> Also read `README.md` and `STEP_BY_STEP_PLAYBOOK.md`. The evaluator for this repo is `python -m unittest discover -s tests -v` (fast) and `python examples/readiness_sim/run_readiness_sim.py` (full). Use them as `--fast-eval-cmd` and `--eval-cmd`.

### When you switch models mid-chat
Repeat **Step 2 only**. A switched model in the same window still benefits from a fresh `crsi-status`, because it may not trust or fully read the earlier context.

### Quick rules of thumb
- **Just chatting or brainstorming?** Skip the ritual and talk directly. Use it whenever **files will change**.
- **Never** let an agent "just fix it" across many files without `crsi-run`. That's exactly how the v0.3–v0.6 lessons got lost.
- **Always log failures.** A `Rejected` entry is worth more than an `Accepted` one for the next model.

---

## 8. Final Opinion

You built a **well-engineered, thoughtfully safe, and genuinely portable** toolkit. The engineering quality is real and better than most open-source agent tooling I've seen at this size. The handoff briefing and the snapshot/evaluate/revert loop are the parts that will matter most in daily use.

But right now the project is **a very good set of tools for doing CRSI + SIM, not yet a demonstration of CRSI + SIM.** Its own development skipped the loop, its headline benchmark is synthetic, and the paper's central object (the agent harness improving across model swaps) is only partly addressed.

The good news: the fix doesn't need more features. It needs **discipline and evidence.** Use the tool on itself, backfill what was learned, run one honest real-model transfer experiment, and the project goes from "impressive scaffolding" to "credible implementation of the paper". Do that before expanding to other devices, and the memory will travel with you.
