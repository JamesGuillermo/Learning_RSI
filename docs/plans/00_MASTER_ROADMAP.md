# Learning_RSI (`crsi-kit`) — Master Sequential Execution Roadmap (`v0.8.6` → `v1.0.0`)

> **Execution Discipline:** Execute **one small phase per focused cycle** and **one plan at a time**. Every edit inside `Learning_RSI` MUST follow [AGENTS.md](../../AGENTS.md) (`crsi-status` → `crsi-sim advise` → `crsi-run snapshot`/`worktree` → commit `sim_ledger.json` + `SIM_LEDGER.md` with code). Do **not** skip empirical Go/No-Go gates.

## End Goal

Evolve `crsi-kit` from a verified **reliability & negative-memory harness** (`v0.8.6`, commit `44d52ff`, `SIM-0064`) into a **portable, two-layer human-inspired cognitive memory system** that works both:

1. **Inside engineering projects (Empirical Layer):** Provenance-backed **Conditional Rules** (`crsi_rules.jsonl`) grounded in evaluator-verified `SIM-XXXX` outcomes that measurably improve agents on unfamiliar, held-out tasks.
2. **Across everyday chats, curiosity, & research (Generalized Gist Layer):** Compressed, de-contextualized **Memory Gists** (`$CRSI_HOME/.crsi/gists.jsonl`) — inspired by *Fuzzy-Trace Theory* and *episodic-to-semantic schema consolidation* — that capture abstract takeaways, mental models, and open curiosity threads from any chat window (even outside a git repo) without storing bloated verbatim transcripts or leaking private data.
3. **Across versions, chat windows & IDEs seamlessly (Zero-Loss Upgrades & Zero-Waste Handoff):** Backup-first `crsi-sim upgrade` across `v0.5 → v1.0+`, git-tracked `docs/plans/`, an automatic **Active Plan Pointer** surfaced in `crsi-status`, and conservative **HEAD verification freshness** so fresh chat windows immediately know the exact next phase and skip redundant baseline re-runs.

All while preserving **100% zero-dependency Python 3.11+ stdlib core**, strict privacy (`tests/test_hygiene.py`), calm 2-command daily UX, and honest empirical telemetry.

> **North-Star Alignment Principle:** Every feature, retrieval heuristic, and upcoming plan (`Plan 04` → `Plan 05` → `Plan 06` and beyond) must genuinely contribute to the overall good of the system, its users, and where it is going — aligned with the very first goal of `Learning_RSI`: honest empirical memory that prevents repeated mistakes, carries transferable insights calmly across contexts, respects privacy and strict epistemic boundaries, never games benchmarks (zero Goodharting), and refuses unnecessary complexity or bloat.

---

## Sequential Plan Directory (Execute Strictly in Order)

