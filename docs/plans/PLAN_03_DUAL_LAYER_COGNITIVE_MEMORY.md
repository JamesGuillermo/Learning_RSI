# Plan 03 — Dual-Layer Cognitive Memory Core (`v0.9.0`)

- **Prerequisite:** Plan 02 (`v0.8.7`, commit `a176491`, `SIM-0065`..`SIM-0069`) passed Gate 2 (`57/57` readiness sim, `118/118` unit tests, `8/8` CI green, Condition A vs B & `gist_recall_6` baseline published in [examples/cognitive_transfer_bench/RESULTS.md](../../examples/cognitive_transfer_bench/RESULTS.md)).
- **Master Roadmap:** [00_MASTER_ROADMAP.md](00_MASTER_ROADMAP.md)
- **Empirical Evidence Motivating Plan 03 (From Plan 02 Baseline):**
  1. **Flat SIM + BM25 lexical ceiling:** On paraphrased held-out queries (`transfer_engineering_12`), flat SIM achieved only **`2/6` (`0.333`) Recall@3 (`MRR = 0.250`)**, missing `XFER-02/03/04` and `EXC-02` completely because filenames/identifiers did not overlap, and lacked any structured `exceptions` clause on `EXC-01`.
  2. **Compressed generalized gists beat raw transcripts:** On `gist_recall_6.json`, compressed concept-tagged gists achieved **`5/6` (`0.833`) Recall@3 (`MRR = 0.750`)** vs raw chat excerpts **`4/6` (`0.667`) Recall@3 (`MRR = 0.389`)** — nearly 2× higher MRR.
- **Core Architectural Stance (Strict Epistemic Separation + Zero Bloat):**
  - **Layer A — Verified Conditional Rules (`crsi_rules.jsonl`):** Project/engineering guardrails strictly backed by real `SIM-XXXX` evaluator evidence, explicit `exceptions`, `concept_tags`, a single lifecycle state machine (`candidate → active → contested → superseded / archived`), and observable evidence counts (never arbitrary LLM salience floats).
  - **Layer B — Generalized Conversational Gists (`$CRSI_HOME/.crsi/gists.jsonl`):** User-wide personal memory for everyday chats, curiosity, research, mental models, and preferences — works **with OR without a Git repo**. Enforces Fuzzy-Trace compression (`summary <= 400` chars, forbidding raw transcript dumps), honest `epistemic_status` (`curiosity | hypothesis | grounded_note | reinforced`, never masquerading as evaluator proof), `revises` links (reconsolidation), `recurrence_count` (strengthening/decay), and `sanitize_text()` privacy scrubbing.
  - **Zero new core dependencies** (pure Python 3.11+ stdlib) and **zero loss on upgrade** (extends `tests/test_v087_upgrade_compatibility.py` with a `v0.8.7 → v0.9.0` fixture).

---

## Phase 3.0 — Concise Architecture & Scientific Boundaries Spec (Small First Step)

**Target File:** `docs/COGNITIVE_MEMORY_ARCHITECTURE.md` (new, routed via `crsi-run worktree`).

**Required Sections (Engineering-First, Zero Hype):**
1. **Three-Store Relationship:**
   - `sim_ledger.json` — immutable authoritative episodic journal (engineering runs).
   - `crsi_rules.jsonl` — append-only event-sourced conditional rules journal backed by `SIM-XXXX` provenance (tracked in Git; optional sanitized global export to `$CRSI_HOME/.crsi/global_rules.jsonl`).
   - `$CRSI_HOME/.crsi/gists.jsonl` — append-only event-sourced generalized personal/conversational gists (user-wide outside Git, strictly isolated by `CRSI_HOME`).
   - `.crsi_index.sqlite` — disposable rebuildable search cache (extended to schema v3 in Plan 04).
