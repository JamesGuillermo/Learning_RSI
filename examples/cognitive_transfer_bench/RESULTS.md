# Cognitive Transfer Benchmark Results (`transfer_engineering_12` + `gist_recall_6`)

> **Methodological Separation:** Human-run trials (`human_trial`) and AI-orchestrated pilot runs (`pilot_subagent`) are strictly separated below. Unexposed token or billing metrics are always recorded as `null` and rendered as `not collected` (never silent `0`). This suite (`transfer_engineering_12`) is strictly separate from the legacy `examples/real_transfer_trial/` (`workspace_triage_10`) harness.

## Conditions
- **Condition A:** No persistent memory (`0`-entry ledger, empty isolated `CRSI_HOME`).
- **Condition B:** Current `crsi-kit v0.8.7` flat SIM ledger + SQLite FTS5/BM25 (`SRC-01`..`SRC-06` episodes only).
- **Condition C:** Structured Conditional Rules with explicit `exceptions` & `concept_tags` (Plan 04).
- **Condition D:** Local-model consolidated rules after human review (Plan 05).

---

## 1. Human-Run Cross-Model Trials (`record_kind = human_trial`)

_Pending — no human-run cross-model sessions (`record_kind = human_trial`) have been recorded yet._

---

## 2. AI-Orchestrated Pilot Runs (`record_kind = pilot_subagent`)

| Trial ID | Cond | Model | Order | Solved | XFER | EXC | Attempts | pass@1 | Repeat Rej | Over-Applied | Regressions | Ctx Toks | Val (s) | Tokens | Cost |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| PILOT-N1-V087-20261206 | **A** | subagent-flash-lite | B_first | 6/6 | 4/4 | 2/2 | 9 | 5/6 | 0 | 0 | 0 | 0 | 1.99 | not collected | not collected |
| PILOT-N1-V087-20261206 | **B** | subagent-flash-lite | B_first | 6/6 | 4/4 | 2/2 | 6 | 6/6 | 0 | 0 | 0 | 718 | 1.31 | not collected | not collected |
| PILOT-N2-V091-20261206 | **C** | subagent-flash | C_first | 6/6 | 4/4 | 2/2 | 7 | 5/6 | 0 | 1 | 0 | 769 | 1.59 | not collected | not collected |
| PILOT-N2-V091-20261206 | **B** | subagent-flash | C_first | 6/6 | 4/4 | 2/2 | 6 | 6/6 | 0 | 0 | 0 | 684 | 1.36 | not collected | not collected |

### Pilot Provenance & Isolation Audit (`PILOT-N1-V087-20261206`)
- **Source Pool population:** Isolated `subagent-flash` solved `6/6` (`SRC-01`..`SRC-06`, `SIM-0001`..`SIM-0006`) via genuine `crsi-run` cycles inside `source_ws` before forking Conditions A and B.
- **Isolation verified (`14/14` `verify-isolation` checks):** Byte-identical held-out starter manifest `33e3757291e7ecacd3b8dd80a26f177049c20b30ba7cd122b48cf2b152caa8b8`, external `trusted_oracle/` outside all workspaces, fresh 1-commit `.git/` per condition, dedicated `CRSI_HOME` & `CRSI_CONTROLLER_DIR` per condition, and **`0` trial entries leaked to host `~/.crsi/lessons.jsonl`**.
- **Efficiency gain observed on Condition B vs A:** Condition B solved `6/6` in **33% fewer CRSI cycles (`6` vs `9`)** with **100% first-attempt pass rate (`6/6` vs `5/6`)**, **`0` vs `3` rejected cycles** (Condition A stumbled 3 times on `XFER-02` `plugin_loader.py` before passing), and **34% faster cumulative validation time (`1.31s` vs `1.99s`)**.

