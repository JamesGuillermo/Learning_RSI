# Dual-Layer Cognitive Memory Architecture (`v0.9.0+`)

> **Design Stance:** Engineering-first, zero hype, strict epistemic separation, zero new core dependencies (Python 3.11+ stdlib only), and additive zero-loss upgrades.

This specification defines the storage model, `v1` event-sourced schemas, validation invariants, scientific boundaries, privacy/upgrade contracts, and the ratified **CoALA 4x3 Data Authority Table** (§5, aligned with [ADR 0002](adr/0002-memory-authority.md)) for `crsi-kit`'s cognitive memory architecture planned in [PLAN_03_DUAL_LAYER_COGNITIVE_MEMORY.md](plans/PLAN_03_DUAL_LAYER_COGNITIVE_MEMORY.md), [PLAN_05_LCOS_MASTER_BACKLOG.md](plans/PLAN_05_LCOS_MASTER_BACKLOG.md), and [00_MASTER_ROADMAP.md](plans/00_MASTER_ROADMAP.md).

### Empirical Motivation (From Plan 02 Baseline)

Offline diagnostics in [examples/cognitive_transfer_bench/RESULTS.md](../examples/cognitive_transfer_bench/RESULTS.md) established two concrete engineering gaps that motivate splitting memory into **Verified Conditional Rules** and **Generalized Conversational Gists**:

1. **Flat SIM + BM25 lexical ceiling:** On paraphrased, domain-shifted held-out tasks (`transfer_engineering_12`), flat episodic SIM retrieval reached only **`2/6` (`0.333`) Recall@3 (`MRR = 0.250`)** because target filenames and identifiers did not overlap, and flat episodes lacked structured `exceptions` clauses to prevent over-application (`EXC-01`, `EXC-02`).
2. **Compressed gists outperform raw chat excerpts:** On cross-domain recall (`gist_recall_6.json`), short concept-tagged gists achieved **`5/6` (`0.833`) Recall@3 (`MRR = 0.750`)** compared to raw excerpts at **`4/6` (`0.667`) Recall@3 (`MRR = 0.389`)** — nearly 2× higher MRR.

---

## 1. Three-Store Relationship & Disposable Index

`crsi-kit` separates **authoritative permanent stores** (JSON / append-only JSONL) from **disposable local caches** (SQLite). Every permanent store is plain text, inspectable, lock-protected, and backward-compatible across upgrades.

| Store / Artifact | Location | Git-Tracked? | Lockfile (Gitignored) | Role & Epistemic Authority |
| :--- | :--- | :---: | :--- | :--- |
| **Episodic Journal** (`sim_ledger.json` + `SIM_LEDGER.md`) | Project root | **Yes** | `.crsi_ledger.lock` | **Authoritative empirical record** (`schema_version: "1.2"`). Immutable log of CRSI runs, scores, verdicts, and blocking failures. |
| **Layer A — Project Conditional Rules** (`crsi_rules.jsonl`) | Project root | **Yes** | `.crsi_rules.lock` | **Evaluator-backed engineering guardrails** (`schema_version: 1`). Append-only event-sourced rules strictly grounded in real `SIM-XXXX` entries. |
| **Layer A — Sanitized Global Rules** (`global_rules.jsonl`) | `$CRSI_HOME/.crsi/global_rules.jsonl` | **No** (user home) | `.crsi_global_rules.lock` | Optional cross-project export of `active` project rules after `sanitize_text()` scrubbing. Coexists additively with `$CRSI_HOME/.crsi/lessons.jsonl`. |
| **Layer B — Generalized Chat Gists** (`gists.jsonl`) | `$CRSI_HOME/.crsi/gists.jsonl` | **No** (user home) | `.crsi_gists.lock` | **User-wide personal/conversational memory** (`schema_version: 1`). Compressed mental models, curiosities, preferences, and research takeaways. Works **with or without a Git repository or `sim_ledger.json`**. |
| **Disposable Search Cache** (`.crsi_index.sqlite`) | Project root | **No** (gitignored) | `.crsi_index.lock` | Rebuildable local SQLite FTS5 index (currently `INDEX_SCHEMA_VERSION = "2"` over `sim_ledger.json` + `lessons.jsonl`; extended to `"3"` in Plan 04 over Episodes + Rules + Gists, with pure-Python Okapi BM25 fallback). |

### Data Flow & Isolation Rules