2. **Exact Conditional Rule Record Schema (`v1`):**
   - `event_type`, `event_id`, `rule_id` (`RULE-0001` or multi-device ID), `schema_version: 1`
   - `when`, `action_do`, `action_avoid`, `because`, `exceptions: list[str]`
   - `scope: {stack_tags, concept_tags, path_patterns}`
   - `source_refs: list[str]` (verified against `sim_ledger.json`), single `status` (`candidate | active | contested | superseded | archived`), `supersedes: str | None`
   - `evidence: {supporting_refs, contradicting_refs, distinct_tasks, blocking_severity, max_negative_delta}` (derived deterministically from `sim_ledger.json` — never manually faked!)
   - `proposed_by`, `created_at`, `reviewed_at`, `review_note`
3. **Exact Generalized Gist Record Schema (`v1`):**
   - `event_type` (`gist_added | gist_revised | gist_reinforced | gist_archived`), `event_id`, `gist_id` (`GIST-0001` or multi-device ID), `schema_version: 1`
   - `kind`: `mental_model | curiosity | research_note | preference | principle`
   - `summary`: compressed, de-contextualized takeaway (**hard cap `<= 400` chars**, stripped of private paths/emails/secrets via `sanitize_text()`)
   - `concept_tags`: abstract cross-domain bridge tags (`list[str]`, normalized lowercase)
   - `open_question`: optional unresolved curiosity thread (`<= 240` chars)
   - `epistemic_status`: `curiosity | hypothesis | grounded_note | reinforced` (explicitly separate from evaluator-verified rules!)
   - `revises`: optional prior `GIST-XXXX` (models reconsolidation without erasing history)
   - `recurrence_count`: integer >= 1 (observable use-it-or-decay signal)
   - `last_recalled_at`, `created_at`, `status` (`active | revised | archived`), `source_mode` (`chat_distill | manual | research`), optional public `reference_url` (never personal Drive IDs!)
4. **Scientific Boundaries & Privacy/Upgrade Contract:**
   - Clearly separates cognitive psychology concepts (*Fuzzy-Trace Theory*, *systems consolidation*, *schema abstraction*, *reconsolidation*) from engineering analogies; disclaims literal brain/emotion claims.
   - Enforces `CRSI_HOME` isolation, `sanitize_text()`, `tests/test_hygiene.py`, and additive zero-loss upgrades ([docs/UPGRADE_GUIDE.md](../UPGRADE_GUIDE.md)).

**Stop & Review Criterion:** Review `docs/COGNITIVE_MEMORY_ARCHITECTURE.md` before writing code in Phase `3.1`.

---

## Phase 3.1 — Append-Only Conditional Rule Store & Validator (`crsi_kit/rule_store.py`)

**Target Files:** `crsi_kit/rule_store.py` (new), `.gitignore` (ignore `.crsi_rules.lock` while allowing `crsi_rules.jsonl` to be git-tracked), `tests/test_hygiene.py` (ignore `.crsi_rules.lock`; ensure tracked `crsi_rules.jsonl` is privacy-scanned!).

**Exact Implementation Tasks:**
1. Inspect exact signatures in `crsi_kit/sim_store.py` first (`SIM-0023` — reuse `file_lock`, `atomic_write_text`, `resolve_home_dir`, `sanitize_text`, `load_ledger`, `_normalize_tags`, `generate_multidevice_id`).
2. Implement append-only event-sourced JSONL storage (`crsi_rules.jsonl` + `.crsi_rules.lock`, plus optional `$CRSI_HOME/.crsi/global_rules.jsonl` + `.crsi_global_rules.lock`):
   - Events: `rule_proposed`, `rule_approved`, `rule_evidence_added`, `rule_contested`, `rule_superseded`, `rule_archived`.
   - Deterministic materializer `load_rules(project_dir, *, include_history=False) -> list[dict]`.
3. Implement strict deterministic validator `validate_rule_journal(project_dir)`:
   - Fails closed on malformed/truncated JSONL lines (reports exact line number).
   - Verifies every `source_ref` / `supporting_ref` / `contradicting_ref` exists in `sim_ledger.json` (rejects fabricated IDs!).
   - Enforces legal state transitions (cannot approve with zero verified `source_refs`; cannot supersede nonexistent `rule_id`; rejects superseding cycles).
   - Derives observable `evidence` metrics (`blocking_severity`, `max_negative_delta`, `distinct_tasks`) directly from referenced `sim_ledger.json` entries.
   - Rejects duplicate identical proposals idempotently.
