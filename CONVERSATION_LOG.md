# Conversation Log — Learning_RSI

> Human backtracking & learning record (sanitized; never auto-dumped into AI `crsi-status` context).
> **Redaction notice:** Best-effort regex redaction only (sanitize_text / sanitize_convo_text): cannot guarantee detection of natural-language secrets, proprietary context, or private names; human-review before committing to Git or sharing.

---

## Conversation 1 (`CONV-0001` · `Learning_RSI` · effort: `medium` · gemini-4-neon · 2026-12-08 13:42:02)
- **My prompt:**
  > Implement Layer C Global Human Conversation Journal with sample PII replacement, 5W1H + thinking_effort schema, weighted relevance retrieval, crsi-init gitignore choice, and a separate Conversation Journal tab in CRSI Studio preserving Gist Replay.
- **What? (Distilled question):** How do we add a structured, zero-bloat human conversation journal across crsi-kit and CRSI Studio?
- **Summarized response:**
  - **Insight:** Separating Layer C human conversation records (/.crsi/conversations.jsonl) from Layer B AI gists enables full human backtracking and analytics without increasing AI token budgets.
  - **Important things to know:** Global append-only JSONL with sample PII replacement (you@example.com, <USER_HOME>); Weighted relevance query returns top-K compact matches only on demand; crsi-init prompts or accepts --gitignore-convo-log / --commit-convo-log; CRSI Studio adds a separate Conversation Journal tab while keeping Gist Replay intact
  - **Pareto 80/20:** Store structured JSONL once (with 5W1H + thinking_effort) and render Markdown, CSV, and the live Studio tab from the same source.
- **5W1H Breakdown:**
  - **Why:** Humans need structured turn-by-turn backtracking and measurable analytics that session-end AI gists intentionally omit.
  - **How:** Built convo_store.py, convo_export.py, convo_cli.py, crsi-init scaffolding, and the Conversation Journal tab in CRSI Studio.
  - **Why this:** JSONL + weighted retrieval avoids manual Markdown drift and prevents raw transcript token bloat.
  - **Why now:** Completes the 3-layer memory model (Proof, Gists, Human Journal) before running multi-project human trials.
  - **Where:** crsi_kit/convo_store.py, crsi_kit/convo_cli.py, crsi_kit/init_project.py, crsi_kit/ui_dashboard.py, crsi_kit/ui_assets/convo_journal.js
  - **Who:** Solo developers, analysts, and CRSI users reviewing and auditing AI sessions.
- **Trace:** tags: `conversation_journal, layer_c, studio_ui, privacy_hygiene` · SIM: `SIM-0108` · files: `crsi_kit/convo_store.py, crsi_kit/convo_cli.py, crsi_kit/ui_assets/convo_journal.js`

---

## Conversation 2 (`CONV-0002` · `Learning_RSI` · effort: `medium` · gemini-4-neon · 2026-12-08 13:50:38)
- **My prompt:**
  > Where is CONV-0001 in the Conversation Journal tab, is this committed and pushed to main? Fix the card rendering, include this convo and CONV-0001 in CONVERSATION_LOG.md, update user docs, and commit and push to main.
- **What? (Distilled question):** Why did CONV-0001 not render in the Conversation Journal tab, and how do we sync, document, and push it to main?
- **Summarized response:**
  - **Insight:** The KPIs loaded from /api/conversations, but convo_journal.js called undefined escapeHtml() instead of index.html's escHtml(), throwing a ReferenceError before card rendering.
  - **Important things to know:** Fixed escapeHtml -> escHtml in crsi_kit/ui_assets/convo_journal.js (SIM-0109); Updated README.md with Layer C Conversation Journal CLI, Studio tab, and crsi-init gitignore options; Synced CONV-0001 and CONV-0002 to CONVERSATION_LOG.md for commit to main
  - **Pareto 80/20:** Verify browser JS helper names against index.html (escHtml) and always hard-refresh after restarting crsi-ui.
- **5W1H Breakdown:**
  - **Why:** Turn cards must render reliably in CRSI Studio and users need clear README docs to adopt the feature.
  - **How:** Replaced escapeHtml with escHtml, updated README.md via crsi-run (SIM-0109), synced CONVERSATION_LOG.md, and pushed to main.
  - **Why this:** Keeps the Studio UI 100% zero-dependency vanilla JS with zero silent render failures.
  - **Why now:** User verified the new tab live immediately after SIM-0108 and requested committing to main.
  - **Where:** crsi_kit/ui_assets/convo_journal.js, README.md, CONVERSATION_LOG.md
  - **Who:** CRSI Studio users reviewing live conversation records.
- **Trace:** tags: `bugfix, studio_ui, docs, conversation_journal` · SIM: `SIM-0109` · files: `crsi_kit/ui_assets/convo_journal.js, README.md, CONVERSATION_LOG.md`

---

## Conversation 3 (`CONV-0003` · `Learning_RSI` · effort: `low` · gemini-4-neon · 2026-12-08 13:57:39)
- **My prompt:**
  > Why did GitHub CI ruff lint fail when local eval passed? Fix it and push.
- **What? (Distilled question):** Why did GitHub CI fail ruff lint after local eval passed?
- **Summarized response:**
  - **Insight:** eval_suite/eval.py stays zero-dependency and skips ruff, so 8 F401 unused imports in convo_store.py and test_v093_conversation_journal.py were only caught by GitHub CI.
  - **Important things to know:** Fixed all 8 F401 unused imports and marked explicit re-exports in convo_store.py (SIM-0110); Verified ruff check crsi_kit eval_suite tests examples passes with 0 errors
  - **Pareto 80/20:** Always run ruff check crsi_kit eval_suite tests examples locally before pushing to GitHub CI.
- **5W1H Breakdown:**
  - **Why:** GitHub CI runs ruff lint in addition to zero-dep eval_suite/eval.py.
  - **How:** Removed unused imports, added explicit as-reexports, verified ruff + crsi-run (SIM-0110), and pushed.
  - **Where:** crsi_kit/convo_store.py, tests/test_v093_conversation_journal.py
- **Trace:** tags: `ci, ruff, bugfix` · SIM: `SIM-0110` · files: `crsi_kit/convo_store.py, tests/test_v093_conversation_journal.py`

---

## Conversation 4 (`CONV-0004` · `Learning_RSI` · effort: `low` · gemini-4-neon · 2026-12-08 14:11:31)
- **My prompt:**
  > Explain in Feynman technique the 6 nodes in Pipeline (Classic), why Step 1 is WARN and Step 2 is Waiting, and if there is anything to worry about.
- **What? (Distilled question):** What do the 6 CRSI pipeline nodes mean, and are Step 1 WARN and Step 2 Waiting normal?
- **Summarized response:**
  - **Insight:** The 6 nodes act like a mechanic's safety checklist (Read SIM -> Duplicate Guard -> Snapshot -> Diff -> Eval -> Selector); Step 1 WARN just surfaces historical open Rejected reminders, and Step 2 Waiting means no duplicate trap was triggered.
  - **Important things to know:** Latest score is 1.000 (5/5 checks passed, SIM-0110 Accepted); Step 1 WARN is informational for open historical Rejected entries, not an error; Step 2 IDLE/Waiting is normal when no duplicate-rejection trap is hit
  - **Pareto 80/20:** Check Latest Score (1.000) and Step 6 (Accepted) first — Step 1 WARN and Step 2 Waiting are normal safety-guard states, not failures.
- **5W1H Breakdown:**
  - **Why:** Users should understand what each pipeline badge means so they do not mistake normal safety alerts for errors.
  - **How:** Mapped all 6 pipeline nodes to a car-mechanic safety checklist analogy.
  - **Where:** CRSI Studio -> Pipeline (Classic)
  - **Who:** CRSI Studio users monitoring live runs.
- **Trace:** tags: `pipeline_classic, feynman, studio_ui` · SIM: `SIM-0110`

---

## Conversation 5 (`CONV-0005` · `Learning_RSI` · effort: `medium` · gemini-4-neon · 2026-12-08 14:11:31)
- **My prompt:**
  > Make automatic Layer C conversation logging active globally in project templates and Antigravity skill/rules so users never have to remind agents, and log CONV-0004 and CONV-0005.
- **What? (Distilled question):** How do we make agents automatically log every substantive turn across all projects without user reminders?
- **Summarized response:**
  - **Insight:** Adding Rule 6 to init_project.py (_render_rule_body) and setup_wizard.py (global Antigravity skill & rule) propagates automatic turn-logging to every crsi-init project and every Antigravity session.
  - **Important things to know:** Updated crsi_kit/init_project.py and crsi_kit/setup_wizard.py via crsi-run (SIM-0111); Reinstalled global Antigravity skill and rule via crsi-setup --install-antigravity; Logged CONV-0004 and CONV-0005 and synced CONVERSATION_LOG.md
  - **Pareto 80/20:** Put mandatory behaviors in BOTH crsi-init templates (AGENTS.md/.agents/.cursor/copilot) AND crsi-setup global rules so every agent follows them automatically.
- **5W1H Breakdown:**
  - **Why:** Manual reminders defeat automation and cause missed conversation records.
  - **How:** Added mandatory auto-log Rule 6 to init_project.py and setup_wizard.py, verified via crsi-run (SIM-0111), and ran crsi-setup --install-antigravity.
  - **Why this:** Ensures both Learning_RSI and every user's crsi-init project inherit automatic zero-bloat logging.
  - **Why now:** User caught that CONV-0004 was not auto-logged and needed global propagation for all users.
  - **Where:** crsi_kit/init_project.py, crsi_kit/setup_wizard.py, ~/.gemini/config/rules/crsi-sim-protocol.md
  - **Who:** All CRSI users and AI coding agents.
- **Trace:** tags: `automation, conversation_journal, rules, setup_wizard` · SIM: `SIM-0111` · files: `crsi_kit/init_project.py, crsi_kit/setup_wizard.py, CONVERSATION_LOG.md`

---

## Conversation 6 (`CONV-0006` · `Learning_RSI` · effort: `low` · gemini-4-neon · 2026-12-08 14:19:15)
- **My prompt:**
  > Tried crsi-ui in a new WSL project folder and got Invalid session token in Chrome plus gio: Operation not supported. Where does the token come from and how to fix it?
- **What? (Distilled question):** Why does WSL crsi-ui say Invalid session token and gio Operation not supported in Windows Chrome?
- **Summarized response:**
  - **Insight:** Windows crsi-ui was already occupying port 8765 with a different token, so Chrome sent the WSL token to the Windows server; WSL also lacks a GUI browser for gio.
  - **Important things to know:** The session token is auto-generated per launch after ?token= in the printed URL; Use crsi-ui --port 8766 --no-browser in WSL when Windows crsi-ui is already on 8765 (or stop the Windows instance first); Passing --no-browser silences the harmless WSL gio warning
  - **Pareto 80/20:** Never run two crsi-ui instances on the same port 8765 across Windows and WSL — pass --port 8766 --no-browser in WSL and open that exact printed URL.
- **5W1H Breakdown:**
  - **Why:** Port 8765 collision between Windows and WSL causes Chrome to hit the wrong server and reject the valid WSL token.
  - **How:** Run crsi-ui --port 8766 --no-browser in WSL and open http://127.0.0.1:8766/?token=... in Windows Chrome.
  - **Where:** WSL Ubuntu terminal + Windows Chrome (crsi-ui)
  - **Who:** Windows + WSL users running multiple CRSI Studio instances.
- **Trace:** tags: `wsl, crsi_ui, troubleshooting, port_collision`

---

## Conversation 7 (`CONV-0007` · `Learning_RSI` · effort: `medium` · gemini-4-neon · 2026-12-08 14:31:10)
- **My prompt:**
  > Tested CRSI in WSL Data_Analytics_Projects with OpenCode: why did the Workspace Health Card show FAIL at score=1.0, why did OpenCode not log conversations yet, and update the step-by-step guide.
- **What? (Distilled question):** Why did a fresh crsi-init project show FAIL on the Health Card and 0 logged turns in WSL?
- **Summarized response:**
  - **Insight:** run_fast_health_card checked FAIL not in lines[0].upper(), which false-matched the JSON key failures: [] in crsi-init eval.py; Data_Analytics_Projects was initialized before Rule 6 was pushed.
  - **Important things to know:** Fixed run_fast_health_card in crsi_kit/ui_dashboard.py to parse JSON eval output cleanly into a 5-line PASS/FAIL Health Card (SIM-0112); Added Step-by-Step Conversation Journal and WSL Setup guide to STEP_BY_STEP_PLAYBOOK.md; Existing projects pick up Rule 6 via crsi-sim upgrade --refresh-templates
  - **Pareto 80/20:** Parse JSON evaluator output structurally instead of substring-matching FAIL, and run crsi-sim upgrade --refresh-templates in existing repos to activate automatic conversation logging.