| Order | Status | Plan | Target Version | Focus | Small Phases | Mandatory Gate Before Next Plan |
| :---: | :---: | :--- | :---: | :--- | :---: | :--- |
| **1** | **DONE** | Plan 01 (`44d52ff`, `SIM-0064`) | `v0.8.6` | Pre-eval HMAC-signed `snapshot_initializing.json`, forced-kill recovery, `54/54` readiness sim | 4 (complete) | **PASSED** (`8/8` GitHub Actions CI green on `44d52ff`). |
| **2** | **DONE** | [PLAN_02_HANDOFF_AND_TRANSFER_BENCHMARK.md](PLAN_02_HANDOFF_AND_TRANSFER_BENCHMARK.md) | `v0.8.7` | **2.0A** Zero-Loss Version Upgrade (`crsi-sim upgrade` + [UPGRADE_GUIDE.md](../UPGRADE_GUIDE.md) + `v0.5–v0.8` compat matrix); **2.0B** Git-tracked `docs/plans/`, `crsi-sim plan` & `HEAD` freshness; **2.0C–2.3** Solvable `transfer_engineering_12` + `gist_recall_6` offline suite & honest Condition A vs B baseline | 6 (complete) | **PASSED** (`SIM-0065`..`SIM-0069`, `57/57` readiness sim, Condition A vs B & `gist_recall_6` published in `examples/cognitive_transfer_bench/RESULTS.md`). |
| **3** | **DONE** | [PLAN_03_DUAL_LAYER_COGNITIVE_MEMORY.md](PLAN_03_DUAL_LAYER_COGNITIVE_MEMORY.md) | `v0.9.0` | **3.0** Architecture & Scientific Boundaries spec; **3.1–3.2** Verified Conditional Rules (`crsi_rules.jsonl` + `crsi-sim rule`); **3.3–3.4** **Generalized Chat Gists** (`$CRSI_HOME/.crsi/gists.jsonl` + `crsi-sim gist` + chat-end distillation ritual, works with or without a git repo); **Pre-Tag Hardening** (privacy redaction, passive `crsi-status`/`advise` recall, `--reuse-verified-head`, 66-gist stress bench, 100% hermetic tests) | 5 + 3 hardening | **PASSED (Automated Agent QA — `record_kind = independent_agent_qa`):** `SIM-0072`..`SIM-0082`, `147/147` unit tests, `61/61` readiness sim, `100%` dogfooding coverage, `0` ruff warnings, `v0.8.7 → v0.9.0` zero-loss upgrade verified. **Human live trials: ⏳ Pending** (strictly separated from agent QA). |
| **4** | **QA GO** | [PLAN_04_UNIFIED_RETRIEVAL_AND_PROOF.md](PLAN_04_UNIFIED_RETRIEVAL_AND_PROOF.md) | `v0.9.1` | Rebuildable SQLite v3 index over Episodes + Rules + Gists; observable salience (rules) & recurrence/decay (gists); `crsi-status --global` (works outside code repos!); **Condition C vs B vs A** proof + **Gist vs Verbatim** recall eval | 4 (`4.1`–`4.4`) | **PASSED Independent Automated Agent QA (`record_kind = independent_agent_qa`: `GO` at `cce9636`, `SIM-0085`..`SIM-0089`):** `170/170` unit tests, `65/65` readiness sim, `0` ruff warnings, `100%` coverage; Distractor-hardened Cond C beats B (`R@3 1.000 vs 0.500–0.667`, `MRR 1.000 vs 0.472–0.625`, `EXC 2/2 vs 0/2`, `0` FP, `<5ms` p95); Compressed Gists crush Raw Verbatim on `clean_6` (`R@3 1.000 vs 0.500`) and `stressed_66` (`R@3 0.667 vs 0.167`, `4.67x` MRR); honest pure-lexical ceiling (`stressed_66 R@3=0.667`) documented to justify Plan 05; `v0.9.0 → v0.9.1` zero-loss upgrade green. **Human live trials: ⏳ Pending.** |
| **5** | Planned | Plan 05 — Optional Local LLM & Two-Track Consolidation | `v0.9.5` | Loopback OpenAI-compatible HTTP adapter (`llama.cpp` / Ollama / LM Studio); two-track explicit consolidation (`crsi-sim consolidate` for rules + `crsi-sim gist consolidate` to merge recurring gists into broader schemas); model shootout + conditional SQLite-blob embeddings | 4 (`5.0`–`5.3`) | Loopback/ref-guard/no-auto-approve tests green in CI (mocked server); honest shootout table (`Deterministic` vs `0.6B` vs `1.5B–4B` vs `Cloud`). |
| **6** | Planned | Plan 06 — Cross-Harness Portability, Calm Studio & Release | `v1.0.0` | Frozen `--json` contract (`status --global`, `plan`, `upgrade`, `rule`, `gist`, `consolidate`); thin adapters (Antigravity / VS Code / Cursor / OpenCode); authenticated `crsi-ui` Rules + Gists/Curiosities panels; 80% coverage; `v1.0.0` tag | 3 (`6.1`–`6.3`) | Same memory store proven across >=2 harnesses, 68+ readiness checks, 80%+ coverage, 100% honest `RESULTS.md`. |

---

## `v0.9.0` Independent Automated Agent QA & Pre-Tag Hardening Record

> [!IMPORTANT]
> **Provenance & Record Separation (`record_kind = independent_agent_qa`):** Every test result below was executed **solely by an automated independent AI agent** (Gemini 4 Neon on Windows 11 / Python 3.13.5, inside isolated `CRSI_HOME` and `CRSI_CONTROLLER_DIR` sandboxes). **Human-run live trials for `v0.9.0` remain ⏳ PENDING** and will be recorded separately so automated QA never masquerades as human field validation.