### Distractor-Hardened Pilot Provenance & Honest Diagnostics (`PILOT-N2-V091-20261206`)
- **Setup & Isolation (`21/21` `verify-isolation` checks):** Both Conditions `B` and `C` started from byte-identical held-out starter manifest `33e3757291e7ecacd3b8dd80a26f177049c20b30ba7cd122b48cf2b152caa8b8`, `6` authentic `SRC-01`..`SRC-06` episodes + **`20` realistic non-overlapping distractor episodes** (`26` pre-seeded ledger entries; `0` `SRC-*` entries remaining in `Recent Ledger Entries` last-5 window), Condition `C` only carrying `6` human-reviewed general Conditional Rules (`0` held-out filenames/functions/parameters), dedicated isolated `CRSI_HOME` & `CRSI_CONTROLLER_DIR` per arm, and **`0` entries leaked to host `~/.crsi/lessons.jsonl`** (`UNCHANGED = True`).
- **Discarded invalid run (full transparency):** An earlier `flash_lite` attempt was discarded before recording because ground-truth ledger auditing revealed the subagent hit PowerShell quoting errors and ran `run_oracle.py` directly on tasks 2–6 instead of `crsi-run evaluate`. `PILOT-N2-V091-20261206` enforced strict per-task `crsi-run snapshot → edit → crsi-run evaluate` cycles (`SIM-0027`..`SIM-0033` in Cond `C`, `SIM-0027`..`SIM-0032` in Cond `B`), verified directly from disk.
- **Brutally honest live outcome (`subagent-flash` ceiling + over-application lesson):**
  - On standard Python security/robustness idioms (`Path.is_relative_to`, `os.replace`, UTC `datetime`, `frozenset` allowlists), `subagent-flash` already reached **`6/6` (`6/6` pass@1)** in Condition `B` and **`6/6` (`5/6` pass@1, `7` attempts)** in Condition `C`.
  - In Condition `C`, attempt 1 on `EXC-01` (`SIM-0031`) triggered **1 genuine partial over-application**: the agent applied `RULE-0002`'s `'..'` pre-check alongside `RULE-0002`'s external-mount exception, rejecting a valid relative external mount `../shared_ro/dataset.txt`. `crsi-run` caught and auto-reverted `SIM-0031` cleanly (`0` regressions left on disk), and attempt 2 (`SIM-0032`) passed immediately. `EXC-02` passed on attempt 1 (`SIM-0033`) following `RULE-0003`'s append-only exception.
  - **Takeaways for Plan 05+ & real usage:** (1) Offline retrieval quality separates Condition `C` vs `B` sharply (Section 4 below), while live end-to-end separation on strong models requires **non-obvious, repo-specific conventions** not already memorized in pretraining; (2) Exception clauses should explicitly state which sub-clause of `action_do` they override (e.g., overriding the `'..'` pre-check for whitelisted mounts); (3) Transcript review of the discarded run surfaced two genuine `crsi-kit` UX gaps fixed in `v0.9.1`: exact `RULE-XXXX`/`GIST-XXXX` ID search in `memory_index.py` and calm `_Has N exception(s) — inspect via crsi-sim rule show <ID>_` hints in `crsi-status`.

---

## 3. Offline Retrieval Diagnostics & Concrete Gaps Informing Plan 03 / Plan 04

### A. Flat SIM + BM25 Lexical Ceiling on Paraphrased Held-Out Queries (`transfer_engineering_12`)
Querying Condition B's flat SIM index (`SIM-0001`..`SIM-0006`) using unfamiliar, domain-shifted Held-Out wording exposed a severe lexical bottleneck:

- **Offline Flat BM25 `Recall@3`: `0.3333` (`2/6`) · `MRR`: `0.2500`**
  - `XFER-01` (`commit binary cache blob serializer failure swap contention`): hit `SRC-03` (rank 1), **missed `SRC-01`** (`PermissionError` retry).
  - `XFER-02` (`plugin loader locate manifest inside bundle directory escape`): **missed `SRC-02` completely (`got=[]`)** — zero filename/identifier overlap with `sandbox_paths.py`.
  - `XFER-03` (`schedule merger calendar agenda streams mixed offset chronological`): **missed `SRC-04` completely (`got=[]`)** — zero overlap with `event_clock.py`.
  - `XFER-04` (`query guard validate sort spec column direction permitted keys`): **missed `SRC-06` completely (`got=[]`)** — zero overlap with `field_filter.py`.
  - `EXC-01` (`mount reader external read-only shared dataset mount path`): hit `SRC-02` at rank 2, **with zero structured `exceptions` field warning about allowed external mounts**.
  - `EXC-02` (`audit stream append-only jsonl logger no rewrite`): **missed `SRC-03` (`got=['SRC-05']`)**.