- **5W1H Breakdown:**
  - **Why:** False FAIL badges erode trust in fresh crsi-init projects and users need clear steps for WSL + existing repos.
  - **How:** Added JSON parsing in ui_dashboard.py, documented Layer C + WSL setup in STEP_BY_STEP_PLAYBOOK.md, verified via crsi-run (SIM-0112), and pushed.
  - **Why this:** Eliminates false FAILs for every crsi-init user while keeping zero dependencies.
  - **Why now:** Caught immediately during the creator's live WSL Data_Analytics_Projects test.
  - **Where:** crsi_kit/ui_dashboard.py, STEP_BY_STEP_PLAYBOOK.md
  - **Who:** All crsi-init and WSL users.
- **Trace:** tags: `bugfix, health_card, wsl, docs, conversation_journal` · SIM: `SIM-0112` · files: `crsi_kit/ui_dashboard.py, STEP_BY_STEP_PLAYBOOK.md`

---

## Conversation 8 (`CONV-0008` · `Learning_RSI` · effort: `low` · gemini-4-neon · 2026-12-08 14:36:30)
- **My prompt:**
  > crsi-ui --port 8766 --no-browser failed with unrecognized arguments, and OpenCode in WSL still said it does not auto-log.
- **What? (Distilled question):** What is the right crsi-ui headless flag and why did OpenCode not see Rule 6 yet?
- **Summarized response:**
  - **Insight:** The crsi-ui flag is --no-open (not --no-browser), and OpenCode needed a fresh chat window after crsi-sim upgrade --refresh-templates updated AGENTS.md with Rule 6.
  - **Important things to know:** Fixed --no-browser to --no-open in STEP_BY_STEP_PLAYBOOK.md (SIM-0113); crsi-sim upgrade --refresh-templates succeeded in Data_Analytics_Projects; open a new OpenCode chat so it loads the updated AGENTS.md
  - **Pareto 80/20:** Use crsi-ui --port 8766 --no-open in WSL and always start a fresh chat window after refreshing AGENTS.md templates.
- **5W1H Breakdown:**
  - **Why:** Accurate CLI flags prevent user friction and new chats reload refreshed AGENTS.md rules.
  - **How:** Replaced --no-browser with --no-open in STEP_BY_STEP_PLAYBOOK.md via crsi-run (SIM-0113) and pushed.
  - **Where:** STEP_BY_STEP_PLAYBOOK.md
- **Trace:** tags: `docs, wsl, crsi_ui` · SIM: `SIM-0113` · files: `STEP_BY_STEP_PLAYBOOK.md`

---

## Conversation 9 (`CONV-0009` · `Learning_RSI` · effort: `low` · gemini-4-neon · 2026-12-08 14:41:15)
- **My prompt:**
  > OpenCode read Rule 6 and knew crsi-sim convo add, but asked the user for permission and asked the user to supply insight/pareto instead of running it automatically.
- **What? (Distilled question):** Why did OpenCode ask the user to supply insight/pareto instead of logging automatically?
- **Summarized response:**
  - **Insight:** Rule 6 did not explicitly state that the AI agent itself must author insight/facts/pareto/5W1H and execute crsi-sim convo add via shell before replying without asking permission.
  - **Important things to know:** Sharpened Rule 6 in crsi_kit/init_project.py and crsi_kit/setup_wizard.py (SIM-0114); Reinstalled global Antigravity skill and rule via crsi-setup --install-antigravity
  - **Pareto 80/20:** Write agent rules imperatively: specify that the agent authors the summary fields itself and runs the shell command without asking permission.
- **5W1H Breakdown:**
  - **Why:** Ambiguous rules cause cautious models like OpenCode to ask the user for fields instead of executing.
  - **How:** Updated Rule 6 in init_project.py and setup_wizard.py via crsi-run (SIM-0114), reinstalled Antigravity rules, and pushed.
  - **Where:** crsi_kit/init_project.py, crsi_kit/setup_wizard.py
  - **Who:** All AI coding agents (OpenCode, Copilot, Cursor, Antigravity).
- **Trace:** tags: `prompt_engineering, rules, opencode, conversation_journal` · SIM: `SIM-0114` · files: `crsi_kit/init_project.py, crsi_kit/setup_wizard.py`

---

## Conversation 10 (`CONV-0010` · `Learning_RSI` · effort: `low` · unknown · 2026-12-08 14:47:41)
- **My prompt:**
  > User shared an OpenCode/Nemotron transcript on ~/Data_Analytics_Projects asking why logging is not automatic after crsi-init and crsi-sim upgrade
- **What? (Distilled question):** Clarify whether CRSI logging and data recording are automatic across sessions in ~/Data_Analytics_Projects
- **Summarized response:**
  - **Insight:** CRSI data persistence is permanent on disk once written, but triggering convo/ledger logging is rule-driven via AGENTS.md rather than a background daemon; OpenCode only loads AGENTS.md on a fresh session, and WSL may still have an older v0.9.2 install predating commit 7629d91.
  - **Important things to know:** pyproject.toml still reports v0.9.2 across commits 9ad6ce0 and 7629d91; rule #6 in init_project.py instructs agents to self-author and run crsi-sim convo add without asking; sim_ledger.json only records entries on crsi-run evaluate.
  - **Pareto 80/20:** Verify WSL crsi-kit is updated to commit 7629d91, confirm rule #6 is in ~/Data_Analytics_Projects/AGENTS.md, and start a fresh OpenCode chat so AGENTS.md is injected; for guaranteed enforcement on weaker models, an IDE Stop hook would be needed.
- **5W1H Breakdown:**
  - **Why:** User was confused by Nemotron stating nothing is automatic after running crsi-init and crsi-sim upgrade
  - **How:** Checked crsi-status, pyproject.toml, git log, and crsi_kit/init_project.py rule #6 to distinguish disk persistence, agent-driven AGENTS.md automation, and OS/IDE hooks
  - **Why this:** Directly explains the gap between user expectations and Nemotron's literal answer without guessing
  - **Why now:** User is actively setting up CRSI on ~/Data_Analytics_Projects in WSL
  - **Where:** crsi_kit/init_project.py and ~/Data_Analytics_Projects/AGENTS.md
  - **Who:** User (James) and OpenCode/Nemotron agent in WSL
- **Trace:** tags: `crsi-init, auto-logging, agents-md, opencode, wsl` · files: `crsi_kit/init_project.py, pyproject.toml`

---

## Conversation 11 (`CONV-0011` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-08 15:11:59)
- **My prompt:**
  > Push CONVERSATION_LOG.md and git_diagram without gitignoring them, align active plan/roadmap and user docs with Layer C achievements, bump/tag, pass CI, and push for next-week break
- **What? (Distilled question):** Prepare clean v0.9.2.1 checkpoint release and next-week handoff on main
- **Summarized response:**
  - **Insight:** Bumped crsi-kit to v0.9.2.1, aligned 00_MASTER_ROADMAP.md, PLAN_05A (extending zero-leakage to Layer C conversations.jsonl/CONVERSATION_LOG.md), ACTIVE_PLAN.json, README, SIMPLE_GUIDE, and UPGRADE_GUIDE, verified 5/5 CRSI gate (SIM-0115), 6/6 harness_eval, ruff, and hygiene checks.
  - **Important things to know:** SIM-0115 Accepted (score=1.000); 115 ledger entries; 83.0% code-only acceptance; 98.1% context tokens saved; CONVERSATION_LOG.md and git_diagram/ kept tracked (not gitignored); v0.9.2.1 tagged on main leaving v0.9.3 reserved for PLAN_05A.
  - **Pareto 80/20:** Next week: run crsi-status and start PLAN_05A Phase 1 (crsi_kit/control_observer.py) with strict zero-leakage across Layers A, B, and C.
- **5W1H Breakdown:**
  - **Why:** User wanted a clean, documented, tagged, and pushed checkpoint before pausing until next week
  - **How:** Routed all 8 version/plan/doc updates through crsi-run worktree start/evaluate (SIM-0115), verified ruff/harness_eval/hygiene, then committed with CONVERSATION_LOG.md and git_diagram/, tagged v0.9.2.1, and pushed to origin/main
  - **Why this:** Using v0.9.2.1 distinguishes the Layer C Conversation Journal release from base v0.9.2 (helping WSL upgrade checks) while keeping v0.9.3 reserved for PLAN_05A
  - **Why now:** User is stopping work until next week and wants everything cleanly archived and pushed
  - **Where:** Learning_RSI main branch (v0.9.2.1)
  - **Who:** User (James) and Antigravity agent
- **Trace:** tags: `release, v0.9.2.1, roadmap, docs, handoff, layer-c` · files: `pyproject.toml, crsi_kit/__init__.py, docs/plans/00_MASTER_ROADMAP.md, docs/plans/PLAN_05A_PASSIVE_CONTROL_OBSERVER.md, docs/plans/ACTIVE_PLAN.json, README.md, SIMPLE_GUIDE.md, docs/UPGRADE_GUIDE.md, CONVERSATION_LOG.md`

---

## Conversation 12 (`CONV-0012` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-12 14:23:38)
- **My prompt:**
  > Draft Plan 0 Human Gate docs (Phases 0.2, 0.3, 0.4): ADR 0001 trust boundary, ADR 0002 memory authority, GLOSSARY, MEASUREMENT_PROTOCOL, ADR 0003 scope quarantine
- **What? (Distilled question):** Draft all 5 Plan 0 documentation artifacts for human review before committing and advancing to Phase 1.1
- **Summarized response:**
  - **Insight:** Routed all 5 docs-only drafts through crsi-run worktree (SIM-0116, score=1.000) while preserving the Human Gate by holding commit, backlog checkoffs, and ACTIVE_PLAN.json pointer advance until explicit review.
  - **Important things to know:** Created docs/adr/0001-trust-boundary.md, docs/adr/0002-memory-authority.md, docs/GLOSSARY.md, docs/plans/MEASUREMENT_PROTOCOL.md, and docs/adr/0003-scope-quarantine.md; 5/5 full self-eval checks passed.
  - **Pareto 80/20:** All Plan 0 docs are ready for human review/edit; reply to ratify, commit, check off Phases 0.1-0.4, and advance ACTIVE_PLAN.json to Phase 1.1.

---

## Conversation 13 (`CONV-0013` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-12 14:42:53)
- **My prompt:**
  > Execute Phase 1.1 ONLY from docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md (Specify Strict Evaluator JSON Schema)
- **What? (Distilled question):** Define the versioned strict evaluator JSON contract (crsi.eval.v1), fail-closed validation rules, gate authority constraints, and --legacy-eval migration window with executable spec test vectors.
- **Summarized response:**
  - **Insight:** Specifying strict boolean passed vs legacy integer passed early surfaced that eval_suite/eval.py itself uses legacy integer passed and must be migrated in Phases 1.2-1.3 without breaking self-hosting.
  - **Important things to know:** Created docs/EVALUATOR_CONTRACT.md and tests/test_evaluator_contract.py (9 spec vector tests) via isolated crsi-run worktree; 5/5 full self-eval checks passed (SIM-0117, score=1.000).
  - **Pareto 80/20:** Docs + executable spec test vectors lock the contract before touching loop_runner.py (>40 KB), preventing ambiguity in Phase 1.2.
- **5W1H Breakdown:**
  - **Why:** Prevent silent exit-0 -> pass fallbacks and enforce fail-closed verification per ADR 0001.
  - **How:** Routed new docs and spec tests through crsi-run worktree evaluate with full 5/5 self-eval verification.

---

## Conversation 14 (`CONV-0014` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-12 15:08:58)
- **My prompt:**
  > Execute Phase 1.2 ONLY (Implement Fail-Closed Parser Validation) from PLAN_05_LCOS_MASTER_BACKLOG.md
- **What? (Distilled question):** Implement strict crsi.eval.v1 parser validation and explicit --legacy-eval opt-in with deprecation warning
- **Summarized response:**
  - **Insight:** Extracting eval_contract.py kept loop_runner.py and git_isolation.py under module size caps while enforcing fail-closed parsing by default across all entrypoints; routing existing legacy test fixtures via explicit legacy_eval=True kept 40/40 unit tests and 65/65 readiness_sim checks green without weakening assertions.
  - **Important things to know:** SIM-0118 rejected 2/40 test modules (quoting and missing --legacy-eval on worktree CLI test); SIM-0119 accepted 5/5 full self-eval (score=1.000) and promoted 16 files.
  - **Pareto 80/20:** Strict crsi.eval.v1 default + explicit --legacy-eval plumbing delivers immediate fail-closed safety without pulling Phase 1.3 templates into Phase 1.2.

