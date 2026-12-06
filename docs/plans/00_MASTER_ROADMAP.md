# Learning_RSI (`crsi-kit`) — Master Sequential Execution Roadmap (`v0.8.6` → `v1.0.0`)

> **Execution Discipline:** Execute **one small phase per focused cycle** and **one plan at a time**. Every edit inside `Learning_RSI` MUST follow [AGENTS.md](../../AGENTS.md) (`crsi-status` → `crsi-sim advise` → `crsi-run snapshot`/`worktree` → commit `sim_ledger.json` + `SIM_LEDGER.md` with code). Do **not** skip empirical Go/No-Go gates.

## End Goal

Evolve `crsi-kit` from a verified **reliability & negative-memory harness** (`v0.8.6`, commit `44d52ff`, `SIM-0064`) into a **portable, two-layer human-inspired cognitive memory system** that works both:

1. **Inside engineering projects (Empirical Layer):** Provenance-backed **Conditional Rules** (`crsi_rules.jsonl`) grounded in evaluator-verified `SIM-XXXX` outcomes that measurably improve agents on unfamiliar, held-out tasks.
2. **Across everyday chats, curiosity, & research (Generalized Gist Layer):** Compressed, de-contextualized **Memory Gists** (`$CRSI_HOME/.crsi/gists.jsonl`) — inspired by *Fuzzy-Trace Theory* and *episodic-to-semantic schema consolidation* — that capture abstract takeaways, mental models, and open curiosity threads from any chat window (even outside a git repo) without storing bloated verbatim transcripts or leaking private data.
3. **Across versions, chat windows & IDEs seamlessly (Zero-Loss Upgrades & Zero-Waste Handoff):** Backup-first `crsi-sim upgrade` across `v0.5 → v1.0+`, git-tracked `docs/plans/`, an automatic **Active Plan Pointer** surfaced in `crsi-status`, and conservative **HEAD verification freshness** so fresh chat windows immediately know the exact next phase and skip redundant baseline re-runs.

All while preserving **100% zero-dependency Python 3.11+ stdlib core**, strict privacy (`tests/test_hygiene.py`), calm 2-command daily UX, and honest empirical telemetry.

---

## Sequential Plan Directory (Execute Strictly in Order)