4. Implement sanitized export/import (`promote_rule_to_global`, `load_global_rules`) requiring `status == "active"` and full `sanitize_text()` scrubbing.

---

## Phase 3.2 — `crsi-sim rule` CLI & Rule Store Regression Tests

**Target Files:** `crsi_kit/sim_store.py` (wire `rule` subparser cleanly into `crsi-sim`), `tests/test_v090_rule_store.py` (new).

**Subcommands (all support `--json`):**
```bash
crsi-sim rule propose --when "..." --do "..." --avoid "..." --because "..." --exception "..." --source-ref SIM-0018 --concept-tags file_locking ntfs_retry --stack-tags python windows --json
crsi-sim rule list [--status active|candidate|contested|superseded|archived|all] [--json]
crsi-sim rule show RULE-0001 [--history] [--json]
crsi-sim rule approve RULE-0001 --note "Verified across 2 tasks" [--promote-global] [--json]
crsi-sim rule contest RULE-0001 --source-ref SIM-0045 --note "Failed countercondition" [--json]
crsi-sim rule supersede RULE-0001 --by RULE-0002 --note "Refined scope" [--json]
crsi-sim rule archive RULE-0001 --note "Deprecated" [--json]
crsi-sim rule validate [--json]
```

**Mandatory Tests (`tests/test_v090_rule_store.py`):**
- Round-trip event replay, invented `SIM-XXXX` rejection, automatic observable evidence derivation, full lifecycle transitions (`candidate -> active -> contested -> superseded`, `archived`), cycle rejection, corrupt JSONL line detection, `CRSI_HOME` global-rule isolation & privacy scrubbing, Windows multi-thread lock stress test, and CLI `--json` contract tests.

---

## Phase 3.3 — Generalized Conversational Gist Store (`crsi_kit/gist_store.py`)

**Target Files:** `crsi_kit/gist_store.py` (new), `tests/test_v090_gist_store.py` (new).

**Goal:** Implement the user-wide, project-independent Fuzzy-Trace memory store (`$CRSI_HOME/.crsi/gists.jsonl` + `.crsi_gists.lock`) that captures compressed takeaways, curiosities, mental models, and research notes from ANY chat window — even outside a Git repository!

**Exact Implementation Tasks:**
1. Append-only event-sourced JSONL storage under `resolve_home_dir(home_dir) / ".crsi" / "gists.jsonl"` (protected by `file_lock` with Windows `DELETE_PENDING` retry) + optional project-local companion if explicitly requested.
2. **Hard Anti-Transcript Compression & Privacy Guards:**
   - Reject empty `summary` OR `summary` exceeding `400` characters (enforces abstract compression over raw transcript dumps!).
   - Automatically scrub `summary`, `open_question`, and `notes` via `sanitize_text()` (blocks personal paths, emails, Drive URLs, API keys).
   - Reject private Drive URLs or local paths in `reference_url`.
3. **Human-Like Lifecycle Operations:**
   - `add_gist(...)` — creates `GIST-XXXX` (or multi-device ID) with `kind`, `summary`, `concept_tags`, `open_question`, `epistemic_status`, `source_mode`, `recurrence_count=1`; detects near-duplicate gists and suggests `revise` / `reinforce` instead of spamming duplicates.
   - `revise_gist(gist_id, ...)` — **reconsolidation**: creates a refined successor (`revises: gist_id`) or updates the generalized summary while marking the older trace `status: "revised"` and preserving full audit history (rejects revision cycles!).
   - `reinforce_gist(gist_id, note="")` — increments `recurrence_count` and updates `last_recalled_at` (strengthens repeatedly useful themes; upgrades `curiosity`/`hypothesis` → `reinforced` optionally when explicitly requested).
   - `archive_gist(gist_id, note="")` — retires stale gists cleanly without erasing history.
   - `recall_gists(query, *, kind=None, epistemic_status=None, limit=5, home_dir=None)` — fast zero-dep concept-tag + keyword + recurrence/recency recall (later indexed in SQLite v3 in Plan 04!).
   - `validate_gist_journal(home_dir=None)` — fails closed on malformed JSONL lines or broken `revises` references.