---

## Conversation 15 (`CONV-0015` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-12 15:30:20)
- **My prompt:**
  > Execute Phase 1.3 ONLY (Update Generated Evaluator Templates) from docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md
- **What? (Distilled question):** Upgrade crsi-init generated evaluator template and repository self-evaluator to strict crsi.eval.v1 JSON with tests
- **Summarized response:**
  - **Insight:** Upgrading both _STACK_EVAL_TEMPLATE in init_project.py (810/811 lines) and eval_suite/eval.py to crsi.eval.v1 eliminates --legacy-eval for newly scaffolded projects and for Learning_RSI self-hosting from Phase 1.4 onward.
  - **Important things to know:** SIM-0120 caught test_v092_eval_speed.py asserting legacy integer passed == total; SIM-0121 resolved it and passed 5/5 full self-eval checks (score=1.000, 40 test modules).
  - **Pareto 80/20:** 20% schema change (boolean passed + checks[] + schema='crsi.eval.v1') delivers 80% of strict fail-closed self-hosting readiness.
- **5W1H Breakdown:**
  - **Why:** Ensure newly initialized projects and Learning_RSI itself satisfy strict crsi.eval.v1 by default without --legacy-eval.
  - **How:** Routed through crsi-run worktree with --allow-eval-change; preserved passed_checks/total_checks extension fields and kept init_project.py within its 811-line ratchet cap.
  - **Where:** crsi_kit/init_project.py, eval_suite/eval.py, tests/test_init_and_workflows.py, tests/test_evaluator_contract.py, tests/test_v092_eval_speed.py, tests/test_v092_verification_gate.py

---

## Conversation 16 (`CONV-0016` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-12 15:45:21)
- **My prompt:**
  > Execute Phase 1.4 ONLY (End-to-End Gate Verification) from PLAN_05_LCOS_MASTER_BACKLOG.md
- **What? (Distilled question):** Verify strict crsi.eval.v1 and --legacy-eval gates end-to-end in disposable fixtures and close Plan 1
- **Summarized response:**
  - **Insight:** End-to-end crsi-run gate verification confirmed strict fail-closed rejection and auto-revert on fake exit-0 evaluators, deterministic Accepted/Rejected mapping for passing/failing/llm_judge payloads, and explicit --legacy-eval deprecation warnings; invoking loop_cli.main() in-process avoided Windows parallel subprocess contention on sibling 1s timeout tests.
  - **Important things to know:** SIM-0125 Accepted (5/5 full self-eval checks, score=1.000, legacy_eval=false); 28/28 focused tests passed; Plan 1 (1.1-1.4) marked Done and ACTIVE_PLAN.json advanced to Plan 2 Phase 2.1.
  - **Pareto 80/20:** Test full CLI gate lifecycles via loop_cli.main() with real evaluator subprocesses to verify fail-closed contracts without saturating Windows parallel test workers.
- **5W1H Breakdown:**
  - **Why:** Close Plan 1 with concrete end-to-end proof before moving to Plan 2 OS execution trust boundaries
  - **How:** Added TestEvaluatorContractEndToEndGate in tests/test_evaluator_contract.py routed through strict crsi-run snapshot/evaluate
  - **Where:** tests/test_evaluator_contract.py, docs/plans/ACTIVE_PLAN.json, docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md

---

## Conversation 17 (`CONV-0017` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-12 15:59:10)
- **My prompt:**
  > Execute Phase 2.1 ONLY (Threat Model & Platform Matrix) from docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md; draft docs/EXECUTION_THREAT_MODEL.md only, no SECURITY.md, pause before ratification.
- **What? (Distilled question):** Draft the OS-honest evaluator execution threat model and platform matrix (docs/EXECUTION_THREAT_MODEL.md) grounded in loop_runner.py/loop_cli.py /how trace and pause at HUMAN GATE before ratifying or advancing ACTIVE_PLAN.json.
- **Summarized response:**
  - **Insight:** Current run_evaluator() uses shell=True, full os.environ copy, unbounded stdout/stderr tempfiles, and silent Win32 Job Object fallback; Plan 2 splits safe argv default, fail-closed Linux bwrap, and explicit Windows --trusted-exec with zero silent downgrade.
  - **Important things to know:** SIM-0126 Accepted (5/5 full eval, score=1.000); docs/EXECUTION_THREAT_MODEL.md drafted (231 lines); SECURITY.md deferred until post-implementation; ACTIVE_PLAN.json intentionally kept at Phase 2.1 pending human review.
  - **Pareto 80/20:** Drafted the complete 6-threat model, platform matrix, bwrap preflight spec, and Windows honesty spec in docs/EXECUTION_THREAT_MODEL.md while keeping runtime code untouched and pausing cleanly at the Phase 2.1 human gate.
- **5W1H Breakdown:**
  - **Why:** Prevent overclaiming OS isolation on Windows and eliminate implicit shell=True before writing Phase 2.2-2.3 code.
  - **How:** Read-only /how trace of loop_runner.py and loop_cli.py, followed by isolated crsi-run worktree creation and full strict eval verification.

---

## Conversation 18 (`CONV-0018` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-12 16:32:13)
- **My prompt:**
  > Execute Phase 2.2 ONLY (Explicit Trusted-Mode UX & Safe argv Default) from PLAN_05_LCOS_MASTER_BACKLOG.md
- **What? (Distilled question):** Replace implicit shell=True with host-argv (shell=False) default, mutually exclusive --trusted-exec/--sandbox flags, tighten-only [tool.crsi] precedence, fail-closed --sandbox, and NO FS/net isolation provenance.
- **Summarized response:**
  - **Insight:** Keeping pure policy resolution in loop_cli.py and quote-aware argv parsing in loop_runner.py preserved zero new production files while passing the strict module_size_ratchet cap and all 218 unit tests on the first full run.
  - **Important things to know:** SIM-0128 Accepted (5/5 full checks, score=1.000); 9 new UX unit tests in tests/test_execution_policy_ux.py + 2 hygiene tests pass; --sandbox fails closed with exit code 2 and zero subprocess execution.
  - **Pareto 80/20:** Quote-aware unquoted metacharacter detection + Windows shutil.which argv resolution makes shell=False default safe without breaking python -c quoted code or existing test suites.
- **5W1H Breakdown:**
  - **Why:** Eliminate implicit shell injection and make unsandboxed host execution explicit and auditable before building the OS sandbox adapter in Phase 2.3.
  - **How:** Isolated Git worktree cycle (crsi-run worktree start --reuse-verified-head -> edit -> worktree evaluate -> SIM-0128 Accepted).
  - **Where:** crsi_kit/loop_cli.py, crsi_kit/loop_runner.py, crsi_kit/git_isolation.py, tests/test_execution_policy_ux.py

---

## Conversation 19 (`CONV-0019` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-12 16:44:50)
- **My prompt:**
  > Execute Phase 2.3 ONLY (Single-Purpose Sandbox Adapter) from PLAN_05_LCOS_MASTER_BACKLOG.md
- **What? (Distilled question):** Build crsi_kit/sandbox_adapter.py (<450 lines), wire into loop_cli.py and loop_runner.py, add unit tests, evaluate via crsi-run worktree, and advance plan to Phase 2.4.
- **Summarized response:**
  - **Insight:** Extracting OS sandbox probing, Win32 Job Object KILL_ON_JOB_CLOSE setup, and deadlock-free pipe draining into one stdlib module shrinks loop_runner.py while enforcing strict fail-closed semantics.
  - **Important things to know:** SIM-0129 Accepted (5/5 full self-eval, score=1.000); sandbox_adapter.py=442 lines, loop_cli.py=500 lines, loop_runner.py=2434 lines; 14 new unit tests + hygiene pass.
  - **Pareto 80/20:** Deliver the single-purpose sandbox adapter with deterministic preflight, ordered venv RO binds, honest Win32 Job Object cleanup, and bounded draining without touching Phase 2.4 scope.
- **5W1H Breakdown:**
  - **Why:** Enforce OS-honest evaluator execution boundaries with zero silent downgrade and prevent pipe-buffer deadlocks or OOM from runaway evaluators.
  - **How:** Isolated worktree session (--reuse-verified-head), new crsi_kit/sandbox_adapter.py, minimal wiring in loop_cli.py and loop_runner.py, focused unit tests.

---

## Conversation 20 (`CONV-0020` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-12 16:53:35)
- **My prompt:**
  > Execute Plan 2 Phase 2.4 adversarial execution fixtures and include SECURITY.md
- **What? (Distilled question):** Verify T1-T6 threats in disposable temp fixtures and publish root SECURITY.md
- **Summarized response:**
  - **Insight:** Strict crsi.eval.v1 requires non-empty checks with name/passed/detail fields; Windows cmd.exe /c strips outer quotes when both start and end are quoted
  - **Important things to know:** Added tests/test_evaluator_execution_policy.py (7/7 passing) and SECURITY.md; SIM-0130 Accepted (5/5 full self-eval, score=1.000); Plan 2 Done, advanced ACTIVE_PLAN.json to Plan 3 Phase 3.1
  - **Pareto 80/20:** Platform-aware disposable adversarial tests verify real Win32 Job Object orphan kill, bounded pipe drain, and fail-closed sandbox behavior without host side effects
- **5W1H Breakdown:**
  - **Why:** Close Plan 2 execution trust boundary with repeatable adversarial verification before Plan 3 recovery work
  - **How:** Routed through crsi-run worktree with isolated CRSI_HOME/CRSI_CONTROLLER_DIR and loopback-only T3 socket

---

## Conversation 21 (`CONV-0021` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-12 20:28:49)
- **My prompt:**
  > Execute Side-Quest 2.5 ONLY (Zero-Token Interactive Architecture & Dependency Map in crsi-ui)
- **What? (Distilled question):** Build zero-token stdlib AST dependency/architecture graph and interactive crsi-ui tab with SVG/HTML export
- **Summarized response:**
  - **Insight:** Delegating /api/arch and SVG/HTML exports through ui_dashboard.py kept ui_server.py at 0 lines added while inheriting all loopback/CSRF/auth security guards; statement-only AST walking + stat cache achieved 3.5ms warm scans.
  - **Important things to know:** arch_graph.py=297 lines (0 internal deps); ui_dashboard.py=495/500 lines; 6 direct mutual circular pairs detected in crsi_kit; 15/15 focused tests + 5/5 full self-eval passed (SIM-0132)
  - **Pareto 80/20:** 20% AST statement walk + 4-box Pareto grouping delivers 80% architecture visibility and blast-radius proof with 0 LLM tokens.
- **5W1H Breakdown:**
  - **Why:** Make crsi_kit architecture, blast radius, and circular imports inspectable locally on unpushed repos before Plan 3/7/9/11
  - **How:** Built crsi_kit/arch_graph.py, wired 3 read-only routes in ui_dashboard.py, added ui_assets/arch_map.js tab, verified in isolated worktree

---

## Conversation 22 (`CONV-0022` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-12 20:47:52)
- **My prompt:**
  > Upgrade Architecture Map to match screenshots 4-6 (Plan 05 Progress Map, GitDiagram-style directed SVG with clear shape/color legend, and Coupling Hotspots) aligned with future plans
- **What? (Distilled question):** Add visual node-and-arrow SVG diagrams and plain-English legends without contradicting Plans 3-12
- **Summarized response:**
  - **Insight:** Parsing PLAN_05_LCOS_MASTER_BACKLOG.md dynamically for the Plan 05 DAG and rendering GitDiagram-style directed SVG arrows live from AST keeps future plans (3-12) 100% auto-synced with zero hardcoded layout or status.
  - **Important things to know:** SIM-0134 Accepted (5/5 full self-eval, score=1.000); arch_graph.py=299 lines (<300); ui_dashboard.py=495/500 & ui_server.py=800/804 untouched; ACTIVE_PLAN.json stays at 3.1
  - **Pareto 80/20:** Live SVG node-and-arrow diagrams + clear shape/color legends turn raw AST data into an instant executive mental model.

---

## Conversation 23 (`CONV-0023` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 07:29:39)
- **My prompt:**
  > Execute Plan 3 Phase 3.1 (READ-ONLY Inventory Durable State Transitions & Critical Paths)