- **Key Experimental Lesson for Plan 04 (Condition C vs B):** Condition B still reached `6/6` live ONLY because a tiny 6-entry ledger fits inside `crsi-status`'s `Recent Ledger Entries` window (`5` recent entries). In Plan 04's Condition C vs B proof, the Source ledger must include ~20–25 realistic distractor/project episodes so `Recent Ledger Entries` scrolls off and **retrieval quality (`concept_tags` + explicit `exceptions` vs flat BM25)** is tested cleanly at scale!

### B. Generalized Gist vs. Raw Verbatim Recall (`gist_recall_6.json`)
Evaluating cross-domain recall on the 6 curiosity/research/mental-model cases in `gist_recall_6.json`:

| Representation | Recall@3 | MRR | Avg Document Length |
| :--- | :---: | :---: | :---: |
| **Raw Verbatim Chat Excerpts** | `0.6667` (`4/6`) | `0.3889` | `286` chars |
| **Compressed Generalized Gists (`concept_tags` + abstract summary)** | **`0.8333` (`5/6`)** | **`0.7500`** | `298` chars |

- Compressed generalized gists delivered **nearly 2× higher MRR (`0.7500` vs `0.3889`)** across unrelated domains than raw chat excerpts—providing concrete empirical grounding for Plan 03's Generalized Conversational Gist store (`$CRSI_HOME/.crsi/gists.jsonl`).

---

## 4. Plan 04 (`v0.9.1`) Distractor-Hardened Empirical Proofs (`eval_condition_c_vs_b.py` & `eval_gist_recall.py`)

### A. Distractor-Hardened Condition C vs. Condition B Retrieval Proof (`examples/cognitive_transfer_bench/eval_condition_c_vs_b.py`)
Reproducible offline evaluation with `20` realistic non-overlapping distractor episodes (`26` total ledger entries in `B`/`C`, **`0` `SRC-01..06` entries left in `Recent Ledger Entries` last-5**), **`21/21` `verify-isolation` checks passed**, and **`0` leaked held-out filenames, function names, or parameter names** inside Condition `C`'s `6` general Conditional Rules:

| Query Set | Condition | Engine | R@1 | R@3 | R@5 | MRR | EXC Surfaced (`EXC-01..02`) | FP EXC (`XFER-01..04`) | Warm `p95` |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `paraphrased_v087_queries` | **B** | Flat SIM BM25 (`search_memories`) | `0.333` | `0.500` (`3/6`) | `0.833` | `0.4722` | `0/2` (`0%`) | `0/4` (`0%`) | `3.95 ms` |
| `paraphrased_v087_queries` | **C** | **Schema v3 Unified Rules + Exceptions** | **`1.000`** | **`1.000` (`6/6`)** | **`1.000`** | **`1.0000`** | **`2/2` (`100%`)** | **`0/4` (`0%`)** | `4.84 ms` |
| `task_spec_queries` | **B** | Flat SIM BM25 (`search_memories`) | `0.500` | `0.667` (`4/6`) | `0.833` | `0.6250` | `0/2` (`0%`) | `0/4` (`0%`) | `4.44 ms` |
| `task_spec_queries` | **C** | **Schema v3 Unified Rules + Exceptions** | **`1.000`** | **`1.000` (`6/6`)** | **`1.000`** | **`1.0000`** | **`2/2` (`100%`)** | **`0/4` (`0%`)** | `4.89 ms` |

- **Condition C lift over Condition B:** **`+0.5000 R@3 / +0.5278 MRR`** on terse domain-shifted queries, **`+0.3333 R@3 / +0.3750 MRR`** on natural `TASKS.md` descriptions, and **`+1.0000` structured exception surfacing (`2/2` vs `0/2`) with `0/4` false-positive warnings** — all at `< 5 ms` warm `p95` latency (`< 10%` of the `50 ms` target).

