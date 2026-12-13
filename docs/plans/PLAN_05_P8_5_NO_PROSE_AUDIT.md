# Plan 8, Phase 8.5 — P-Stack `/no-prose` Audit of Agent Instructions `[VERIFICATION]` `[HUMAN GATE]`

> **Status:** Completed (Human-Approved Option A; zero production code files modified).
> **Baseline Commit:** `c7c0366` (`SIM-0170`, Plan 8 Phase 8.4 verified clean, 5/5 full self-eval, `score=1.000`).
> **Evidence Tier:** `mechanism_test` (deterministic harness, AST, and byte-budget verification; `actual_tokens: null`, `actual_cost_usd: null`, `live_llm_compliance_delta: null`).
> **Human Gate Decision:** **Approved (Option A)** — add deterministic Python checks for enforceable `F2`/`F5` rules and prune duplicated/redundant auto-injected prose in `AGENTS.md` and `.agents/rules/crsi-sim.md`, keeping `START_PROMPT.md` untouched and preserving all 7 core workflow rules and `evaluate_harness()` 6/6.

---

## 1. Standing Instruction Inventory & Rule Audit (`F2` + `F5`)

| Rule / Friction Item | Source File(s) | Classification | Enforcement Mechanism | Phase 8.5 Disposition |
| --- | --- | --- | --- | --- |
| Privacy & OSS hygiene (no personal paths, secrets, emails, Drive IDs) | `AGENTS.md` #5, `.agents/rules/crsi-sim.md` L7 | `ENFORCED_EXISTING` | `tests/test_hygiene.py` (`blocking_failures` gate in `eval_suite/eval.py`) | Retained hard gate; removed duplicate bullet in `crsi-sim.md`; referenced deterministic test in `AGENTS.md`. |
| Base `crsi-kit` 100% Python 3.11+ stdlib (`crsi-kit[ml]` opt-in) | `AGENTS.md` #5 | `ENFORCED_NEW_CHECK` | `tests/test_plan8_no_prose_audit.py` (`sys.stdlib_module_names` AST scan + `pyproject.toml` check) | Converted from prose-only reminder to deterministic test. |
| `module_size_ratchet` caps (`F2`: 25.0% of recent rejections) | `eval_suite/eval.py` | `ENFORCED_NEW_CHECK` | `tests/test_plan8_no_prose_audit.py` (`DEFAULT_NEW_MODULE_LINE_CAP == 500` + pre-flight ratchet check) | Verified deterministically in unit suite as well as Tier 1 eval. |
| Protected test/evaluator tamper awareness (`F2`: 16.7% of recent rejections) | `AGENTS.md` #3 | `ENFORCED_NEW_CHECK` | `crsi-run` tamper guard + `tests/test_plan8_no_prose_audit.py` gate presence/parse check | Clarified `--allow-eval-change` applies to both evaluators and protected tests. |
| Harness structural integrity & required guardrails (`crsi-status`, `crsi-run`, `Rejected`) | `AGENTS.md` #1, #3, #4; `.agents/rules/crsi-sim.md` | `ENFORCED_EXISTING` + `ENFORCED_NEW_CHECK` | `crsi_kit/harness_eval.py` (6/6) + `tests/test_plan8_no_prose_audit.py` (balanced markers + all 7 numbered rules + byte/line budget ratchet) | Preserved 6/6 `evaluate_harness` and all 7 rules; added prose-bloat ratchet. |
| Active plan pointer & SIM ledger presence | `AGENTS.md` #4, `START_PROMPT.md` Box 0/2 | `ENFORCED_NEW_CHECK` | `tests/test_plan8_no_prose_audit.py` (`validate_plan_pointer_payload` + `sim_ledger.json`/`SIM_LEDGER.md`) | Verified deterministically. |
| `START_PROMPT.md` 5W1H Pre-Build Grill Check + Box 2b gist export tokens | `START_PROMPT.md` Box 0–2b | `REQUIRED_BY_TEST_CONTRACT` | `tests/test_v092_start_prompt_and_harness.py` (6 token assertions + `<=70` lines) | Left untouched (human copy-paste cheat sheet; 0 auto-injected per-turn tokens). |
| Behavioral workflow rules (orient, advise, snapshot/worktree, gist/convo distill, `CRSI-LEARNED-RULES`) | `AGENTS.md` #1–#4, #6–#7, `CRSI-LEARNED-RULES` | `BEHAVIORAL_PROSE` | Human/agent workflow + `harness_eval` guardrails | Tightened redundant parentheticals in `AGENTS.md`; collapsed `.agents/rules/crsi-sim.md` into a mandatory single-source-of-truth pointer to `AGENTS.md`. |