- **What? (Distilled question):** Trace snapshot/restore/cache/ledger/worktree transitions and classify files requiring unconditional SHA-256 vs fast stat fingerprints without runtime code edits
- **Summarized response:**
  - **Insight:** Found exact 20 MiB manifest degradation boundary in loop_runner._capture_manifest feeding eval_cache and git_isolation conflict checks, plus non-atomic shutil.copy2 restore windows and missing per-project session lock
  - **Important things to know:** SIM-0135 Accepted (5/5 full eval, score=1.000); wrote docs/plans/PLAN_05_P3_STATE_TRANSITIONS_INVENTORY.md; zero runtime code changes; advanced ACTIVE_PLAN.json to Phase 3.2
  - **Pareto 80/20:** Doing the read-only inventory first isolated the exact Class A vs Class B contract for Phase 3.2, 5 crash windows for Phase 3.3, and per-project lock boundary for Phase 3.4 with zero churn
- **5W1H Breakdown:**
  - **Why:** Prevent silent integrity bypass on large safety-critical files and map exact crash/lock surfaces before modifying core safety code
  - **How:** Traced loop_runner.py, controller_store.py, git_isolation.py, eval_cache.py, and sim_store.py; promoted doc-only worktree via strict crsi-run

---

## Conversation 24 (`CONV-0024` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 07:38:05)
- **My prompt:**
  > Execute Plan 3 Phase 3.2 ONLY (Large-File Fingerprint Regression Fix)
- **What? (Distilled question):** Enforce unconditional SHA-256 on >20 MiB Class A safety-critical files, tag Class B stat fingerprints, add same-size/same-mtime_ns regression test, and benchmark hashing overhead.
- **Summarized response:**
  - **Insight:** Streaming SHA-256 on a 21 MiB Class A file adds only ~14.6ms median overhead (~1454 MiB/s), closing the silent size+mtime_ns bypass without slowing Class B media blobs.
  - **Important things to know:** SIM-0136 accepted 5/5 (score=1.000); modified crsi_kit/loop_runner.py, crsi_kit/eval_cache.py; added tests/test_plan3_large_file_fingerprint.py; loop_runner.py at 2487/2493 lines.
  - **Pareto 80/20:** Always tag non-cryptographic stat heuristics explicitly (stat_unverified) and promote targeted files to Class A SHA-256 so cache/diff invariants never silently degrade.
- **5W1H Breakdown:**
  - **Why:** Close the >20 MiB silent integrity fallback identified in Phase 3.1.
  - **How:** Added _requires_unconditional_sha256() and tagged manifest entries in _capture_manifest(), bumped eval cache schema to v3, and verified via crsi-run worktree.

---

## Conversation 25 (`CONV-0025` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 07:50:09)
- **My prompt:**
  > Execute Plan 3, Phase 3.3 ONLY (Fault-Injected Crash-Point Recovery) [VERIFICATION]
- **What? (Distilled question):** Verify subprocess crash-point recovery across all 5 durable transition boundaries and harden any exposed partial-write or recovery gaps
- **Summarized response:**
  - **Insight:** Real subprocess hard-kill injection exposed a genuine file_lock() deadlock where dead-PID locks waited 30s stale_seconds (> 5s timeout) and validated atomic_copy_file() against mid-file partial writes.
  - **Important things to know:** SIM-0137 accepted (5/5 checks, score=1.000); added atomic_copy_file() in sim_store.py (1274/1278), wired controller_store.py (732/732) and loop_runner.py (2488/2493), fixed immediate dead-PID reclamation in file_lock(), and added 5 subprocess crash tests in tests/test_plan3_crash_point_recovery.py.
  - **Pareto 80/20:** Two surgical primitives (atomic_copy_file + immediate dead-PID lock reclamation) plus 5 real-subprocess crash tests closed both Crash Window B and post-kill lockouts within existing line ratchets.
- **5W1H Breakdown:**
  - **Why:** Ensure CRSI recovers byte-identically without torn files, stale-lock deadlocks, or unrelated deletions after abrupt process kills.
  - **How:** Routed 3 production files + 1 new strict-mode test file through crsi-run worktree and verified full self-eval.

---

## Conversation 26 (`CONV-0026` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 08:47:56)
- **My prompt:**
  > Execute Plan 3 Phase 3.4 ONLY (Per-Project Cross-Process Locking)
- **What? (Distilled question):** Implement deterministic per-project cross-process session locks with stale-lock diagnostics while preserving cross-project independence and global SQLite/lessons atomicity
- **Summarized response:**
  - **Insight:** Placing session.lock under controller sessions/<repo_hash>/ avoids workspace manifest pollution, inherits CRSI_CONTROLLER_DIR isolation, and lets tight-headroom monoliths (loop_runner +4, git_isolation +2) stay strictly within module_size_ratchet caps via thin decorators/binders.
  - **Important things to know:** SIM-0138 Accepted (5/5 full self-eval, score=1.000); added crsi_kit/session_lock.py and 6 multi-process tests in tests/test_plan3_project_locking.py; Plan 3 (3.1-3.4) marked Done and ACTIVE_PLAN.json advanced to Plan 4 Phase 4.1.
  - **Pareto 80/20:** Single-purpose session_lock.py + 6-line total wiring across 2 monoliths solved same-project serialization, dead-PID recovery, and cross-project independence with zero external deps.
- **5W1H Breakdown:**
  - **Why:** Close the Plan 3.1 locking gap before moving to Plan 4 CoALA memory provenance.
  - **How:** Built crsi_kit/session_lock.py with O_EXCL + PID liveness + token-checked release, wired decorators into loop_runner and git_isolation, verified via crsi-run worktree evaluate.

---

## Conversation 27 (`CONV-0027` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 09:19:58)
- **My prompt:**
  > Execute Plan 4 Phase 4.1 (CoALA 4x3 Data Authority Table) and ratify quarantine, global_candidate vs global_verified, and opt-in export redaction-limit rules
- **What? (Distilled question):** Ratify the CoALA 4x3 Data Authority Table and three privacy/corruption governance decisions before Phase 4.2-4.4 runtime edits
- **Summarized response:**
  - **Insight:** Separating non-mutating read-only corruption reporting from explicit/deduped quarantine repair prevents side-effect drift on reads, and gating global_candidate lessons keeps unverified cross-project noise out of global_verified procedural rules
  - **Important things to know:** Added Section 5 to docs/COGNITIVE_MEMORY_ARCHITECTURE.md (SIM-0141, score=1.000, 5/5 full checks); locked pre-implementation conflict-check gate for Phases 4.2-4.4; zero runtime Python changes
  - **Pareto 80/20:** Ratifying exact authority, quarantine, and promotion boundaries in docs first prevents rework and accidental privacy leaks across Phases 4.2-4.4
- **5W1H Breakdown:**
  - **Why:** Prevent silent journal corruption, unverified cross-project rule contamination, and false confidence in regex redaction
  - **How:** Mapped all crsi-kit stores onto CoALA 4x3 (Type x Scope x Authority/Versioning) and recorded ratified human decisions in docs/COGNITIVE_MEMORY_ARCHITECTURE.md
  - **Why now:** Plan 3 is complete and Phase 4.1 is the mandatory HUMAN GATE before modifying convo_store.py, workspace_sync.py, and memory_index.py

---

## Conversation 28 (`CONV-0028` · `Learning_RSI` · effort: `medium` · Gemini 4 Neon · 2026-12-13 09:28:01)
- **My prompt:**
  > Execute Plan 4, Phase 4.2 ONLY (Fail-Loud Conversation Journal Quarantine) from PLAN_05_LCOS_MASTER_BACKLOG.md.
- **What? (Distilled question):** How do we make Layer C conversation journal loading fail loud on corrupt lines without mutating disk, while quarantining corrupt lines non-destructively?
- **Summarized response:**
  - **Insight:** Extracted single-purpose convo_quarantine.py so load_conversations() raises ConvoCorruptionError with exact 1-based line numbers without disk writes, while explicit repair_conversations() and crsi-sim convo repair write SHA-256-deduplicated sidecar records atomically before cleaning the journal.
  - **Important things to know:** Quarantine sidecar lives at /.crsi/conversations.quarantine.jsonl; convo_store.py shrank from 431 to 428 lines (under 500-line ratchet cap); All 4 new tests and 5/5 full self-eval checks passed (SIM-0142)
  - **Pareto 80/20:** Never silently drop corrupt JSONL lines on read; separate non-mutating fail-loud inspection from explicit deduplicated sidecar repair.
- **5W1H Breakdown:**
  - **Why:** Silent line skipping in load_conversations() hid journal corruption and risked permanent data loss on rewrite.
  - **How:** Added crsi_kit/convo_quarantine.py, wired ConvoCorruptionError in convo_store.py, added crsi-sim convo repair in convo_cli.py, and verified via crsi-run worktree (SIM-0142).
  - **Where:** crsi_kit/convo_quarantine.py, crsi_kit/convo_store.py, crsi_kit/convo_cli.py, tests/test_plan4_convo_quarantine.py
  - **Who:** Local developers and agents relying on auditable Layer C conversation logs.
- **Trace:** tags: `plan4, phase4_2, quarantine, convo_store, fail_loud` · SIM: `SIM-0142` · files: `crsi_kit/convo_quarantine.py, crsi_kit/convo_store.py, crsi_kit/convo_cli.py, tests/test_plan4_convo_quarantine.py`

---

## Conversation 29 (`CONV-0029` · `Learning_RSI` · effort: `medium` · Gemini 4 Neon · 2026-12-13 09:36:08)
- **My prompt:**
  > Execute Plan 4 Phase 4.3 (Adversarial Privacy & Redaction Export Fixtures)
- **What? (Distilled question):** How do we enforce adversarial secret/PII redaction and local-only conversation privacy across all export and sync paths?
- **Summarized response:**
  - **Insight:** Expanded sanitize_text() token/secret patterns, added defense-in-depth re-sanitization and best-effort redaction-limit notices in convo_export and workspace_sync, and verified local-only Layer C isolation with adversarial fixtures.
  - **Important things to know:** SIM-0143 accepted with 5/5 full self-eval checks; Stayed within 3 production files and all module_size_ratchet caps; 4/4 adversarial fixtures pass without triggering test_hygiene
  - **Pareto 80/20:** Re-sanitizing at export boundaries plus auto-redacting project IDs in community exports closes legacy-row and sync-path leak vectors with minimal code.
- **5W1H Breakdown:**
  - **Why:** Export/sync boundaries are the primary leak surface for secrets, spaced home paths, and private conversation turns.
  - **How:** Expanded _SANITIZE_PATTERNS in sim_store.py, re-sanitized all fields in convo_export.py, sanitized workspace_sync.py bundles/community exports, and tested via isolated adversarial fixtures.
  - **Where:** crsi_kit/sim_store.py, crsi_kit/convo_export.py, crsi_kit/workspace_sync.py, tests/test_plan4_privacy_redaction_exports.py
  - **Who:** crsi-kit users sharing sanitized exports or syncing ledgers across devices
- **Trace:** tags: `plan4, privacy, redaction, exports` · SIM: `SIM-0143`

---

## Conversation 30 (`CONV-0030` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 09:50:41)
- **My prompt:**
  > Execute Plan 4, Phase 4.4 (Cross-Project Promotion Firewall & Rebuild Integrity)
- **What? (Distilled question):** Enforce CoALA global_candidate vs global_verified promotion firewall, cross-store lineage audit, and SHA-256 FTS5 rebuild bit-identity without breaking existing tests.
- **Summarized response:**
  - **Insight:** Pre-implementation conflict check caught Python API tests expecting build_status/bootstrap_project to return cross-project lessons; gating CLI crsi-status with --include-unverified-candidates (default off) + [UNVERIFIED CANDIDATE] tags preserved 100% of existing tests with zero loosened assertions.
  - **Important things to know:** Added crsi_kit/promotion_firewall.py (361 lines); updated crsi_kit/status.py (1417/1429 lines); added tests/test_plan4_promotion_firewall_and_rebuild.py (4 tests); SIM-0144 Accepted with 5/5 full self-eval checks.
  - **Pareto 80/20:** Verify all three promotion gates, cross-store lineage links, and 7-file SHA-256 rebuild bit-identity in one standalone stdlib verifier while keeping legacy status.py under its line ratchet.