```text
  [Engineering Runs (crsi-run)]                 [Any Chat / Research / Curiosity]
               |                                                |
               v                                                v
     sim_ledger.json (v1.2)                         $CRSI_HOME/.crsi/gists.jsonl (v1)
     Immutable episodic facts                       Fuzzy-Trace gists (<=400 chars)
               |                                    No Git repo required
               | explicit propose + review                      |
               | (verified SIM-XXXX refs)                       |
               v                                                |
     crsi_rules.jsonl (v1)  --[sanitize active]--> $CRSI_HOME/.crsi/global_rules.jsonl
     Conditional rules + exceptions                             |
               |                                                |
               +-----------------------+------------------------+
                                       |  read-only index build (Plan 04: schema v3)
                                       v
                            .crsi_index.sqlite (disposable cache)
```

- **No cross-contamination of proof:** A gist in `gists.jsonl` can inspire an experiment, but it **never** becomes an `active` rule in `crsi_rules.jsonl` without passing real `crsi-run` evaluation and referencing real `SIM-XXXX` entries in `sim_ledger.json`.
- **Single-writer concurrency:** Every store reuses `file_lock` (exclusive `O_CREAT | O_EXCL`, PID-aware stale-lock recovery, and Windows `PermissionError` / `DELETE_PENDING` retries per `SIM-0018`) and `atomic_write_text` from `crsi_kit/sim_store.py`.
- **Optional project-local gist companion:** `$CRSI_HOME/.crsi/gists.jsonl` is the default user-wide store; an explicit project-local companion path may only be used when requested by the caller and must still apply full `sanitize_text()` scrubbing.

---

## 2. Layer A — Conditional Rule Record Schema (`v1`)

Stored as UTF-8 **append-only JSON Lines** in `crsi_rules.jsonl` (one event object per line). Materialized current rule state is computed deterministically by replaying all events in file order (`load_rules(project_dir, *, include_history=False)`).

### 2.1 Event Types

| `event_type` | Effect on Rule State | Required Transition / Guard |
| :--- | :--- | :--- |
| `rule_proposed` | Creates a new rule record with `status: "candidate"` | Non-empty `when`, `action_do`/`action_avoid`, `because`, and `>= 1` verified `source_refs` in `sim_ledger.json`. Rejects duplicate identical proposals idempotently. |
| `rule_approved` | Sets `status: "active"`, stamps `reviewed_at` & `review_note` | Allowed from `candidate` or `contested`; requires `>= 1` verified `source_refs`. |
| `rule_evidence_added` | Appends verified `supporting_refs` and/or `contradicting_refs` | Target `rule_id` must exist and not be `archived`; every added ref must exist in `sim_ledger.json`. |
| `rule_contested` | Sets `status: "contested"`, appends contradicting `SIM` ref, stamps `reviewed_at` & `review_note` | Allowed from `candidate` or `active`; requires `>= 1` verified contradicting `SIM` ref. |
| `rule_superseded` | Sets target rule `status: "superseded"` and records replacement `rule_id` | Target and replacement `rule_id` must exist; replacement must not form a cycle; stamps `reviewed_at` & `review_note`. |
| `rule_archived` | Sets `status: "archived"`, stamps `reviewed_at` & `review_note` | Allowed from any non-archived state; terminal retirement without erasing prior events. |

### 2.2 Lifecycle State Machine

```text
  candidate ----(approve)----> active ----(contest)----> contested
      |                          |  ^                        |
      |                          |  +-----(re-approve)-------+
      |                          |                           |
      +-----(supersede)----------+-------(supersede)---------+---> superseded
      |                          |                           |
      +-------(archive)----------+--------(archive)----------+---> archived
```

- **Single `status` field:** Rules have exactly one lifecycle enum (`candidate | active | contested | superseded | archived`) — never overlapping boolean flags (`is_active`, `is_deprecated`, etc.).

### 2.3 Canonical Materialized & Event Field Contract (`schema_version: 1`)