---

## 2. Blinded Ablation Design & Deterministic Mechanism-Test Results

### 2.1 Ablation Arms (Isolated Fixtures, Zero Live LLM Calls)
- **Variant X (Baseline Full — pre-8.5 `c7c0366`):** `AGENTS.md` (`34` L / `3,793` B) + `.agents/rules/crsi-sim.md` (`7` L / `522` B) + `START_PROMPT.md` (`50` L / `3,384` B).
- **Variant Y (Pruned Candidate — post-8.5 Option A):** Deduplicated `.agents/rules/crsi-sim.md` (`3` L / `269` B) + tightened `AGENTS.md` (`22` L / `2,769` B) + untouched `START_PROMPT.md` (`50` L / `3,384` B).

### 2.2 Measured Mechanism-Test Comparison (LF-Normalized UTF-8 Bytes)

| File / Metric | Variant X (Pre-8.5) | Variant Y (Post-8.5) | Delta |
| --- | --- | --- | --- |
| `AGENTS.md` (auto-injected) | `34` L / `3,793` B | `22` L / `2,769` B | `-12` L (`-35.3%`), `-1,024` B (`-27.0%`) |
| `.agents/rules/crsi-sim.md` (auto-injected) | `7` L / `522` B | `3` L / `269` B | `-4` L (`-57.1%`), `-253` B (`-48.5%`) |
| **Auto-injected subtotal** | **`41` L / `4,315` B** | **`25` L / `3,038` B** | **`-16` L (`-39.0%`), `-1,277` B (`-29.6%`)** |
| `START_PROMPT.md` (human copy-paste sheet) | `50` L / `3,384` B | `50` L / `3,384` B | `0` L, `0` B (untouched) |
| **Total standing instruction corpus** | **`91` L / `7,699` B** | **`75` L / `6,422` B** | **`-16` L (`-17.6%`), `-1,277` B (`-16.6%`)** |
| `estimated_tokens` (auto-injected, `ceil(bytes/4)`) | `1,079` | `760` | `-319` est. tokens / turn (`-29.6%`) |
| `actual_tokens` / `actual_cost_usd` | `null` | `null` | `null` (not collected) |
| `live_llm_compliance_delta` | `null` | `null` | `null` (not collected; requires paired live trial) |
| `evaluate_harness()` score & blocking failures | `6/6` (`1.000`, `0` blocking) | `6/6` (`1.000`, `0` blocking) | Exact parity |
| Exact duplicate non-header lines (`AGENTS.md` vs `crsi-sim.md`) | `4` restated rules | `0` duplicate lines | Eliminated |

### 2.3 Blinded Human-Review Protocol (Future Live Ablation Hook)
When evaluating further prose pruning in Plan 10/11 paired trials:
1. Present anonymized instruction packs (`Pack A` vs. `Pack B`) without filename/version labels.
2. Score each pack on: (a) trigger clarity, (b) ambiguity/omission risk, (c) operational completeness across the 7 workflow rules, and (d) per-turn token overhead.
3. Unblind only after scoring; retain further cuts only if compliance parity holds and `evaluate_harness()` remains `6/6`.

---

## 3. Guardrails & Verification Evidence
- **Zero production files modified:** `0` files touched under `crsi_kit/`.
- **No weakened gates:** All existing assertions in `tests/test_v092_start_prompt_and_harness.py`, `tests/test_hygiene.py`, and `eval_suite/eval.py` remain untouched and passing.
- **Frozen scope preserved:** `experiments/latent_bridge/`, `non_coder_pack/`, and `workflows/` untouched.
- **Reproducible test suite:** `tests/test_plan8_no_prose_audit.py` enforces the new deterministic checks and byte/line ratchets on every future `eval_suite/eval.py` run.