### Initial Agent QA Audit (`e2b7ede` → `NO-GO`) & Remediation (`c40f2b6`..`094a7cc` → `STRONG GO`)
- **Automated Verification Suites (`T1`–`T8`):** `147/147` unit tests (`unittest discover -s tests`, `0` stdout noise), `61/61` readiness simulation checks (`score = 1.000`, live `crsi-status` `625 ms` vs `< 2000 ms` budget), `5/5` A/B mechanism checks, `6/6` harness checks, `0` `ruff` warnings across `crsi_kit/`, `eval_suite/`, `tests/`, and `examples/`, and `100.0%` dogfooding coverage (`45/45` commits).
- **Insight 1 — Same-Model Author Blind Spot Caught & Guarded (`SIM-0077`, `SIM-0082`):** Initial adversarial testing (`T3(e)`) caught two real privacy gaps missed by author-written tests: `sanitize_text()` only scrubbed `docs.google.com` (leaving `drive.google.com`, `sheets.google.com`, and `slides.google.com` unredacted) and truncated Windows home-path redaction at whitespace (leaking trailing username tokens on spaced Windows profiles). Both are now fixed in `crsi_kit/sim_store.py`, aligned in `tests/test_hygiene.py`, permanently codified in `tests/test_v090_adversarial_qa.py`, and documented as a Pre-Tag Independent QA Gate in [CONTRIBUTING.md](../../CONTRIBUTING.md).
- **Insight 2 — 100% Hermetic Test & Host Isolation (`SIM-0077`, `SIM-0082`):** Initial auditing caught `examples/readiness_sim/run_readiness_sim.py` leaking 3 orphaned session folders into host `~/.crsi/sessions/` and legacy unit tests bumping host `~/.crsi/lessons.jsonl` `mtime`. Isolating `CRSI_HOME` and `CRSI_CONTROLLER_DIR` across `run_readiness_sim.py` and all 17 legacy test files (`tests/_test_isolation.py`) verified exact sub-microsecond `UNCHANGED = True` on host `~/.crsi/lessons.jsonl` and `0` host session directories after full runs.
- **Insight 3 — Closing the UX Complexity Cliff & Store Drift (`SIM-0077`, `SIM-0081`):** Layer A (`crsi_rules.jsonl` + global rules) and Layer B (`$CRSI_HOME/.crsi/gists.jsonl`) are now passively bridged into `crsi-status` (active verified rules + clearly separated `[Exploratory — Unverified]` gists under `--context-budget`) and `crsi-sim advise` (matched active rules with zero risk-score perturbation), alongside automatic global rule retraction on local `contest`/`supersede`/`archive`, relative-only local `path_patterns`, loopback `--reference-url` rejection, auditable `evidence_drift` warnings in `crsi-sim rule validate`, and accurate `.gitignore` upgrade receipts.
- **Insight 4 — `23x` Faster Safe Dogfooding + Idempotent Ledger Fix (`SIM-0080`, resolving `SIM-0078`/`SIM-0079`):** Added fail-closed `crsi-run worktree start --reuse-verified-head` (reusing verified clean `HEAD` baseline only when the tree is clean, `HEAD` matches the latest full-verified `Accepted` SIM entry, `eval_cmd` matches canonical config, and fresh Tier-1 pre-flight passes; candidate always runs full fresh eval) and fixed an `init_ledger()` bug that rewrote `updated_at` across wall-clock second boundaries. Live dogfooding cut worktree startup from `~180 s` to `~5–7.6 s`.
- **Insight 5 — Honest, Non-Saturated Pre-Plan-04 Recall Baseline (`examples/cognitive_transfer_bench/eval_gist_recall.py`):**

  | Benchmark Arm | Total Gists | Recall@1 | Recall@3 | Recall@5 | MRR | p95 Latency |
  | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
  | `clean_6` (`gist_recall_6.json`) | 6 | `0.667` | `1.000` (`6/6`) | `1.000` (`6/6`) | `0.8056` | `1.51 ms` |
  | `stressed_66` (`gist_recall_6` + 60 distractors) | 66 | `0.500` | **`0.667` (`4/6`)** | **`0.667` (`4/6`)** | **`0.5833`** | `5.31 ms` |

  Under 60 realistic multi-domain distractors, `GIST-EVAL-03` (delayed feedback → big refactors) and `GIST-EVAL-04` (sunk cost → adding local LLM complexity onto an unproven baseline) drop out of top-5 (`rank = None`) as lexical distractors (`local_llm_inference`, `cli_json`) outrank them. This prevents premature celebration on the 6-item sanity check and sets a clear, Goodhart-resistant stdlib baseline for Plan 04 (`v0.9.1`) and Plan 05 (`v0.9.5`) to beat.
- **Human Trial Status:** ⏳ **Pending** — human-run cross-session engineering transfer trials and everyday chat distillation trials are still to be completed and recorded independently.