| Field | Type | Constraints / Semantics |
| :--- | :--- | :--- |
| `event_type` | `str` | One of the 6 event types in §2.1 (present on every JSONL event line). |
| `event_id` | `str` | Unique event ID (`EVT-0001` or multi-device `EVT-<dev>-<ts36>-<rand4>`). |
| `rule_id` | `str` | Stable rule ID (`RULE-0001` or multi-device `RULE-<dev>-<ts36>-<rand4>` via `CRSI_ID_MODE=multi-device`, mirroring `generate_multidevice_id()`). |
| `schema_version` | `int` | `1` for `v0.9.0`. Additive unknown fields from future versions are preserved on replay. |
| `when` | `str` | Trigger condition describing when the rule applies (abstracted from one-off filenames). |
| `action_do` | `str` | Required positive invariant / recommended behavior. |
| `action_avoid` | `str` | Anti-pattern or failure mode to avoid. |
| `because` | `str` | Concise empirical mechanism explaining why the rule holds. |
| `exceptions` | `list[str]` | Explicit counterconditions where the rule MUST NOT be applied (prevents over-application on carve-outs). |
| `scope` | `object` | `{ "stack_tags": list[str], "concept_tags": list[str], "path_patterns": list[str] }`. `stack_tags` and `concept_tags` are normalized lowercase via `_normalize_tags()`. |
| `source_refs` | `list[str]` | Non-empty deduplicated list of real `SIM` entry IDs verified against `sim_ledger.json`. |
| `status` | `str` | `candidate`, `active`, `contested`, `superseded`, or `archived`. |
| `supersedes` | `str` or `null` | Optional prior `rule_id` replaced by this rule (`null` if original). On a superseded rule, `superseded_by` tracks the replacement ID in materialized output. |
| `evidence` | `object` | **Deterministically derived** from referenced `sim_ledger.json` entries (see §2.4). |
| `proposed_by` | `str` | Sanitized model, user, or tool label that proposed the rule. |
| `created_at` | `str` | ISO-8601 timezone-aware timestamp (`_now_iso()`). |
| `reviewed_at` | `str` or `null` | ISO-8601 timestamp of the most recent review transition (`null` while unreviewed `candidate`). |
| `review_note` | `str` | Sanitized explanation recorded on approval, contest, superseding, or archival (empty string if none). |

### 2.4 Deterministic Evidence Derivation (No Invented Salience Floats)

`evidence` is **computed mechanically from `sim_ledger.json`** during materialization and validation — never manually faked or scored by an arbitrary LLM float:

```json
{
  "supporting_refs": ["SIM-0018"],
  "contradicting_refs": [],
  "distinct_tasks": 1,
  "blocking_severity": 1,
  "max_negative_delta": 0.333333
}
```

- `supporting_refs`: deduplicated verified `SIM` IDs supporting the rule (initialized from `source_refs` plus supporting `rule_evidence_added` refs).
- `contradicting_refs`: deduplicated verified `SIM` IDs contesting the rule (added via `rule_contested` or contradicting `rule_evidence_added`).
- `distinct_tasks`: count of unique non-empty `problem_id` values across the `sim_ledger.json` entries named in `supporting_refs`.
- `blocking_severity`: total count of `blocking_failures` entries recorded across referenced `sim_ledger.json` entries (`0` if none).
- `max_negative_delta`: largest negative `score_delta` drop magnitude observed across referenced `sim_ledger.json` entries, stored as a non-negative float rounded to 6 decimals (`max((abs(d) for d in ref_deltas if d < 0), default=0.0)`).

### 2.5 Fail-Closed Validation & Global Export Invariants

`validate_rule_journal(project_dir)` MUST fail closed on any integrity violation:
1. **Corrupt JSONL:** Any malformed, non-object, or truncated line fails immediately and reports the exact 1-based line number.
2. **No fabricated provenance:** Every ID in `source_refs`, `supporting_refs`, and `contradicting_refs` MUST match an existing `id` in `sim_ledger.json`.
3. **Legal state transitions & acyclicity:** Disallows approving a rule with zero verified `source_refs`, mutating a nonexistent `rule_id`, superseding a nonexistent `rule_id`, or creating a `supersedes` cycle (`A -> B -> A`).
4. **Sanitized global promotion (`promote_rule_to_global`):** Only rules with `status == "active"` may be exported to `$CRSI_HOME/.crsi/global_rules.jsonl`. All free-text fields (`when`, `action_do`, `action_avoid`, `because`, `exceptions`, `review_note`) are scrubbed with `sanitize_text()`, and project-private `path_patterns` are stripped or kept strictly relative.

---

## 3. Layer B — Generalized Gist Record Schema (`v1`)

Stored as UTF-8 **append-only JSON Lines** in `$CRSI_HOME/.crsi/gists.jsonl` (protected by `.crsi_gists.lock`). Designed for everyday chats, curiosity threads, mental models, research takeaways, and preferences — operating cleanly even when invoked outside any Git repository or code project.

