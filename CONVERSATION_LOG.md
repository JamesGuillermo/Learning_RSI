# Conversation Log — Learning_RSI

> Human backtracking & learning record (sanitized; never auto-dumped into AI `crsi-status` context).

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