- **5W1H Breakdown:**
  - **Why:** Prevent unverified cross-project lessons or unscrubbed project_private data from entering global_verified rules and prove derived SQLite rebuilds never mutate canonical files.
  - **How:** Built verify_promotion_gates, verify_memory_lineage, and verify_index_rebuild_integrity in promotion_firewall.py and wired opt-in tagging in status.py via crsi-run worktree.
  - **Where:** crsi_kit/promotion_firewall.py, crsi_kit/status.py, tests/test_plan4_promotion_firewall_and_rebuild.py
- **Trace:** SIM: `SIM-0144`

---

## Conversation 31 (`CONV-0031` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 10:05:18)
- **My prompt:**
  > Execute Plan 5 Phase 5.1 (Observer Schema & Isolated Storage) with always-wait-for-approval and strict nullability/isolation guardrails
- **What? (Distilled question):** Build passive control observer schema & isolated append-only JSONL storage in crsi_kit/control_observer.py
- **Summarized response:**
  - **Insight:** Strict nullability + fail-loud JSONL validation + syncing live-repo tests to ACTIVE_PLAN.json prevents false HEAD regressions across plan transitions
  - **Important things to know:** SIM-0145 caught pre-existing HEAD failure in test_arch_graph_ui.py (Plan 4 done vs hardcoded active); SIM-0146 accepted with 5/5 full self-eval checks (score=1.000), control_observer.py 434 lines, 6/6 focused tests
  - **Pareto 80/20:** Verify live-repo test assertions read ACTIVE_PLAN.json rather than hardcoding current plan phase
- **5W1H Breakdown:**
  - **Why:** Plan 5.1 establishes honest, leakage-free telemetry storage before command wrapping (5.2) and 3-arm comparisons (5.4-5.5)
  - **How:** Added crsi_kit/control_observer.py and tests/test_plan5_control_observer.py via crsi-run worktree plus approved ACTIVE_PLAN.json sync in tests/test_arch_graph_ui.py

---

## Conversation 32 (`CONV-0032` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 10:15:46)
- **My prompt:**
  > Execute Plan 5, Phase 5.2 ONLY (Non-Interfering Command Wrapper) [IMPLEMENTATION]
- **What? (Distilled question):** Implement passive non-interfering command wrapper with byte-exact pass-through, monotonic timing, git diff stats, sanitized failure signatures, and privacy-first opt-in raw persistence
- **Summarized response:**
  - **Insight:** Concurrent pipe-pumping threads prevent stdout/stderr deadlocks while preserving exact bytes/CRLF/non-UTF-8; module_size_ratchet caught an initial 524-line draft (SIM-0147) and dataclass refactoring brought control_wrapper.py cleanly to 425 lines (SIM-0148 Accepted)
  - **Important things to know:** control_observer.py 462 lines, control_wrapper.py 425 lines, test_plan5_command_wrapper.py 6 tests, 5/5 full self-eval passed (score=1.000), ACTIVE_PLAN.json advanced to Phase 5.3
  - **Pareto 80/20:** Verify line counts against module_size_ratchet before worktree evaluate and construct synthetic secret/path test fixtures dynamically so test_hygiene.py stays green
- **5W1H Breakdown:**
  - **Why:** Phase 5.2 enables passive command observation across Arms A/B/C without perturbing caller stdout/stderr/exit codes or leaking raw outputs
  - **How:** Added fail-closed command_event validation in control_observer.py and stdlib-only control_wrapper.py routed through crsi-run worktree

---

## Conversation 33 (`CONV-0033` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 10:25:23)
- **My prompt:**
  > Execute Plan 5 Phase 5.3 (Deterministic Repeat-Error & Regression Signatures)
- **What? (Distilled question):** Implement transparent deterministic error normalization, repeat-error detection, and regression signature comparison with anti-false-duplicate guards
- **Summarized response:**
  - **Insight:** Keeping compact_signature backward-compatible (no inline hash prefix by default) while re-parsing canonical fields in extract_fingerprint_from_signature preserves existing Phase 5.2 assertions without losing deterministic fingerprinting
  - **Important things to know:** Added crsi_kit/error_signatures.py (447 lines), wired crsi_kit/control_wrapper.py (422 lines), added tests/test_plan5_error_signatures.py (11 tests); SIM-0149 Accepted with 5/5 full self-eval checks (score=1.000)
  - **Pareto 80/20:** Single-responsibility module under 450 lines avoids module_size_ratchet friction and separates transient noise from semantic tokens cleanly
- **5W1H Breakdown:**
  - **Why:** Prevent false duplicate matches and enable honest repeat-error and unreverted-regression metrics in Plan 5-6 trials
  - **How:** Worktree-isolated implementation verified via crsi-run worktree evaluate (SIM-0149)

---

## Conversation 34 (`CONV-0034` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 10:33:02)
- **My prompt:**
  > Execute Plan 5, Phase 5.4 ONLY (Matched Paired Comparator) [IMPLEMENTATION]
- **What? (Distilled question):** Implement stdlib-only crsi_kit/trial_compare.py (<450 lines) and tests/test_plan5_trial_compare.py via crsi-run worktree
- **Summarized response:**
  - **Insight:** Strict 6-field matching with explicit mismatch refusal, exclusion accounting, null telemetry preservation, and conservative evidence-tier/small-N tagging keeps 3-arm comparisons honest.
  - **Important things to know:** SIM-0150 Accepted (5/5 full self-eval, score=1.000); crsi_kit/trial_compare.py (430 lines); tests/test_plan5_trial_compare.py (6/6 tests); ACTIVE_PLAN.json advanced to Phase 5.5.
  - **Pareto 80/20:** One focused stdlib comparator module (<450 lines) closes Plan 5.4 without touching legacy monoliths or loosening module_size_ratchet.
- **5W1H Breakdown:**
  - **Why:** Prevent silent overclaiming, mismatched arm pairing, and null-to-zero telemetry coercion before Plan 5.5 and Plan 6 metrics.
  - **How:** Routed through crsi-run worktree after human approval; verified with unittest + full eval_suite/eval.py.

---

## Conversation 35 (`CONV-0035` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 10:39:46)
- **My prompt:**
  > Execute Plan 5, Phase 5.5 ONLY (Zero-Leakage Trap Audit) [VERIFICATION] from docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md.
- **What? (Distilled question):** Verify Arm A zero-read, zero-output-leakage, and CRSI_HOME/CRSI_CONTROLLER_DIR separation via planted trap markers across all 9 canonical memory stores.
- **Summarized response:**
  - **Insight:** Arm A observer, command wrapper, error normalizer, and paired comparator already maintain airtight isolation across all 9 memory stores and host env dirs with zero production edits needed; dynamic decoy stdout generation is required in tests so command_argv does not mirror the stdout secret.
  - **Important things to know:** SIM-0151 Accepted; tests/test_plan5_zero_leakage_trap_audit.py (5/5) and tests/test_hygiene.py (2/2) pass; full self-eval 5/5 (score=1.000); Plan 5 (5.1-5.5) complete; ACTIVE_PLAN.json advanced to Plan 6 Phase 6.1.
  - **Pareto 80/20:** Verify zero-leakage directly via file/SQLite spies, SHA-256 digests, and child-process env probes without touching near-cap production modules.
- **5W1H Breakdown:**
  - **Why:** Confirm Arm A zero-memory control validity before Plan 6 metrics and matched 3-arm benchmarks.
  - **How:** Planted unique markers in all 9 memory stores plus host CRSI_HOME and CRSI_CONTROLLER_DIR in disposable temp fixtures and ran full Arm A lifecycle under crsi-run worktree.

---

## Conversation 36 (`CONV-0036` · `Learning_RSI` · effort: `medium` · Gemini 4 Neon (Medium) · 2026-12-13 10:58:52)
- **My prompt:**
  > Execute Plan 6 Phase 6.1 (Metric Dictionary & Formula Review) [HUMAN GATE] and ratify with dual token error (signed+MAPE), anti-survivorship timed_out handling, and (baseline-treatment)/baseline repeat-error reduction.
- **What? (Distilled question):** How should Plan 6 KPIs, null rules, timeouts, and hand-derived test vectors be specified before implementing Phases 6.2-6.4?
- **Summarized response:**
  - **Insight:** Ratified PLAN_05_P6_METRIC_DICTIONARY.md and deterministic test vectors TV-01..TV-06 with 8 stdlib unittest oracle checks (SIM-0152, 5/5 full self-eval, zero production edits).
  - **Important things to know:** Signed token_estimate_error kept for v1.0 bias compatibility alongside token_estimate_abs_error and headline MAPE.; timed_out runs are included as verified_passed=False with separate timeout_count (rate_limited/aborted/error remain exclusions); Phase 6.3 must align trial_compare.py.; Cost-per-solved-task enforces strict completeness across all 4 separate channels and returns null when solved_count=0 or any eligible run lacks that channel.
  - **Pareto 80/20:** Locking exact formulas and hand-derived JSON test vectors before writing metric code caught the signed-vs-MAPE token error mismatch and survivorship-bias timeout trap at zero implementation cost.
- **5W1H Breakdown:**
  - **Why:** Prevent statistical overclaiming, survivorship bias, and formula drift across Plans 6.2-6.4.
  - **How:** Authored PLAN_05_P6_METRIC_DICTIONARY.md, plan6_metric_test_vectors.json (TV-01..TV-06), and test_plan6_metric_vectors.py via crsi-run worktree (SIM-0152) and ratified at human gate.
  - **Where:** docs/plans/PLAN_05_P6_METRIC_DICTIONARY.md, tests/fixtures/plan6_metric_test_vectors.json, tests/test_plan6_metric_vectors.py
- **Trace:** tags: `plan6, metrics, human-gate, test-vectors` · SIM: `SIM-0152` · files: `docs/plans/PLAN_05_P6_METRIC_DICTIONARY.md, tests/fixtures/plan6_metric_test_vectors.json, tests/test_plan6_metric_vectors.py, docs/plans/ACTIVE_PLAN.json, docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md`

---

## Conversation 37 (`CONV-0037` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 11:11:54)
- **My prompt:**
  > Execute Plan 6, Phase 6.2 ONLY (Dual-Channel Cost Contract) [IMPLEMENTATION]
- **What? (Distilled question):** Implement ratified Dual-Channel Cost Contract in bounded stdlib module and verify against TV-01..TV-03 plus edge cases
- **Summarized response:**
  - **Insight:** Keeping proof_metrics.py as a clean standalone module (313 lines) avoided eating into control_observer.py's 500-line ratchet cap while delegating signed error computation for v1.0 compatibility; Windows temp-path comparisons in isolated tests must resolve() both sides to handle 8.3 short paths.
  - **Important things to know:** Added crsi_kit/proof_metrics.py and tests/test_plan6_cost_contract.py via crsi-run worktree (SIM-0153 Accepted, 5/5 full self-eval checks, score=1.000, 7/7 new tests + 2/2 hygiene tests passing).
  - **Pareto 80/20:** Verify cost-per-solved-task strict completeness and MAPE non-cancellation directly against ratified JSON fixtures before wiring Phase 6.3 learning metrics.
- **5W1H Breakdown:**
  - **Why:** Prevent blended/fabricated cost claims and sign-cancellation in token estimation accuracy
  - **How:** Bounded stdlib module crsi_kit/proof_metrics.py + unittest suite routed through crsi-run worktree
  - **Where:** crsi_kit/proof_metrics.py, tests/test_plan6_cost_contract.py

---

## Conversation 38 (`CONV-0038` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 11:28:40)
- **My prompt:**
  > Execute Plan 6, Phase 6.3 ONLY (Descriptive Learning Metrics) [IMPLEMENTATION]
- **What? (Distilled question):** Implement verified solve rate (with anti-survivorship timed_out), observer repeat-error reduction, SIM ledger repeat-rejection avoidance & post-hoc rework rate, unreverted regression rate, and strict 6-field match-key pairwise deltas verified against TV-01, TV-02, TV-04, TV-05/05b, TV-06
- **Summarized response:**
  - **Insight:** Putting Phase 6.3 in a dedicated bounded stdlib module (crsi_kit/learning_metrics.py, 445 lines) that composes proof_metrics.py, metrics.py, and trial_compare.py avoids breaking Plan 5.4 tests and stays strictly under module_size_ratchet caps.
  - **Important things to know:** SIM-0154 Accepted (5/5 full self-eval checks, score=1.000); 6/6 tests in tests/test_plan6_learning_metrics.py and 2/2 hygiene checks pass; ACTIVE_PLAN.json advanced to Phase 6.4.
  - **Pareto 80/20:** Verified solve rate with anti-survivorship timed_out=False, paired repeat-error relative reduction with baseline<=0 guard, and strict 6-field match-key pairing prevent survivorship bias and cross-commit contamination.
