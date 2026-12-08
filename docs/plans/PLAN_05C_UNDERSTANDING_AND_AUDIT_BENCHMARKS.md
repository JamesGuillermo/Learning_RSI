# Plan 05C — Automated Understanding Benchmarks & Blind Human Audit (`v0.9.5`)

> **Goal:** Prove (or falsify) whether agents actually **Understand** — not just memorize filenames or pattern-match — via four falsifiable instruments: **Causal Prediction-vs-Observation Alignment (`POA`)**, **Out-of-Distribution (OOD) Cross-Repo Transfer**, **Exception & Abstention Precision (`LongMemEval`-aligned)**, and a **Blind Human Audit Rubric**.
> **Prerequisite:** `PLAN_05B` (`v0.9.4`) complete.
> **Hard Invariants:** 100% zero-dependency Python 3.11+ stdlib; new modules `<= 500` lines; legacy modules cannot grow; every phase routed through `crsi-run` with `5/5` gate (`score=1.000`, `0` blocking failures).

---

## Agent Checkable Rules (Read Before Any Phase)

1. **Pre-Build 5W1H Alignment:** Run `crsi-sim advise` and confirm **What, Why, Who, Where, When, How, Done Criteria** before editing.
2. **Falsifiability First:** Every understanding test MUST include negative/abstention cases where a naive pattern-matching agent fails (proving the benchmark has real discriminative power).
3. **Update Checkboxes With Proof:** Tick `[x]` ONLY after `crsi-run` accepts (`5/5`, `score=1.000`), recording `SIM-XXXX` and commit SHA inline.

---

## Phase 1 — Causal Prediction-vs-Observation Alignment (`POA`) Scorer

**Goal:** Measure whether agents accurately predict the *direction and mechanism* of an edit *before* running the evaluator (`Predicted_Outcome` vs `Observed_Outcome` in `sim_ledger.json`).

### Checklist
- [ ] **1.1 Implement `crsi_kit/understanding_eval.py` (`<= 450` lines):**
  - Deterministically parse pre-edit `predicted_outcome` direction (`improve` | `maintain` | `fix_blocking`) and expected check/mechanism tokens against `observed_outcome`, `score_delta`, and `verdict`.
  - Compute **Prediction-vs-Observation Alignment (`POA`)**, **Overconfidence Rate** (predicted pass/improve when actually `Rejected`), and **Surprise Rate**.
- [ ] **1.2 Unit Tests (`tests/test_v095_poa_scorer.py`):** Test aligned predictions, false-optimistic rejected edits, and vague/empty predictions (penalized honestly as `unverifiable_prediction`, never free credit). Pass `5/5` CRSI gate.

**Exit Criteria:** `POA` distinguishes agents with accurate causal mental models from blind trial-and-error guessing.

---

## Phase 2 — Out-of-Distribution (OOD) Cross-Repo Transfer Suite

**Goal:** Test whether a learned Conditional Rule or Gist transfers to a **brand-new repository** with different filenames, identifiers, and domain phrasing (proving conceptual transfer, not string memorization).

### Checklist
- [ ] **2.1 Build `examples/ood_understanding_bench/` (zero-dep deterministic fixture + evaluator):**
  - Pair at least 6 source lessons/rules from Domain A with isomorphic target bugs in Domain B (zero shared filenames or function names).
  - Measure `OOD_Gain = Score(new_repo, SIM_rules/gists) - Score(new_repo, No_SIM)` and verify a naive exact-filename matcher scores `0.0`.
- [ ] **2.2 Unit Tests (`tests/test_v095_ood_bench.py`):** Verify deterministic scoring, zero filename overlap between source and target domains, and positive discrimination. Pass `5/5` CRSI gate.

**Exit Criteria:** OOD transfer suite runs in `< 5s` offline and proves conceptual vs. verbatim transfer.

---

## Phase 3 — Exception & Abstention Precision Benchmark (`LongMemEval`-Aligned)

**Goal:** Measure whether agents know **when NOT to apply a rule or memory** (Wu et al., ICLR 2025, `LongMemEval`, `arXiv:2410.10813`) — testing explicit `RULE-XXXX` exceptions, stale/superseded rules, and irrelevant distractors.

### Checklist
- [ ] **3.1 Build Exception & Abstention Suite (`examples/ood_understanding_bench/eval_abstention.py`):**
  - Positive cases (rule applies cleanly), **Exception cases** (`RULE-XXXX` `exceptions` match — agent MUST abstain), **Superseded/Contested cases** (must prefer successor or warn), and **Irrelevant distractor cases** (must abstain).
  - Compute **Abstention Precision**, **Exception Compliance Rate**, and **False-Application Rate**.
- [ ] **3.2 Unit Tests (`tests/test_v095_abstention_eval.py`):** Verify over-eager rule appliers fail the abstention gate while exception-aware retrieval passes. Pass `5/5` CRSI gate.

**Exit Criteria:** Abstention benchmark runs offline, integrates with `crsi-sim metrics --scientific`, and cleanly penalizes blind rule parroting.

---

## Phase 4 — Blind Human Audit Rubric CLI & `v0.9.5` Release Gate

**Goal:** Add a lightweight blind human audit workflow (`crsi-sim audit-rubric`) to defend against Goodhart's Law (SWE-bench Verified human-audit principle) and advance to **Plan 05D**.

### Checklist
- [ ] **4.1 Implement Blind Audit Rubric Exporter & Scorer (`crsi-sim audit-rubric export | record | summary`):**
  - Samples recent `Accepted` runs (with model name optionally blinded) for quick human `0/1/2` scoring on: *(a)* accurate 5W1H pre-build plan, *(b)* non-spaghetti root-cause fix, *(c)* accurate causal explanation.
  - Stores sanitized audit scores in local JSONL and exports summary stats (`human_audit_mean`, `goodhart_gap = auto_pass_rate - human_audit_pass_rate`).
- [ ] **4.2 Full Verification & CI Parity:** Pass `eval_suite/eval.py` (`5/5`), `harness_eval` (`6/6`), `ruff check`, and `coverage >= 75%`.
- [ ] **4.3 Bump to `0.9.5`, Advance `ACTIVE_PLAN.json` to `PLAN_05D` Phase `1`, Commit & Tag `v0.9.5` (with human approval).**