### 3.1 Event Types

| `event_type` | Effect on Gist State | Guard / Semantics |
| :--- | :--- | :--- |
| `gist_added` | Creates a new gist (`status: "active"`, `recurrence_count: 1`) | Enforces `1 <= len(summary) <= 400`, `open_question <= 240`, valid enums, `sanitize_text()`, and near-duplicate warning/suggestion to use `revise` or `reinforce`. |
| `gist_revised` | **Reconsolidation:** creates a refined successor (`revises: prior_gist_id`) or revised state and marks prior trace `status: "revised"` | Target `prior_gist_id` must exist; rejects revision cycles (`A -> B -> A`); preserves full immutable event history. |
| `gist_reinforced` | Increments `recurrence_count` by `1` and updates `last_recalled_at` | Target `gist_id` must exist and be `active`; optionally upgrades `epistemic_status` to `reinforced` when explicitly requested. |
| `gist_archived` | Sets `status: "archived"` without deleting history | Target `gist_id` must exist and not already be `archived`. |

### 3.2 Canonical Materialized & Event Field Contract (`schema_version: 1`)

| Field | Type | Constraints / Semantics |
| :--- | :--- | :--- |
| `event_type` | `str` | `gist_added`, `gist_revised`, `gist_reinforced`, or `gist_archived`. |
| `event_id` | `str` | Unique event ID (`EVT-0001` or multi-device `EVT-<dev>-<ts36>-<rand4>`). |
| `gist_id` | `str` | Stable gist ID (`GIST-0001` or multi-device `GIST-<dev>-<ts36>-<rand4>`). |
| `schema_version` | `int` | `1` for `v0.9.0`. Additive unknown fields are preserved on replay. |
| `kind` | `str` | `mental_model`, `curiosity`, `research_note`, `preference`, or `principle`. |
| `summary` | `str` | Compressed, de-contextualized takeaway. **Hard cap: `1 <= len(summary) <= 400` chars** after trimming and `sanitize_text()` scrubbing. Rejects verbatim transcript dumps. |
| `concept_tags` | `list[str]` | Normalized lowercase abstract cross-domain bridge tags (via `_normalize_tags()`). |
| `open_question` | `str` or `null` | Optional unresolved curiosity thread. **Hard cap: `<= 240` chars**, scrubbed with `sanitize_text()`. |
| `epistemic_status` | `str` | `curiosity`, `hypothesis`, `grounded_note`, or `reinforced`. Explicitly distinct from evaluator-verified rules (never masquerades as `SIM-XXXX` proof). |
| `revises` | `str` or `null` | Optional prior `gist_id` superseded by this reconsolidated gist (`null` if initial). |
| `recurrence_count` | `int` | Integer `>= 1`. Observable strengthening signal incremented solely by `gist_reinforced` events. |
| `last_recalled_at` | `str` | ISO-8601 timestamp initialized to `created_at` and updated on `gist_reinforced`. |
| `created_at` | `str` | ISO-8601 timezone-aware timestamp (`_now_iso()`). |
| `status` | `str` | `active`, `revised`, or `archived`. |
| `source_mode` | `str` | `chat_distill`, `manual`, or `research`. |
| `reference_url` | `str` or `null` | Optional public `http://` or `https://` URL only. Rejects `docs.google.com` / Drive links, local filesystem paths, and non-HTTP schemes. |

### 3.3 Anti-Transcript, Privacy & Validation Guards

`validate_gist_journal(home_dir=None)` and write APIs enforce:
1. **Hard compression ceiling:** Empty `summary` or `len(summary) > 400` chars is **rejected** (never silently truncated to disguise a raw chat dump). `open_question > 240` chars is likewise rejected.
2. **Mandatory privacy scrubbing:** `summary`, `open_question`, `note`, AND tag values (`concept_tags`, `stack_tags`) pass through `sanitize_text()`, which redacts emails, spaced Windows/POSIX home paths, Google Drive/Docs/Sheets/Slides URLs (with or without `https://`), and common API token prefixes (`AIza*`, `ghp_*`, `sk-*`).
3. **Public URL validation:** `reference_url` must be `None` or a public `http://`/`https://` URL and must not point to private Drive documents or local paths.
4. **Fail-closed replay & acyclicity:** Malformed JSONL lines report exact 1-based line numbers; broken `revises` pointers and revision cycles are rejected.
5. **Unified zero-dep retrieval (`v0.9.1` Schema `v3`):** Both `recall_gists()` and the rebuildable `.crsi_index.sqlite` Schema `v3` index (`search_unified_memories()`, with pure-Python Okapi BM25 fallback) score normalized `concept_tags`, summary/question stems, deterministic rule `salience`, query-triggered `matched_exceptions`, and injectable-clock gist recurrence/half-life decay while enforcing strict epistemic table & bucket separation across `crsi-status`, `crsi-status --global`, and `crsi-sim advise`.