| Order | Status | Plan | Target Version | Focus | Small Phases | Mandatory Gate Before Next Plan |
| :---: | :---: | :--- | :---: | :--- | :---: | :--- |
| **1** | **DONE** | Plan 01 (`44d52ff`, `SIM-0064`) | `v0.8.6` | Pre-eval HMAC-signed `snapshot_initializing.json`, forced-kill recovery, `54/54` readiness sim | 4 (complete) | **PASSED** (`8/8` GitHub Actions CI green on `44d52ff`). |
| **2** | **DONE** | [PLAN_02_HANDOFF_AND_TRANSFER_BENCHMARK.md](PLAN_02_HANDOFF_AND_TRANSFER_BENCHMARK.md) | `v0.8.7` | **2.0A** Zero-Loss Version Upgrade (`crsi-sim upgrade` + [UPGRADE_GUIDE.md](../UPGRADE_GUIDE.md) + `v0.5–v0.8` compat matrix); **2.0B** Git-tracked `docs/plans/`, `crsi-sim plan` & `HEAD` freshness; **2.0C–2.3** Solvable `transfer_engineering_12` + `gist_recall_6` offline suite & honest Condition A vs B baseline | 6 (complete) | **PASSED** (`SIM-0065`..`SIM-0069`, `57/57` readiness sim, Condition A vs B & `gist_recall_6` published in `examples/cognitive_transfer_bench/RESULTS.md`). |
| **3** | **DONE** | [PLAN_03_DUAL_LAYER_COGNITIVE_MEMORY.md](PLAN_03_DUAL_LAYER_COGNITIVE_MEMORY.md) | `v0.9.0` | **3.0** Architecture & Scientific Boundaries spec; **3.1–3.2** Verified Conditional Rules (`crsi_rules.jsonl` + `crsi-sim rule`); **3.3–3.4** **Generalized Chat Gists** (`$CRSI_HOME/.crsi/gists.jsonl` + `crsi-sim gist` + chat-end distillation ritual, works with or without a git repo) | 5 (complete) | **PASSED** (`SIM-0072`..`SIM-0076`, `61/61` readiness sim, strict `SIM-XXXX` provenance & `<=400`-char anti-transcript guards, `v0.8.7 → v0.9.0` zero-loss upgrade verified). |
| **4** | **NEXT** | Plan 04 — Unified Retrieval, Salience/Decay & Empirical Proof | `v0.9.1` | Rebuildable SQLite v3 index over Episodes + Rules + Gists; observable salience (rules) & recurrence/decay (gists); `crsi-status --global` (works outside code repos!); **Condition C vs B vs A** proof + **Gist vs Verbatim** recall eval | 4 (`4.1`–`4.4`) | **Hard Go/No-Go:** Held-out benchmark proves structured rules beat flat SIM (or pinpoints exact retrieval gap) AND compressed gists beat raw verbatim notes on cross-domain recall. |
| **5** | Planned | Plan 05 — Optional Local LLM & Two-Track Consolidation | `v0.9.5` | Loopback OpenAI-compatible HTTP adapter (`llama.cpp` / Ollama / LM Studio); two-track explicit consolidation (`crsi-sim consolidate` for rules + `crsi-sim gist consolidate` to merge recurring gists into broader schemas); model shootout + conditional SQLite-blob embeddings | 4 (`5.0`–`5.3`) | Loopback/ref-guard/no-auto-approve tests green in CI (mocked server); honest shootout table (`Deterministic` vs `0.6B` vs `1.5B–4B` vs `Cloud`). |
| **6** | Planned | Plan 06 — Cross-Harness Portability, Calm Studio & Release | `v1.0.0` | Frozen `--json` contract (`status --global`, `plan`, `upgrade`, `rule`, `gist`, `consolidate`); thin adapters (Antigravity / VS Code / Cursor / OpenCode); authenticated `crsi-ui` Rules + Gists/Curiosities panels; 80% coverage; `v1.0.0` tag | 3 (`6.1`–`6.3`) | Same memory store proven across >=2 harnesses, 68+ readiness checks, 80%+ coverage, 100% honest `RESULTS.md`. |

---

## Core Design & Compatibility Invariants (Every Release Forever)

1. **Strict Epistemic Separation:** Verified Conditional Rules (`crsi_rules.jsonl`) require real `SIM-XXXX` evaluator evidence; Generalized Conversational Gists (`$CRSI_HOME/.crsi/gists.jsonl`) carry explicit `epistemic_status` (`curiosity | hypothesis | grounded_note | reinforced`) and never masquerade as evaluator-verified proof.
2. **Fuzzy-Trace Compression Over Verbatim Hoarding:** Gists discard brittle session details and enforce a short abstract summary (`<= 400` chars), abstract `concept_tags`, optional `open_question`, `revises` (reconsolidation), and `recurrence_count` (use-it-or-decay).
3. **Permanent Zero-Loss Upgrade Contract:** Every future schema release MUST remain strictly additive, preserve unknown fields, protect `AGENTS.md` Learned Rules & `$CRSI_HOME/.crsi/*`, and extend `tests/test_v087_upgrade_compatibility.py` with a prior-version fixture. See [docs/UPGRADE_GUIDE.md](../UPGRADE_GUIDE.md).
4. **Cross-Window Continuity:** Active plans live in git-tracked `docs/plans/` with relative links only; `docs/plans/ACTIVE_PLAN.json` is surfaced automatically by `crsi-status` alongside `HEAD` verification freshness.
5. **Zero-Dep Core & Privacy Gate:** Base `crsi-kit` stays 100% Python 3.11+ stdlib; `tests/test_hygiene.py` remains a hard blocking gate; daily users still only need `crsi-status` + `START_PROMPT.md`.
