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

### Pilot Provenance & Isolation Audit (`PILOT-N1-V087-20261206`)
- **Source Pool population:** Isolated `subagent-flash` solved `6/6` (`SRC-01`..`SRC-06`, `SIM-0001`..`SIM-0006`) via genuine `crsi-run` cycles inside `source_ws` before forking Conditions A and B.
- **Isolation verified (`14/14` `verify-isolation` checks):** Byte-identical held-out starter manifest `33e3757291e7ecacd3b8dd80a26f177049c20b30ba7cd122b48cf2b152caa8b8`, external `trusted_oracle/` outside all workspaces, fresh 1-commit `.git/` per condition, dedicated `CRSI_HOME` & `CRSI_CONTROLLER_DIR` per condition, and **`0` trial entries leaked to host `~/.crsi/lessons.jsonl`**.
- **Efficiency gain observed on Condition B vs A:** Condition B solved `6/6` in **33% fewer CRSI cycles (`6` vs `9`)** with **100% first-attempt pass rate (`6/6` vs `5/6`)**, **`0` vs `3` rejected cycles** (Condition A stumbled 3 times on `XFER-02` `plugin_loader.py` before passing), and **34% faster cumulative validation time (`1.31s` vs `1.99s`)**.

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