---

## 4. Scientific Boundaries & Privacy / Upgrade Contract

### 4.1 Cognitive Inspiration vs. Engineering Mechanism (No Hype)

Cognitive psychology supplies **structural design analogies**, not claims about biological fidelity:

| Cognitive Concept | Bounded Engineering Mechanism in `crsi-kit` | What We Explicitly Do **NOT** Claim |
| :--- | :--- | :--- |
| **Fuzzy-Trace Theory** (gist vs. verbatim memory) | Hard `<= 400`-char compressed `summary` + abstract `concept_tags` in `gists.jsonl`, rejecting verbatim chat hoarding. | Not a cognitive model of human dual-trace neural encoding. |
| **Systems Consolidation** (episodic -> semantic) | Explicit, human-reviewed promotion from episodic `sim_ledger.json` entries into `crsi_rules.jsonl` with verified `SIM-XXXX` provenance. | Not autonomous sleep-like replay or self-modifying weights. |
| **Schema Abstraction** | Domain-independent `concept_tags` paired with explicit `exceptions` clauses so rules transfer across unfamiliar codebases without over-applying. | Not general symbolic reasoning or guaranteed zero-shot transfer. |
| **Reconsolidation & Use-It-or-Decay** | Append-only `revises` links (updating understanding while keeping history) and observable `recurrence_count` + `last_recalled_at`. | No simulated emotions, neurochemistry, consciousness, or arbitrary LLM salience floats. |

### 4.2 Epistemic Separation Summary

| Dimension | Layer A — Conditional Rules (`crsi_rules.jsonl`) | Layer B — Generalized Gists (`$CRSI_HOME/.crsi/gists.jsonl`) |
| :--- | :--- | :--- |
| **Evidence basis** | Mandatory `SIM-XXXX` entries in `sim_ledger.json` | Conversational synthesis, reading, or personal reflection |
| **Verification bar** | Empirical evaluator outcome + explicit review (`active`) | Honest `epistemic_status` (`curiosity` .. `reinforced`) |
| **Scope** | Engineering repository (+ optional sanitized global export) | User-wide across any chat, with or without a Git repo |
| **Failure protection** | Structured `exceptions` + `contested` / `superseded` states | Hard `<= 400`-char cap + `revises` reconsolidation + `archived` |

### 4.3 Privacy, Isolation & Zero-Dependency Invariants

1. **`CRSI_HOME` isolation:** `resolve_home_dir(home_dir)` enforces `explicit home_dir > $CRSI_HOME > Path.home()`. Automated tests, transfer benchmarks, and CI runs set isolated `CRSI_HOME` directories so host `~/.crsi/` state is never read or polluted.
2. **Hygiene gate (`tests/test_hygiene.py`):** Remains a hard `blocking_failures` gate in `eval_suite/eval.py`:
   - `.crsi_rules.lock` is gitignored and added to `IGNORED_ROOT_FILES` as a transient lockfile.
   - Tracked `crsi_rules.jsonl` **remains scanned** by `tests/test_hygiene.py` so personal home paths, non-example emails, Drive IDs, or API secrets can never be committed.
3. **Zero core dependencies:** `crsi_kit/rule_store.py`, `crsi_kit/gist_store.py`, and their CLI wiring remain 100% Python 3.11+ standard library (`crsi-kit[ml]` stays strictly opt-in).

### 4.4 Additive Zero-Loss Upgrade Contract