---

## `v0.9.1` Independent Automated Agent QA & Gate 4 Empirical Record

> [!IMPORTANT]
> **Provenance & Record Separation (`record_kind = independent_agent_qa`):** Executed solely by an independent automated AI QA auditor in isolated `CRSI_HOME` and `CRSI_CONTROLLER_DIR` sandboxes. **Human-run live trials (`record_kind = human_trial`) remain ⏳ PENDING** and strictly separate.

### Initial Agent QA Audit (`61b7786` → `NO-GO`) & Remediation (`cce9636` / `SIM-0089` → `GO`)
- **Automated Suites Verified at `cce9636`:** `170/170` unit tests (`0` stray stdout), `65/65` readiness sim (`score = 1.000`, live `crsi-status` `510 ms`), `5/5` A/B mechanism checks, `6/6` harness eval checks, `0` `ruff` warnings across `crsi_kit/`, `eval_suite/`, `tests/`, and `examples/`, `100.0%` dogfooding coverage (`52/52` commits), and `UNCHANGED = True` host `~/.crsi/` zero-touch audit (`0` host session dirs).
- **2 P1 Privacy Gaps Caught & Permanently Closed (`SIM-0089`):** Scheme-less Google Drive/Docs/Sheets/Slides URLs (without `https://`) and secrets/emails/paths passed inside `concept_tags`/`stack_tags` bypassed `sanitize_text()`. Both are now redacted in `crsi_kit/sim_store.py`, aligned in `tests/test_hygiene.py`, and permanently regression-tested in `tests/test_v091_proof_and_release.py` (`100%` redacted on break-test).
- **3 P2 Cleanliness Fixes Closed (`SIM-0089`):** Punctuation/stopword-only queries now return `0` gists in `crsi-status --global --query` (while empty `""` still browses); `migrate_ledger()` is now byte-for-byte idempotent on already-`v1.2` ledgers across wall-clock seconds; and `eval_condition_c_vs_b.py` / `tests/test_v091_proof_and_release.py` are `100%` hermetic (`0` files in canary `CRSI_HOME`).
- **Empirical Proofs (`examples/cognitive_transfer_bench/RESULTS.md`):** Distractor-hardened Condition C beats Condition B (`+0.333`–`+0.500` R@3, `+0.375`–`+0.528` MRR, `2/2` vs `0/2` exception surfacing, `0/4` FP, `< 8 ms` p95, `0` leaked held-out tokens); Compressed Gists crush Raw Verbatim on both `clean_6` (`R@3 1.000 vs 0.500`) and `stressed_66` (`R@3 0.667 vs 0.167`, `4.67×` MRR, `45%` shorter summaries); honest pure-lexical ceiling on `stressed_66` (`GIST-EVAL-03`/`GIST-EVAL-04`) transparently motivates Plan `05` (`v0.9.5`).

---

## Core Design & Compatibility Invariants (Every Release Forever)

1. **Strict Epistemic Separation:** Verified Conditional Rules (`crsi_rules.jsonl`) require real `SIM-XXXX` evaluator evidence; Generalized Conversational Gists (`$CRSI_HOME/.crsi/gists.jsonl`) carry explicit `epistemic_status` (`curiosity | hypothesis | grounded_note | reinforced`) and never masquerade as evaluator-verified proof.
2. **Fuzzy-Trace Compression Over Verbatim Hoarding:** Gists discard brittle session details and enforce a short abstract summary (`<= 400` chars), abstract `concept_tags`, optional `open_question`, `revises` (reconsolidation), and `recurrence_count` (use-it-or-decay).
3. **Permanent Zero-Loss Upgrade Contract:** Every future schema release MUST remain strictly additive, preserve unknown fields, protect `AGENTS.md` Learned Rules & `$CRSI_HOME/.crsi/*`, and extend `tests/test_v087_upgrade_compatibility.py` with a prior-version fixture. See [docs/UPGRADE_GUIDE.md](../UPGRADE_GUIDE.md).
4. **Cross-Window Continuity:** Active plans live in git-tracked `docs/plans/` with relative links only; `docs/plans/ACTIVE_PLAN.json` is surfaced automatically by `crsi-status` alongside `HEAD` verification freshness.
5. **Zero-Dep Core & Privacy Gate:** Base `crsi-kit` stays 100% Python 3.11+ stdlib; `tests/test_hygiene.py` remains a hard blocking gate; daily users still only need `crsi-status` + `START_PROMPT.md`.