- **5W1H Breakdown:**
  - **Why:** Deliver honest descriptive learning metrics before adding Phase 6.4 conservative statistical summaries
  - **How:** Routed through crsi-run worktree start/evaluate with Tier-1 and Tier-2 eval gates

---

## Conversation 39 (`CONV-0039` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 11:40:28)
- **My prompt:**
  > Execute Plan 6, Phase 6.4 ONLY (Conservative Statistical Summary) [IMPLEMENTATION]
- **What? (Distilled question):** Implement Plan 6 Phase 6.4 conservative statistical summary with 5-condition sufficiency gating, exact two-sided sign test, deterministic seeded bootstrap CI, and TV-01..TV-06 verification
- **Summarized response:**
  - **Insight:** Composing learning_metrics.py, proof_metrics.py, and trial_compare.py inside a single new 368-line stdlib module crsi_kit/statistical_summary.py preserves all existing module_size_ratchet caps while cleanly enforcing fail-closed inferential suppression and exact nonparametric stats.
  - **Important things to know:** Added crsi_kit/statistical_summary.py (368 lines) and tests/test_plan6_statistical_summary.py (6/6 tests); SIM-0155 rejected on transient Windows parallel-load flake in unrelated test_v081_hardening.py; SIM-0156 accepted with 5/5 full self-eval checks (score=1.000); advanced ACTIVE_PLAN.json to Phase 6.5.
  - **Pareto 80/20:** Verify all 5 insufficiency conditions independently and test exact Fraction-backed math.comb sign tests plus seeded bootstrap determinism before running Phase 6.5 matched 3-arm benchmarks.
- **5W1H Breakdown:**
  - **Why:** Prevent statistical overclaiming on small-N, K=1, unpinned, or mismatched benchmark batches while providing reproducible nonparametric inference on sufficient batches.
  - **How:** Routed new module and unittest suite through crsi-run worktree start/evaluate with Tier 1 + Tier 2 eval_suite/eval.py and strict CRSI_HOME/CRSI_CONTROLLER_DIR isolation.

---

## Conversation 40 (`CONV-0040` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 11:50:36)
- **My prompt:**
  > Execute Plan 6, Phase 6.5 ONLY (Matched 3-Arm Benchmark Runs) [BENCHMARK]
- **What? (Distilled question):** Run pre-registered 12-task 3-arm matched benchmark with strict isolation, raw JSONL, dual-channel null telemetry, conservative statistical summary, and human hand-verification row guide.
- **Summarized response:**
  - **Insight:** Offline deterministic 3-arm runs must carry evidence_tier=mechanism_test so statistical_summary automatically suppresses inferential p-values and tags the batch descriptive / insufficient evidence until live held-out or human trials run.
  - **Important things to know:** SIM-0157 Accepted (5/5 full self-eval, score=1.000); 72 matched runs (T01-T12 x K=2 x 3 arms) at pinned snapshot 416f3f8; 24/24 Arm A trap checks passed with 0 leaks; Arm A 18/24 (75.0%), Arm B 22/24 (91.7%), Arm C 24/24 (100.0%); Arm C 0/24 unreverted regressions vs 2/24 in A/B; actual token/USD fields strictly null; T08 attempt 1 spotlighted at JSONL lines 43-45.
  - **Pareto 80/20:** Verify end-to-end observer -> metrics -> conservative summary pipeline with zero paid APIs and auditable raw-row hand-verification before advancing to Plan 7.
- **5W1H Breakdown:**
  - **Why:** Close Plan 6 with reproducible, auditable 3-arm evidence and zero statistical overclaiming.
  - **How:** Built stdlib plan6_matched_benchmark.py in isolated crsi-run worktree, ran 72 isolated runs, verified via test_plan6_matched_benchmark.py and full eval_suite/eval.py.

---

## Conversation 41 (`CONV-0041` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 11:58:43)
- **My prompt:**
  > Execute Plan 7 Phase 7.1 ONLY (Labeled Dependency Benchmark Fixtures) with plan-and-approve gate and crsi-run worktree.
- **What? (Distilled question):** Build deterministic labeled dependency benchmark fixtures and ground-truth manifest for Plan 7.1.
- **Summarized response:**
  - **Insight:** Generating fixture repos on demand with canonical LF endings and pinned tree SHA-256 digests avoids unittest discover collisions while guaranteeing AST-verified untraced dynamic dependencies.
  - **Important things to know:** Added tests/fixtures/plan7_dependency_fixtures.py, tests/fixtures/plan7_dependency_manifest.json (4 repos, 6 cases), and tests/test_plan7_dependency_fixtures.py (6/6 passing). SIM-0158 Accepted, 5/5 full eval score=1.000.
  - **Pareto 80/20:** Zero-dep stdlib fixture generator + manifest unlocks honest Plan 7.2-7.4 recall/irrelevant-rate measurement with 0 production file edits.
- **5W1H Breakdown:**
  - **Why:** Provide auditable ground-truth necessary_files labels including dynamic/plugin risk before implementing repository_context.py.
  - **How:** Routed 3 new files through crsi-run worktree, verified determinism, AST/cycle/dynamic invariants, fixture self-tests, and CRSI_HOME isolation.

---

## Conversation 42 (`CONV-0042` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 12:42:11)
- **My prompt:**
  > Execute Plan 7 Phase 7.2 (Deterministic Read-Only Context Ranker)
- **What? (Distilled question):** Implement crsi_kit/repository_context.py (<450 lines, stdlib-only) and focused tests against Phase 7.1 fixtures without changing crsi-status.
- **Summarized response:**
  - **Insight:** Scoping dynamic-risk AST checks to targets plus forward static imports avoids repo-wide false positives while catching importlib/pkgutil/getattr/dunder-import dependencies; separating forward and reverse BFS prevents caller-import leakage.
  - **Important things to know:** SIM-0159 Accepted; 5/5 full self-eval passing (score=1.000); crsi_kit/repository_context.py=413 lines; 7/7 Phase 7.2 tests + 2/2 hygiene tests passing; ACTIVE_PLAN advanced to 7.3.
  - **Pareto 80/20:** Reusing arch_graph AST/exclusion helpers and additive integer scoring gave deterministic, explainable context ranking in 413 lines with zero external dependencies.
- **5W1H Breakdown:**
  - **Why:** Cut irrelevant file reads deterministically without hiding necessary files or introducing LLM calls.
  - **How:** Built bounded traversal, AST import/caller BFS, config/test linkage, dynamic-risk detection, and unittest coverage via crsi-run worktree.

---

## Conversation 43 (`CONV-0043` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 12:55:22)
- **My prompt:**
  > Execute Plan 7 Phase 7.3 (/how-Style Human & Agent Suggestion Output)
- **What? (Distilled question):** Implement advisory /how context suggestion formatter and CLI wiring consuming rank_repository_context without regressing default crsi-status
- **Summarized response:**
  - **Insight:** Putting register_how_args and dispatch_how_args inside crsi_kit/how_map.py kept the crsi_kit/status.py hook to 5 lines (1422<=1429 ratchet) after SIM-0160 caught a 1441>1429 breach
  - **Important things to know:** SIM-0161 Accepted (5/5 full self-eval, score=1.000); crsi_kit/how_map.py (304 lines, schema crsi.how_suggestion.v1), crsi_kit/status.py (+5 lines), tests/test_plan7_how_map.py (7/7 tests passing)
  - **Pareto 80/20:** 5-line CLI delegation + standalone formatter module delivers read-only /how suggestions, dynamic-risk warnings, estimated-only budgets, and expand commands with zero monolith bloat
- **5W1H Breakdown:**
  - **Why:** Cut irrelevant file reads with deterministic advisory context suggestions without silent suppression
  - **How:** crsi-run worktree cycle with rank_repository_context consumer, Markdown/JSON formatters, and isolated unittest coverage

---

## Conversation 44 (`CONV-0044` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 13:10:33)
- **My prompt:**
  > Execute Plan 7 Phase 7.4 (Recall & Context Efficiency Benchmark)
- **What? (Distilled question):** Benchmark /how ranked context vs full-tree exploration on Phase 7.1 fixtures with false-negatives-first audit, honest mechanism_test tier, and null actual_tokens
- **Summarized response:**
  - **Insight:** Static AST ranking hits 18/18 (100%) recall on static cases and cuts bytes by 32.3% (distractors 5.7% vs 42.0%), but misses 1 dynamic plugin dependency (P7-C04 normalize.py) even under --all; dynamic_risk warnings fired 2/2 with 0/4 false positives, giving auditable evidence for Phase 7.5.
  - **Important things to know:** SIM-0162 caught 526>500 module_size_ratchet; SIM-0163 accepted 434-line crsi_kit/context_benchmark.py, docs/plans/PLAN_05_P7_4_CONTEXT_BENCHMARK.md, tests/test_plan7_context_benchmark.py; 5/5 full self-eval score=1.000; overall recall 27/28 (96.4%).
  - **Pareto 80/20:** Measure Phase 7.2/7.3 unmodified and inspect false negatives first so Phase 7.5 gate rests on honest evidence.
- **5W1H Breakdown:**
  - **Why:** Phase 7.5 human constraint gate requires auditable false-negative and efficiency evidence before deciding whether /how stays advisory-only.
  - **How:** Built deterministic stdlib benchmark runner in worktree, compared top_k=10 and --all vs full-tree baseline, verified with unittest and 5/5 self-eval.

---

## Conversation 45 (`CONV-0045` · `Learning_RSI` · effort: `low` · Gemini 4 Neon Medium · 2026-12-13 13:22:52)
- **My prompt:**
  > Execute Plan 7 Phase 7.5 Constraint Gate Decision [HUMAN GATE] and ratify ADVISORY-ONLY for /how in ADR 0004
- **What? (Distilled question):** Should /how remain strictly advisory-only or become a hard context constraint based on Phase 7.4 mechanism_test evidence?
- **Summarized response:**
  - **Insight:** Ratified ADVISORY-ONLY for /how in docs/adr/0004-plan7-context-constraint-gate.md; static AST missed dynamic dispatch in P7-C04 even under --all, and synthetic -32.3% bytes/-32.4% est. tokens are tagged strictly as synthetic estimates with actual_tokens=null and live_task_success_rate=null.
  - **Important things to know:** ADR 0004 ratified ADVISORY-ONLY; Plan 7 marked Done (7.1-7.5); ACTIVE_PLAN.json advanced to Plan 8 Phase 8.1; SIM-0164 Accepted 5/5 full self-eval score=1.000
  - **Pareto 80/20:** Never promote static AST retrieval to a hard allowlist while dynamic dispatch causes unrecoverable static FNs; prefer default advisory context with logged expansion even if held-out recall clears >=99%.
- **5W1H Breakdown:**
  - **Why:** Prevent silent file suppression from breaking dynamic-dispatch tasks and keep benchmark claims honest to mechanism_test evidence.
  - **How:** Routed ADR 0004, PLAN_05_LCOS_MASTER_BACKLOG.md, and ACTIVE_PLAN.json through crsi-run worktree evaluate (SIM-0164).
  - **Where:** docs/adr/0004-plan7-context-constraint-gate.md, docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md, docs/plans/ACTIVE_PLAN.json
- **Trace:** tags: `plan7, phase75, adr0004, human-gate, advisory-only` · SIM: `SIM-0164` · files: `docs/adr/0004-plan7-context-constraint-gate.md, docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md, docs/plans/ACTIVE_PLAN.json`

---

## Conversation 46 (`CONV-0046` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 13:30:30)
- **My prompt:**
  > Execute Plan 8 Phase 8.1 (Telemetry-Backed Friction Inventory, READ-ONLY)
- **What? (Distilled question):** Produce telemetry-backed friction inventory from Plan 5-6 observer logs and sim_ledger.json without touching production code
- **Summarized response:**
  - **Insight:** Nearly half (5/12 = 41.7%) of recent Plan 1-7 rejections were deterministic pre-flight bookkeeping mistakes (module_size_ratchet and missing --allow-eval-change), and eval_cache replayed a cached exit-1 flake (SIM-0122 -> SIM-0123).
  - **Important things to know:** SIM-0165 Accepted (5/5 full self-eval, score=1.000); published docs/plans/PLAN_05_P8_1_FRICTION_INVENTORY.md; advanced ACTIVE_PLAN.json to 8.2; rejected 6 unmeasured optimization ideas.
  - **Pareto 80/20:** Measure repo logs before optimizing: fixing cacheability, pure plan validation, and pre-flight checks beats speculative vector search or daemons.