Consistent with [UPGRADE_GUIDE.md](UPGRADE_GUIDE.md):
- **Strictly additive files:** Adding `crsi_rules.jsonl`, `$CRSI_HOME/.crsi/global_rules.jsonl`, and `$CRSI_HOME/.crsi/gists.jsonl` never alters or deletes `sim_ledger.json`, `SIM_LEDGER.md`, `AGENTS.md` Learned Rules, `eval_suite/eval.py`, or `$CRSI_HOME/.crsi/lessons.jsonl`.
- **Forward-compatible JSONL replay:** Readers ignore/preserve unrecognized keys on `schema_version >= 1` records so future minor additions remain non-breaking.
- **Disposable index rebuilds:** `.crsi_index.sqlite` is auto-rebuilt on `INDEX_SCHEMA_VERSION` or streaming SHA-256 content-signature changes; deleting it loses zero memory.
- **Automated upgrade proof:** `crsi-sim upgrade` creates SHA-256 backups before touching a project and reports rule/gist inventory in its Memory Retention Receipt. `tests/test_v087_upgrade_compatibility.py` enforces permanent zero-loss regression fixtures across `v0.5/v0.6 → v0.7 → v0.8.7 → v0.9.0 → v0.9.1`, including byte-identical preservation of all canonical stores and automatic `.crsi_index.sqlite` Schema `v2 → v3` rebuilds.

---

## 5. CoALA 4x3 Data Authority Table, Privacy Firewall & Promotion Contract (Plan 4, Phase `4.1`)

> **Status:** Ratified by Human (`[HUMAN GATE]`, Plan 4 Phase `4.1`, `2026-12-13`). Grounded in [ADR 0002](adr/0002-memory-authority.md) and governing implementation in Phases `4.2`–`4.4`.

### 5.1 CoALA 4x3 Taxonomy & Authority Invariants

Every persistent or transient store in `crsi-kit` maps onto two orthogonal axes:

- **Cognitive Memory Type (4):**
  - `working` — Ephemeral active-session context, controller locks/backups, active plan pointers, device identity, and disposable retrieval caches.
  - `episodic` — Timestamped empirical runs, SIM ledger entries, cross-project episodic summaries, workspace sync exports, and private conversation turns.
  - `semantic` — Distilled domain facts, Architecture Decision Records (ADRs), and exploratory Fuzzy-Trace gists.
  - `procedural` — Evaluator-backed conditional rules (`SIM-XXXX` provenance) and verified workflows.
- **Privacy & Sharing Scope (4, governed across 3 isolation tiers: local-only, candidate, verified-global):**
  - `project_private` — Strictly scoped to one local repository.
  - `user_profile` — Strictly local to one user under `$CRSI_HOME` (never auto-exported, cloud-synced, or committed to Git).
  - `global_candidate` — Scrubbed cross-project candidate knowledge that is **advisory / unverified only** until explicitly promoted.
  - `global_verified` — Cross-project verified knowledge eligible for default cross-project reuse after scrubbing, provenance verification, and human approval.
- **Canonical vs. Derived & Non-Destructive Versioning:**
  - Human-readable files (JSON, append-only JSONL, Markdown) are the sole **canonical** sources of truth.
  - `.crsi_index.sqlite` is strictly a **derived, rebuildable** SQLite FTS5/BM25 retrieval cache. Rebuilding `.crsi_index.sqlite` from canonical files MUST leave every canonical file **bit-identical**.
  - Superseding or refining records uses non-destructive lineage links (`superseded_by` / `supersedes` on rules; `revised_by` / `revises` on gists; `resolves_ids` on SIM entries) and terminal `archived` status rather than erasing history.

### 5.2 Complete Store Authority Matrix