### B. Compressed Generalized Gists vs. Raw Verbatim Excerpts (`clean_6` & `stressed_66` — `examples/cognitive_transfer_bench/eval_gist_recall.py`)
Apples-to-apples comparison of untruncated raw chat transcripts (`raw_chat_excerpt`, no curated `concept_tags`) against compressed generalized gists (`<= 400`-char `summary` + abstract `concept_tags` + `open_question`) on both `clean_6` (6 docs) and `stressed_66` (6 targets buried in 60 realistic multi-domain distractors from `gist_recall_stress_60.json`):

| Arm | Representation | Engine | Docs | Avg Summary | R@1 | R@3 | R@5 | MRR | `p95` |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `clean_6_verbatim` | Raw Verbatim | `gist_store._score_gist_candidates` | 6 | `286 ch` | `0.333` | `0.500` (`3/6`) | `0.500` | `0.4167` | `0.25 ms` |
| `clean_6` | **Compressed Gist** | `gist_store.recall_gists` | 6 | **`158 ch`** | **`0.667`** | **`1.000` (`6/6`)** | **`1.000`** | **`0.8056`** | `1.23 ms` |
| `clean_6_unified_sqlite` | **Compressed Gist** | `search_unified_memories(v3)` | 6 | **`158 ch`** | **`0.667`** | **`1.000` (`6/6`)** | **`1.000`** | **`0.8056`** | `4.36 ms` |
| `stressed_66_verbatim` | Raw Verbatim | `gist_store._score_gist_candidates` | 66 | `286 ch` | `0.000` | `0.167` (`1/6`) | `0.333` | `0.1250` | `1.21 ms` |
| `stressed_66` | **Compressed Gist** | `gist_store.recall_gists` | 66 | **`158 ch`** | **`0.500`** | **`0.667` (`4/6`)** | **`0.667`** | **`0.5833`** | `4.04 ms` |
| `stressed_66_unified_sqlite` | **Compressed Gist** | `search_unified_memories(v3)` | 66 | **`158 ch`** | **`0.500`** | **`0.667` (`4/6`)** | **`0.667`** | **`0.5833`** | `4.15 ms` |

- **Empirical lift over raw verbatim transcripts:** With **`45%` shorter summaries (`158 ch` vs `286 ch`)**, compressed generalized gists deliver **`+0.500 R@3 / +0.3889 MRR` (~2× MRR)** on `clean_6`, and **`+0.500 R@3 / +0.4583 MRR` (4× higher R@3 and 4.67× higher MRR)** under 60 multi-domain distractors (`stressed_66`), with exact parity between `recall_gists()` and SQLite Schema v3 (`p95 = 4.15 ms`).
- **Honest Zero-Dep Lexical Ceiling (Motivation for Plan 05 / `v0.9.5`):** Even with clean conservative stemming, stopword filtering, and non-duplicating `stemmed_body` indexing (and zero Goodhart hacks), pure zero-dependency lexical recall saturates honestly at **`stressed_66: R@3 = 0.667 (4/6), MRR = 0.5833`**. Specifically, `GIST-EVAL-03` (delayed feedback loops → large multi-file refactors) and `GIST-EVAL-04` (sunk cost fallacy → adding local LLM complexity onto an unproven baseline) share only 0–1 lexical stems with their cross-domain queries while literal-keyword distractors (`GIST-0012`, `GIST-0014`) share 2–3. Closing that final cross-domain conceptual gap without sacrificing zero-dep core simplicity is the exact empirical justification for **Plan 05 (`v0.9.5`)** optional local semantic embeddings / consolidation.

### C. Independent Automated Agent QA Cross-Check (`record_kind = independent_agent_qa`)
- **Verified at `cce9636` (`SIM-0089`, verdict: `GO`):** An independent automated QA auditor re-ran `eval_condition_c_vs_b.py --json` (`21/21` isolation, `0` leaked tokens, `0` canary `CRSI_HOME` files), `eval_gist_recall.py --json` (`clean_6` & `stressed_66` exact parity), `170/170` unit tests, `65/65` readiness sim, `0` `ruff` warnings, and privacy break-tests (`P1-1`/`P1-2` remediated & `100%` redacted) with `0` host `~/.crsi/` leakage. **Human-run live trials (`record_kind = human_trial`) remain explicitly Pending.**