- **5W1H Breakdown:**
  - **Why:** Anchor Plan 8.2-8.5 strictly in observed telemetry rather than unmeasured optimization guesses.
  - **How:** Inspected sim_ledger.json (164), .crsi_events.jsonl (300), Plan 6 observer JSONL (72), and pilot trials (6) read-only; routed 3 doc/plan edits through crsi-run worktree.

---

## Conversation 47 (`CONV-0047` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 13:42:22)
- **My prompt:**
  > Execute Plan 8 Phase 8.2 ONLY (Extract Pure Deterministic Operations) from PLAN_05_LCOS_MASTER_BACKLOG.md
- **What? (Distilled question):** Extract telemetry-backed pure deterministic operations (F1, F3, F4) with backward-compatible wrappers and focused unit tests
- **Summarized response:**
  - **Insight:** Initial worktree attempt SIM-0166 caught a real backward-compatibility contract: test_v082_phase2 expects deterministic exit_code=0 results to cache even with contract blocking_failures; keeping allow_blocking_failures=True default while rejecting timeouts and all nonzero exits fixed F1 cleanly (SIM-0167, 5/5 full self-eval).
  - **Important things to know:** Modified 3 production files (eval_cache.py 256L, plan_store.py 218L, sim_store.py 1277/1278L) and added tests/test_plan8_pure_deterministic_ops.py (6 tests); SIM-0167 Accepted 5/5 score=1.000; advanced ACTIVE_PLAN.json to Phase 8.3.
  - **Pareto 80/20:** Pure helpers with thin compatibility wrappers isolate deterministic logic for testing and prevent transient nonzero failure cache poisoning without breaking legacy callers.
- **5W1H Breakdown:**
  - **Why:** Eliminate F1 transient-failure cache replay, F4 silent plan-status coercion/notes truncation, and F3 I/O-coupled duplicate matching
  - **How:** Extracted is_eval_result_cacheable, build_eval_cache_key_payload, validate_plan_pointer_payload, and find_duplicate_rejected_entries via isolated crsi-run worktree

---

## Conversation 48 (`CONV-0048` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 13:49:36)
- **My prompt:**
  > Execute Plan 8, Phase 8.3 ONLY (Canonical Serialization & Stable Ordering) from PLAN_05_LCOS_MASTER_BACKLOG.md
- **What? (Distilled question):** Enforce canonical JSON serialization, documented stable sort keys, and consistent null/error contracts across eval_cache, plan_store, and metrics with golden tests
- **Summarized response:**
  - **Insight:** Canonical sort_keys=True serialization must be paired with an explicit LRU eviction key (eval_cache_eviction_key) so sorted disk round-trips never break eviction order, and direct callers like sim_cli.py must be checked before nullifying numeric display fields.
  - **Important things to know:** SIM-0168 Accepted (5/5 full self-eval, score=1.000, 50.1s); 30/30 focused tests + full suite passed; 3 production files (eval_cache.py 282L, plan_store.py 232L, metrics.py 404L) + tests/test_plan8_canonical_serialization.py
  - **Pareto 80/20:** 3 targeted stdlib modules + 1 golden test suite eliminated F1/F4 serialization drift with zero caller regressions
- **5W1H Breakdown:**
  - **Why:** Close Plan 8.1 friction items F1 and F4 so public JSON/CSV/Markdown outputs and error/null schemas are deterministic and byte-stable
  - **How:** Added serialize_eval_cache_store, eval_cache_eviction_key, serialize_plan_pointer, uniform load_active_plan/cache_stats null schemas, metrics_row_sort_key, gist_sort_key, and export_metrics_json in an isolated worktree
  - **Where:** crsi_kit/eval_cache.py, crsi_kit/plan_store.py, crsi_kit/metrics.py, tests/test_plan8_canonical_serialization.py

---

## Conversation 49 (`CONV-0049` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 13:58:40)
- **My prompt:**
  > Execute Plan 8, Phase 8.4 ONLY (Efficiency Verification) [VERIFICATION] from docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md
- **What? (Distilled question):** Verify before/after runtime, determinism, retry avoidance, and assertion parity for Plan 8.2-8.3 changes on isolated fixtures and publish verification report + tests
- **Summarized response:**
  - **Insight:** Empirical subprocess comparison of git-archived ae8c41b vs 54a1162 (with sys.path shadowing guard) proved all Phase 8.2-8.3 changes improve reliability/determinism with zero latency regressions; live SIM-0169 flake in test_plan3_project_locking.py also validated F1 non-caching of exit_code=1
  - **Important things to know:** SIM-0170 Accepted (5/5 full self-eval, score=1.000, 0 prod files modified); F1 -50% retries on flake, F3 pure matcher 2.23x faster (0.2202ms vs 0.4907ms), F4 693/693 notes preserved and 4/4 permutation-invariant exports; unmeasured actual_tokens/actual_cost_usd kept null
  - **Pareto 80/20:** Retain all Phase 8.2-8.3 changes with 0 production churn; move directly to Phase 8.5 P-Stack /no-prose Audit [HUMAN GATE]
- **5W1H Breakdown:**
  - **Why:** Ensure Plan 8 optimizations are backed by measured before/after evidence rather than intuition
  - **How:** Ran isolated before/after Python subprocess microbenchmarks, added tests/test_plan8_efficiency_verification.py and docs/plans/PLAN_05_P8_4_EFFICIENCY_VERIFICATION.md via crsi-run worktree

---

## Conversation 50 (`CONV-0050` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 14:09:40)
- **My prompt:**
  > Execute Plan 8 Phase 8.5 ONLY (P-Stack /no-prose Audit of Agent Instructions) [VERIFICATION] [HUMAN GATE] with Option A approval and AST/diff guardrails
- **What? (Distilled question):** Audit AGENTS.md, START_PROMPT.md, and .agents/rules/crsi-sim.md; convert enforceable F2/F5 rules to deterministic Python tests; prune duplicated auto-injected prose under human gate
- **Summarized response:**
  - **Insight:** Only AGENTS.md and .agents/rules/crsi-sim.md burn recurring per-turn tokens (START_PROMPT.md is a human copy-paste sheet pinned by v0.9.2 tests); converting stdlib/budget/ratchet rules to deterministic tests cut auto-injected bytes by 29.6% (-1277B) at 6/6 harness parity
  - **Important things to know:** SIM-0171 accepted (5/5 full self-eval, score=1.000, 0 production code edits); auto-injected prose 4315B->3038B (-29.6%, -319 est. tokens/turn); actual_tokens=null; live_llm_compliance_delta=null; evidence_tier=mechanism_test; Plan 8 marked Done, ACTIVE_PLAN advanced to 9.1
  - **Pareto 80/20:** Enforceable rules belong in deterministic AST/ratchet tests, not repeated prose; keep a single-source-of-truth AGENTS.md with a mandatory pointer in .agents/rules/crsi-sim.md

---

## Conversation 51 (`CONV-0051` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 14:24:07)
- **My prompt:**
  > Execute Plan 9 Phase 9.1 (Public Contract Characterization) for crsi_kit/loop_runner.py with zero production edits
- **What? (Distilled question):** Perform read-only /how trace of loop_runner.py and lock public contract characterization tests
- **Summarized response:**
  - **Insight:** Locked 8 public contract surfaces in tests/test_plan9_loop_runner_contract.py (430 lines) via isolated worktree (SIM-0172, 5/5 full self-eval, score=1.000, 0 production edits)
  - **Important things to know:** strict crsi.eval.v1 checks require detail:str; .crsi_events.jsonl uses stage and event_type; restore order on reject is _restore_targets -> _cleanup_unexpected_created_files -> _cleanup_snapshot
  - **Pareto 80/20:** Zero-risk read-only test lock before Phases 9.2-9.4 decomposition

---

## Conversation 52 (`CONV-0052` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 14:32:29)
- **My prompt:**
  > Execute Plan 9 Phase 9.2 ONLY: extract canonical crsi_kit/evaluator_contract.py from eval_contract.py and loop_runner.py with backward-compatible shims
- **What? (Distilled question):** Extract crsi_kit/evaluator_contract.py (Plan 9 Phase 9.2)
- **Summarized response:**
  - **Insight:** Keeping subprocess execution in loop_runner.py avoided both exceeding the 500-line module_size_ratchet cap and breaking 5 mock.patch('crsi_kit.loop_runner.subprocess.Popen') tests, while consolidating the Plan 1 crsi.eval.v1 contract + is_eval_timeout cleanly into a 441-line canonical evaluator_contract.py.
  - **Important things to know:** SIM-0173 Accepted (5/5 full self-eval, score=1.000, 63.2s); evaluator_contract.py=441 lines, eval_contract.py shim=22 lines, loop_runner.py=2491 lines; 38/38 targeted tests + full suite green; advanced ACTIVE_PLAN.json to Phase 9.3.
  - **Pareto 80/20:** Preserving object identity across evaluator_contract, eval_contract shim, and loop_runner re-exports delivers the durable LCOS subsystem boundary with zero behavioral drift.

---

## Conversation 53 (`CONV-0053` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 14:41:06)
- **My prompt:**
  > Execute Plan 9 Phase 9.3 ONLY (Extract recovery_manager.py) from docs/plans/PLAN_05_LCOS_MASTER_BACKLOG.md
- **What? (Distilled question):** Extract snapshot/restore/lock recovery responsibility from crsi_kit/loop_runner.py into canonical crsi_kit/recovery_manager.py (<=450 lines)
- **Summarized response:**
  - **Insight:** Extracted crsi_kit/recovery_manager.py (443 lines) and shrank crsi_kit/loop_runner.py by 367 lines (2491 -> 2124) while preserving 100% identity re-exports and lr.atomic_copy_file fault-injection compatibility via copy_file_fn forwarding.
  - **Important things to know:** SIM-0174 Accepted; 50/50 targeted recovery/contract tests + 5/5 full self-eval passed (score=1.000, 68.7s); ACTIVE_PLAN advanced to 9.4.
  - **Pareto 80/20:** 20% audit of all mock.patch and lr.atomic_copy_file fault-injection sites before moving code prevented silent crash-test regressions during extraction.

---

## Conversation 54 (`CONV-0054` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 14:51:59)
- **My prompt:**
  > Execute Plan 9 Phase 9.4 ONLY (Extract Gate / Persistence Boundary) with always-wait-for-Approved guardrail and isolated crsi-run worktree
- **What? (Distilled question):** Extract pure gate/verdict evaluation and SIM ledger/event persistence from loop_runner.py into canonical gate_persistence.py
- **Summarized response:**
  - **Insight:** Bundling shared cycle fields in a frozen DecisionContext and factoring a single _persist_decision helper kept gate_persistence.py at 436 lines (<=450 cap) while shrinking loop_runner.py by 248 lines to 1,876 with zero behavioral drift.
  - **Important things to know:** SIM-0175 Accepted (5/5 full self-eval, score=1.000, 63.0s); created crsi_kit/gate_persistence.py (436 lines) and tests/test_plan9_gate_persistence_extract.py (199 lines); updated crsi_kit/loop_runner.py (1,876 lines); advanced ACTIVE_PLAN.json to Phase 9.5.
  - **Pareto 80/20:** Prefer one canonical gate_persistence.py with frozen DecisionContext over multi-arg persistence wrappers to stay under the 500-line module_size_ratchet cap while keeping 100% identity-preserving re-exports.

---

## Conversation 55 (`CONV-0055` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 14:58:13)
- **My prompt:**
  > Execute Plan 9 Phase 9.5 Measured Next-Module Review human gate for memory_index.py vs memory_facade.py
- **What? (Distilled question):** Evaluate whether to extract memory_facade.py from memory_index.py using measured git churn, SIM defect rate, and caller coupling
- **Summarized response:**
  - **Insight:** Option A approved: close Plan 9 without extracting memory_facade.py because memory_index.py has 0 commits and 0 SIM entries since Plan 0 baseline; defer 4 private helper imports in status.py and risk_advisor.py until Plan 12.2 unlocks after Plan 11.6 Go
  - **Important things to know:** memory_index.py: 2058 lines at legacy cap, 6 commits all-time, 0 commits since 6d9c898, 5A/2R SIM all-time, 0A/0R since Plan 0, 3-module fan-out, 8 production callers, 8 direct test files
  - **Pareto 80/20:** Prefer evidence-based non-extraction over speculative refactoring of stable modules

---

## Conversation 56 (`CONV-0056` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 15:12:29)
- **My prompt:**
  > Execute Plan 10 Phase 10.1 pre-registration of held-out OOD transfer, exception-abstention, and cross-project firewall suite
