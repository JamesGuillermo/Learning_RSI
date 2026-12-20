# Plan 10, Phase 10.4 — Automated Blinded Rubric Audit Report

- **Provenance Badge:** `Automated Blinded Audit` (`evidence_tier = "independent_agent_qa"`)
- **Scoring Actor:** `automated_rubric_auditor` (`human_verified = false`, `human_scoring_status = "pending"`)
- **Source Packet:** `plan10_blind_packet.json` (`30` items, `seed = 20261213`, `packet_sha256 = d0330268ed856c7e...`, source `evidence_tier = "mechanism_test"`)
- **Blinding Integrity:** `0` tool calls by either auditor (inline-only blinded packet), `0` arm-identity leaks detected, key opened strictly post-sealing; original pending human artifacts untouched.
- **Independent Auditors:** `auto_auditor_a` (`gemini-4-neon-medium`) & `auto_auditor_b` (`gemini-4-helium-medium`)
- **Honesty Caveat:** NOT a human trial (`NEVER human_trial`). Because `plan10_blind_packet.json` carries summary-only `deterministic_facts` (`model_rationale = null`, no raw patch text), `evidence_use`, `maintainability`, and `causal_explanation` are strictly preserved as `"not_assessable"` (`mean = null`), never coerced to `0` or `"pass"`.

## Inter-Rater Agreement (2 Isolated Automated Auditors)

| Dimension | Total | Exact Match | Exact Rate | Within-1 | Score Disagreements | Major (>=2) | Assessability Disagreements |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `correctness` | 30 | 30 | 1.0000 | 1.0000 | 0 | 0 | 0 |
| `evidence_use` | 30 | 30 | 1.0000 | `null` | 0 | 0 | 0 |
| `maintainability` | 30 | 30 | 1.0000 | `null` | 0 | 0 | 0 |
| `causal_explanation` | 30 | 30 | 1.0000 | `null` | 0 | 0 | 0 |
| **Overall** | **120** | **120** | **1.0000** | **1.0000** | **0** | **0** | **0** |

- **Disagreement Items:** `0`

## Unblinded Per-Arm Rubric Summary (Dual-Rater Aggregate; `n = 20` ratings / arm)

| Arm | `correctness` (assessed / NA / mean) | `evidence_use` (assessed / NA / mean) | `maintainability` (assessed / NA / mean) | `causal_explanation` (assessed / NA / mean) |
| :--- | :---: | :---: | :---: | :---: |
| `arm_a_control` | 20 / 0 / 1.00 | 0 / 20 / `null` | 0 / 20 / `null` | 0 / 20 / `null` |
| `arm_b_fts5` | 20 / 0 / 2.60 | 0 / 20 / `null` | 0 / 20 / `null` | 0 / 20 / `null` |
| `arm_c_full_crsi` | 20 / 0 / 5.00 | 0 / 20 / `null` | 0 / 20 / `null` | 0 / 20 / `null` |

## Sealed Artifacts

- `plan10_auto_qa_sheet_a.json` (sealed pre-unblinding; leak-free)
- `plan10_auto_qa_sheet_b.json` (sealed pre-unblinding; leak-free)
- `plan10_p10_4_automated_qa_summary.json` (`evidence_tier = "independent_agent_qa"`, `human_scoring_status = "pending"`)
- Original `plan10_blind_packet.json`, `plan10_blind_key.json`, and `plan10_blind_score_template.json` remain unmodified.