**Mandatory Tests (`tests/test_v090_gist_store.py`):**
- Works cleanly with **zero git repo / zero `sim_ledger.json`** (pure global `$CRSI_HOME` mode!).
- Hard rejects >400 char verbatim transcript dumps and scrubs personal paths/emails/secrets.
- Reconsolidation (`revise_gist`) preserves full history, marks prior trace `revised`, and blocks cycles.
- Strengthening (`reinforce_gist`) increments `recurrence_count` and boosts recall ranking cleanly.
- Runs an offline sanity check against `examples/cognitive_transfer_bench/gist_recall_6.json` confirming `Recall@3 >= 0.80` (`>= 5/6`)!
- Windows multi-thread lock stress test & corrupt JSONL detection.

---

## Phase 3.4 — `crsi-sim gist` CLI, Chat-End Distillation Ritual, Upgrade Compat & `v0.9.0` Release

**Target Files:** `crsi_kit/sim_store.py` (wire `gist` subparser cleanly into `crsi-sim`), `crsi_kit/upgrader.py` (verify `crsi_rules.jsonl` & `~/.crsi/gists.jsonl` counts in upgrade receipt), `crsi_kit/setup_wizard.py` & `START_PROMPT.md` (add lightweight optional **Chat-End Gist Distillation** prompt!), `tests/test_v087_upgrade_compatibility.py` (append `v0.8.7 → v0.9.0` zero-loss upgrade fixture), `examples/readiness_sim/run_readiness_sim.py` (`57 -> 61` checks), `crsi_kit/__init__.py`, `pyproject.toml`, `README.md`, `STEP_BY_STEP_PLAYBOOK.md`, `docs/plans/ACTIVE_PLAN.json`.

**Subcommands (all work anywhere, even without `sim_ledger.json`!, and support `--json`):**
```bash
crsi-sim gist add --kind mental_model --summary "..." --concepts schema_abstraction memory_compression [--open-question "..."] [--epistemic grounded_note] [--json]
crsi-sim gist recall "<question or topic>" [--kind ...] [--limit 5] [--json]
crsi-sim gist revise GIST-0001 --summary "..." --concepts ... [--note "Refined after research"] [--json]
crsi-sim gist reinforce GIST-0001 [--note "Useful in new project"] [--json]
crsi-sim gist list [--kind ...] [--status active|revised|archived|all] [--json]
crsi-sim gist show GIST-0001 [--history] [--json]
crsi-sim gist archive GIST-0001 [--note "..."] [--json]
crsi-sim gist validate [--json]
```

**Readiness Sim Expansion (`57 -> 61` checks):**
- (58) Rule proposal, invalid `SIM-XXXX` ref rejection, and approval/superseding history.
- (59) `CRSI_HOME` global-rule isolation & privacy redaction.
- (60) Project-independent Generalized Gist add/revise/reinforce/recall + >400-char anti-transcript guard.
- (61) `v0.8.7 → v0.9.0` zero-loss upgrade preserving ledger, Learned Rules, rules, and gists.

**Verification Commands:**
```powershell
python eval_suite/eval.py
ruff check crsi_kit eval_suite tests examples/cognitive_transfer_bench
python -m unittest discover -s tests
crsi-sim log-check --coverage
crsi-status
```

---

## Gate 3 → Plan 04 Checklist

- [x] `docs/COGNITIVE_MEMORY_ARCHITECTURE.md` reviewed and matches implemented `rule_store.py` & `gist_store.py`.
- [x] `crsi-sim rule validate` and `crsi-sim gist validate` pass; fabricated `SIM-XXXX` refs, >400-char raw dumps, and corrupt JSONL lines fail closed.
- [x] `crsi-sim gist` works cleanly even outside any Git repo / project directory (`CRSI_HOME`-isolated).
- [x] `v0.8.7 → v0.9.0` zero-loss upgrade test passes with 0 lost entries, Learned Rules, rules, or gists.
- [x] `61/61` readiness sim + `ruff` + Windows/Linux CI (`8/8`) green *(local 61/61 + ruff verified; push to confirm 8/8 GitHub Actions CI)*.