- **What? (Distilled question):** Pre-register plan10_ood_transfer_v1 protocol before Phase 10.2 evaluation
- **Summarized response:**
  - **Insight:** Explicit SRC-to-OOD attribution, a 5th irrelevant rule lifecycle state, and counting timed_out as verified_passed=False prevent post-hoc attribution drift and survivorship bias.
  - **Important things to know:** Ratified docs/plans/PLAN_10_OOD_TRANSFER_PROTOCOL.md v1.0 (10 held-out tasks, 5 lifecycle states, 3 Project A->B firewall probes, seed=20261213); SIM-0177 Accepted 5/5 full self-eval (score=1.000); advanced ACTIVE_PLAN.json to 10.2.
  - **Pareto 80/20:** Freeze protocol spec via worktree before running Phase 10.2 benchmark harness

---

## Conversation 57 (`CONV-0057` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 15:22:27)
- **My prompt:**
  > Execute Plan 10 Phase 10.2 ONLY (OOD Transfer Evaluation)
- **What? (Distilled question):** Implement and run plan10_ood_transfer_v1 across 10 held-out tasks and 3 matched arms
- **Summarized response:**
  - **Insight:** Implemented plan10_ood_specs.py (OOD-05/OOD-06/EXC-03/EXC-04 + anti-Goodhart audit), plan10_ood_benchmark.py (60-run 3-arm distractor-hardened runner, seed 20261213, strict null telemetry, mechanism_test tier), and tests/test_plan10_ood_transfer.py via isolated crsi-run worktree (SIM-0178, 5/5 full self-eval, score=1.000).
  - **Important things to know:** Arm A: 0/12 pos, 0/8 exc, 0/8 FAR, 0/20 overall; Arm B FTS5: 8/12 (66.7%) pos, 0/8 exc, 6/8 (75.0%) FAR, 8/20 (40.0%) overall, R@3=7/10/MRR=0.6167; Arm C Full CRSI: 12/12 (100%) pos, 8/8 (100%) exc, 0/8 (0%) FAR, 20/20 (100%) overall, R@3=10/10/MRR=1.0000, exc-surfacing=4/4; 0 leaks, 0 host writes, 0 timeouts.
  - **Pareto 80/20:** Strictly separate plan10_ood_transfer_v1 from legacy transfer_engineering_12 and attribute FAR strictly to rule-applying arms rather than untouched Arm A starter bugs.

---

## Conversation 58 (`CONV-0058` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 15:33:43)
- **My prompt:**
  > Execute Plan 10 Phase 10.3 (Exceptions, Abstention & Cross-Project Firewall Test) and fix any real firewall leaks uncovered
- **What? (Distilled question):** Verify 5-state rule lifecycle (LC-01..LC-05) and 3 adversarial Project A -> B privacy firewall probes (FW-01..FW-03) with canary_leaks=0
- **Summarized response:**
  - **Insight:** Reading query paths before writing tests uncovered two real cross-project leaks: convo_store.query_conversations boosted instead of filtering by project (FW-01), and status.build_status exposed global_candidate lessons in relevant_memories under --query when include_unverified_candidates=False (FW-02).
  - **Important things to know:** LC-01..LC-05 5/5 passed across SQLite FTS5 & Python BM25; FW-01..FW-03 3/3 passed with canary_leaks=0 and 0 host ~/.crsi/ writes; SIM-0179 Accepted 5/5 full self-eval (score=1.000); gists.jsonl documented as user_profile exploratory under shared CRSI_HOME.
  - **Pareto 80/20:** Always audit query/search retrieval paths alongside list/export paths when verifying privacy firewalls.
- **5W1H Breakdown:**
  - **Why:** Prevent cross-project data leakage and false rule application before blind human audit (Phase 10.4).
  - **How:** Fixed convo_store.py and status.py inside an isolated crsi-run worktree, added tests/test_plan10_lifecycle_and_firewall.py, published PLAN10_P10_3_FIREWALL_VERIFICATION.md, and verified via full eval_suite/eval.py.
- **Trace:** tags: `plan10, phase10_3, privacy_firewall, rule_lifecycle` · SIM: `SIM-0179`

---

## Conversation 59 (`CONV-0059` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 15:45:31)
- **My prompt:**
  > Execute Plan 10 Phase 10.4 (Blind Human Audit Rubric [HUMAN GATE]) with honest pending closeout, extended anti-leakage checks, and explicit rater disagreement preservation.
- **What? (Distilled question):** Design and build Plan 10 Phase 10.4 blinded human audit rubric, packet builder/validator/unblinder, Phase 10.2 blinded artifacts, and tests; pause before advancing ACTIVE_PLAN.json.
- **Summarized response:**
  - **Insight:** Stripping short arm labels (arm_a/b/c, control) plus arm-fingerprinting observer fields (memory_reads_disabled, memory_reads_count, obs_ run IDs) prevents subtle blinding leaks, while keeping human_scoring_status pending and preserving per-item rater disagreement avoids premature gate closure and mean-collapsing.
  - **Important things to know:** SIM-0180 accepted (5/5 full self-eval, score=1.000); 19/19 focused+hygiene tests passed; 0 production files edited; 30 blinded items built (packet_sha256=d0330268ed85) with 0 blinding leaks; ACTIVE_PLAN.json held at Phase 10.4 pending human sign-off.
  - **Pareto 80/20:** Deliver reusable stdlib blinded audit tooling and verified blinded artifacts with 0 production churn, then pause at the human gate before unblinding or advancing to Phase 10.5.

---

## Conversation 60 (`CONV-0060` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 16:07:31)
- **My prompt:**
  > Execute Plan 10 Phase 10.5 independent replication benchmark under second nested monorepo layout and 56-entry distractor condition
- **What? (Distilled question):** Run frozen 8-task 3-arm independent replication and publish verbatim attenuation and zero-lift results
- **Summarized response:**
  - **Insight:** Freezing specs before first run surfaced honest exception-surfacing attenuation on REP-EXC-02 (FAR 2/6, 0 unreverted via rollback) and exact 0/2 novel-task zero-lift tie.
  - **Important things to know:** plan10_p105_independent_replication_v1: 48 runs (8 tasks x K=2 x 3 arms, seed 20261214, mechanism_test); Arm A 0/16, Arm B 6/16 (37.5%), Arm C 12/16 (75.0%: 8/8 pos, 4/6 exc, 0/2 novel); 0 Arm A leaks, 0 host ~/.crsi/ writes; SIM-0182 5/5 full self-eval score=1.000.
  - **Pareto 80/20:** Zero production edits; both new scripts <450 lines; Plan 10 marked [~] Partial with 10.4 scoring carried into Plan 11.6 Go/No-Go.

---

## Conversation 61 (`CONV-0061` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 16:23:36)
- **My prompt:**
  > Execute Plan 11 Phase 11.1 (Auditable Scorecard Export First) with anti-laundering evidence_tier, cross-platform LF determinism, and clean Phase 11.2 API
- **What? (Distilled question):** Implement deterministic auditable scorecard export (JSON/CSV/Markdown) and crsi-sim scorecard CLI before UI charts
- **Summarized response:**
  - **Insight:** Derived per-arm excluded_runs directly from stat_report exclusions (catching a 0-count gap when eligible_runs are pre-filtered), enforced fail-closed tier-laundering rejection on --evidence-tier, and kept scorecard_export.py at 447 lines with LF atomic writes.
  - **Important things to know:** SIM-0183 Accepted (5/5 full self-eval score=1.000); 3 production files (scorecard_export.py 447L, sim_cli_parser.py, sim_cli.py) + tests/test_plan11_scorecard_export.py (7/7 tests passing); real Plan 10.5 JSONL verified (Arm A 0/16, Arm B 6/16, Arm C 12/16, strict null cost/tokens).
  - **Pareto 80/20:** Shipping the canonical build_auditable_scorecard() contract first gives Phase 11.2 Proof UI a single validated data source with zero chart-layer metric drift.
- **Trace:** tags: `plan11, phase11-1, scorecard, determinism`

---

## Conversation 62 (`CONV-0062` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 17:32:01)
- **My prompt:**
  > Execute Plan 11 Phase 11.2a Proof UI, Human Approval Queue, and Data Ownership backend APIs
- **What? (Distilled question):** Split Plan 11.2 into 11.2a (3 backend files) and 11.2b (2 frontend files) and implement 11.2a with zero-mutation fail-closed approve, tight observer log allowlist, redaction_caveat, atomic turn delete, and SQLite sync
- **Summarized response:**
  - **Insight:** Checking verify_promotion_gates before approve_rule guarantees zero-mutation fail-closed rejection on bad rules; fixing Plan 11 active row wording in PLAN_05_LCOS_MASTER_BACKLOG.md resolved a pre-existing arch_graph active-state classification mismatch
  - **Important things to know:** SIM-0185 accepted with 5/5 full self-eval score=1.000; ui_proof.py=446 lines, ui_server.py=800/804, ui_dashboard.py=497/500; 30/30 focused API/security/hygiene/arch tests pass; ACTIVE_PLAN.json advanced to 11.2b
  - **Pareto 80/20:** Isolating new UI APIs in a single <450-line module kept ui_server.py and ui_dashboard.py under ratchet caps and respected the <=3 production file rule
- **5W1H Breakdown:**
  - **Why:** Deliver auditable Proof UI APIs with strict null telemetry, human-gated global promotion, and user data ownership controls
  - **How:** Implemented crsi_kit/ui_proof.py with minimal wiring in ui_server.py and ui_dashboard.py inside an isolated crsi-run worktree
- **Trace:** tags: `plan11,phase11.2a,proof_ui,approval_queue,data_ownership`

---

## Conversation 63 (`CONV-0063` · `Learning_RSI` · effort: `medium` · Gemini 4 Neon · 2026-12-13 17:40:35)
- **My prompt:**
  > Execute Plan 11 Phase 11.2b Offline Proof UI Frontend Tab (Scorecard + Approval Queue + Data Ownership)
- **What? (Distilled question):** Build offline Proof & Governance tab in crsi-ui rendering validated scorecards, firewall-gated approval queue, and CoALA data ownership controls
- **Summarized response:**
  - **Insight:** Wrapping setMainTab/renderState from proof_ui.js avoids touching executive_dashboard.js (498/500 cap); real wheel build and 303 cookie-bootstrap live server tests catch packaging and auth redirect nuances early
  - **Important things to know:** proof_ui.js is 387 lines (<450), zero CDNs/external URLs, passes node --check, live 303->200 CSP injection, and _crsi_build wheel bundling; SIM-0186 passed 5/5 full self-eval score=1.000
  - **Pareto 80/20:** Deliver 100% offline Proof & Governance UI in 2 production files without loosening any size cap or security gate
- **5W1H Breakdown:**
  - **Why:** Expose Phase 11.1/11.2a validated scorecard, promotion firewall, and data ownership APIs in a trustworthy local UI
  - **How:** Inject proof_ui.js via PROOF_UI_JS_PLACEHOLDER in index.html using event delegation, escHtml/textContent, fmtNullable, and X-CRSI-Token
- **Trace:** tags: `plan11, proof-ui, offline, governance` · SIM: `SIM-0186` · files: `crsi_kit/ui_assets/proof_ui.js, crsi_kit/ui_assets/index.html, tests/test_plan11_proof_ui_frontend.py`

---

## Conversation 64 (`CONV-0064` · `Learning_RSI` · effort: `medium` · unknown · 2026-12-13 17:54:42)
- **My prompt:**
  > Execute Plan 11 Phase 11.3 Localhost Security and Accessibility Audit across crsi-ui and Proof UI routes and assets
- **What? (Distilled question):** Verify loopback bind, token/cookie/CSRF/CSP/export headers, and static+dynamic WCAG 2.1 AA accessibility
- **Summarized response:**
  - **Insight:** Backend localhost security passed untouched; static+dynamic a11y audit uncovered 4 real defects (missing tabpanel ARIA, unlabeled inputs, missing focus-visible/keyboard tablist nav, and failing WCAG AA contrast on solid and alpha-composited tinted pills)
  - **Important things to know:** SIM-0187 Accepted (5/5 full self-eval score=1.000); fixed index.html and proof_ui.js so all light/dark solid and alpha-composited pill pairs clear >=5.14:1; added tests/test_plan11_security_and_a11y_audit.py and PLAN_05_P11_3_SECURITY_A11Y_AUDIT.md
  - **Pareto 80/20:** 2 UI asset files fixed, 0 backend changes, 26/26 focused security+a11y tests and full 5/5 self-eval green