| Store / Artifact | Location | CoALA Type | Scope | Authority | Derived Views | Retention & Versioning | Privacy, Sync & Promotion Rules |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Controller state & session locks** (`session.lock`, snapshot backups, worktree metadata) | `$CRSI_CONTROLLER_DIR/sessions/<repo_hash>/`, `.crsi_backups/`, `.crsi_worktrees/` | `working` | `project_private` | **Canonical** (ephemeral) | None | Ephemeral; cleaned on evaluate/commit or stale-PID recovery | Strictly out-of-workspace / gitignored; isolated via `CRSI_CONTROLLER_DIR` |
| **Active Plan pointer** (`ACTIVE_PLAN.json`) | `docs/plans/ACTIVE_PLAN.json` | `working` | `project_private` | **Canonical** | None | Updated per phase (`schema_version: "1"`) | Git-tracked; scanned by `tests/test_hygiene.py` |
| **Device alias config** (`device.json`) | `$CRSI_HOME/.crsi/device.json` | `working` | `user_profile` | **Canonical** | None | Persistent local short alias (`d<hex4>`) | Strictly local-only; never uses OS hostname or username |
| **Unified search index** (`.crsi_index.sqlite` + `-wal`, `-shm`, `-journal`, `.crsi_index.lock`) | Project root | `working` (retrieval cache) | `project_private` | **Derived / Disposable** | — | Rebuilt atomically on 1-byte canonical change or schema bump (`INDEX_SCHEMA_VERSION = "3"`); deleting loses zero memory | Gitignored; rebuild MUST leave all canonical files bit-identical |
| **Project SIM Ledger** (`sim_ledger.json`) | Project root | `episodic` | `project_private` | **Canonical** | `SIM_LEDGER.md`, `.crsi_index.sqlite`, `.crsi_sync/*` | Append-only immutable history (`SCHEMA_VERSION = "1.2"`); `resolves_ids` links | Git-tracked; lock `.crsi_ledger.lock`; scanned by `tests/test_hygiene.py`; sanitized before any global/cloud export |
| **SIM Ledger Markdown** (`SIM_LEDGER.md`) | Project root | `episodic` | `project_private` | **Derived** (from `sim_ledger.json`) | — | Deterministically rendered from `sim_ledger.json` | Git-tracked; same hygiene gate as `sim_ledger.json` |
| **Cross-Project Episodic Lessons** (`lessons.jsonl`) | `$CRSI_HOME/.crsi/lessons.jsonl` | `episodic` | `global_candidate` | **Canonical** (cross-project episodic cache) | `.crsi_index.sqlite` | Append-only sanitized summaries of SIM entries | User-home only (`$CRSI_HOME`); `sanitize_text()` applied; **advisory/unverified only** — never auto-promoted to `global_rules.jsonl` (see §5.3 Decision 2) |
| **Human Conversation Journal** (`conversations.jsonl`, Layer C) | `$CRSI_HOME/.crsi/conversations.jsonl` | `episodic` | `user_profile` | **Canonical** | Opt-in `CONVERSATION_LOG.md` / CSV; sidecar quarantine (`conversations.quarantine.jsonl`) | Append-only JSONL (`CONVO_SCHEMA_VERSION = 1`); corrupt lines reported fail-loud and quarantined non-destructively (see §5.3 Decision 1) | **Strictly local-only**; lock `.crsi_conversations.lock`; never auto-exported, cloud-synced, or committed to Git |
| **Conversation Quarantine Sidecar** (`conversations.quarantine.jsonl`) | `$CRSI_HOME/.crsi/conversations.quarantine.jsonl` | `episodic` (recovery) | `user_profile` | **Canonical** (recovery sidecar) | None | Non-destructive append/dedupe of malformed lines or missing-`turn_id` rows on explicit repair only | Strictly local under `$CRSI_HOME/.crsi/`; out of Git; preserves `CRSI_HOME` test isolation |
| **Opt-in Conversation Exports** (`CONVERSATION_LOG.md`, CSV) | Project root or explicit `--out` path | `episodic` | `project_private` / `user_profile` | **Derived** (explicit opt-in) | — | Regenerated on explicit `--sync-md` or `convo export` | Passes `sanitize_convo_text()`; MUST print/embed best-effort redaction notice (see §5.3 Decision 3) |
| **Workspace Sync Exports & Cloud Config** (`.crsi_sync/*`, `crsi_cloud_config.json`) | Project root (`.crsi_sync/`, `crsi_cloud_config.json`) | `episodic` (export) | `global_candidate` | **Derived** (from `sim_ledger.json` only) | — | Regenerated on explicit `workspace_sync` export/merge | Explicit opt-in only; `crsi_cloud_config.json` gitignored; MUST NEVER read or export Layer C `conversations.jsonl` |
| **ADRs & Architecture Docs** (`docs/adr/*.md`, `docs/*.md`) | Repository `docs/` | `semantic` | `project_private` | **Canonical** | None | Versioned in Git; non-destructive superseding via ADR status headers | Git-tracked; scanned by `tests/test_hygiene.py` |
| **Generalized Chat Gists** (`gists.jsonl`, Layer B) | `$CRSI_HOME/.crsi/gists.jsonl` | `semantic` | `user_profile` | **Canonical** | `.crsi_index.sqlite`, opt-in Markdown export | Append-only JSONL (`GIST_SCHEMA_VERSION = 1`); `revises` / `revised_by` reconsolidation + `archived`; `<=400`-char cap | User-home only; lock `.crsi_gists.lock`; `sanitize_text()` + public-URL-only check; never masquerades as `SIM-XXXX` proof |
| **Project Conditional Rules** (`crsi_rules.jsonl`, Layer A) | Project root | `procedural` | `project_private` (`candidate`/`contested`) → `global_candidate` (`active`) | **Canonical** | `.crsi_index.sqlite`, `AGENTS.md` Learned Rules | Append-only event-sourced (`RULE_SCHEMA_VERSION = 1`); `supersedes` / `superseded_by` + `archived` | Git-tracked; lock `.crsi_rules.lock`; requires verified `SIM-XXXX` provenance; scanned by `tests/test_hygiene.py` |
| **Promoted Learned Rules Block** (`AGENTS.md` `CRSI-LEARNED-RULES`) | Project root (`AGENTS.md`) | `procedural` | `project_private` | **Derived** (from `sim_ledger.json` / `crsi_rules.jsonl`) | — | Updated deterministically via explicit promotion command | Git-tracked; scanned by `tests/test_hygiene.py` |
| **Sanitized Global Rules** (`global_rules.jsonl`, Layer A) | `$CRSI_HOME/.crsi/global_rules.jsonl` | `procedural` | `global_verified` | **Canonical** (promoted) | `.crsi_index.sqlite` | Append-only promoted rules; non-destructive superseding/archival | **Promotion firewall:** only `active`, human-approved rules with verified `SIM-XXXX` provenance + `sanitize_text()` + relative-only `path_patterns` |

### 5.3 Ratified Human Gate Decisions (Phases `4.2`–`4.4` Contract)

1. **Decision 1 — Fail-Loud Conversation Journal Quarantine (Phase `4.2`):**
   - The quarantine sidecar lives at `$CRSI_HOME/.crsi/conversations.quarantine.jsonl` (strictly local, out of Git, preserving `CRSI_HOME` test isolation).
   - Read-only loads (`load_conversations()`) MUST report exact 1-based corrupt line numbers (malformed JSON or missing `turn_id`) **without mutating disk**.
   - Actual moves/writes to `conversations.quarantine.jsonl` happen **only** via an explicit repair command (or are strictly deduplicated by line content/hash so repeated calls never append duplicate junk).
2. **Decision 2 — `global_candidate` vs. `global_verified` Promotion Firewall (Phase `4.4`):**
   - `$CRSI_HOME/.crsi/lessons.jsonl` is classified as `episodic` / `global_candidate`; `$CRSI_HOME/.crsi/global_rules.jsonl` is classified as `procedural` / `global_verified`.
   - `global_candidate` lessons are **advisory/unverified only**: they MUST NEVER be auto-promoted into `global_rules.jsonl`.
   - Cross-project retrieval MUST either exclude unverified `global_candidate` lessons by default or clearly tag them `[UNVERIFIED CANDIDATE]` and require an explicit opt-in flag when pulling unverified candidates from another project.
   - No `project_private` record may enter `global_verified` without all three gates: (a) secret/PII scrubbing (`sanitize_text()` + relative-only `path_patterns`), (b) verifiable provenance linking to real `SIM-XXXX` entries in `sim_ledger.json`, and (c) an explicit human approval gate.
3. **Decision 3 — Layer C Local-Only Default & Redaction-Limit Notice (Phase `4.3`):**
   - `$CRSI_HOME/.crsi/conversations.jsonl` remains strictly `user_profile` (local-only; never auto-exported, cloud-synced, or committed to Git).
   - Explicit opt-in sanitized exports (`--sync-md`, `convo export`) are permitted and MUST print/embed a concise notice stating that regex redaction (`sanitize_convo_text()`) is **best-effort** (cannot guarantee detection of natural-language secrets, proprietary context, or private names) and should be human-reviewed before committing to Git.

### 5.4 Pre-Implementation Conflict Check Gate (Mandatory Before Phases `4.2`–`4.4`)

Before modifying any runtime Python file in Phases `4.2`, `4.3`, or `4.4`, the implementing agent MUST inspect existing tests (`tests/test_v093_conversation_journal.py`, `tests/test_v091_global_status.py`, `tests/test_v091_unified_index.py`, `tests/test_ui_and_sync.py`, `tests/test_hygiene.py`), ADRs (`docs/adr/0001`–`0003`), and Plans 1–3 changes to verify whether Decisions 1, 2, or 3 conflict with any existing assertion or contract—and flag any conflict to the human before proceeding.
