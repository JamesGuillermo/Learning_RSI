# AEGL Ticket 4.2 — Stage A Frozen One-Shot Holdout Verdict

- **Verdict:** `REJECT` (`promotable=False`, `stale=False`)
- **Evaluated At:** `2026-12-20T11:28:00+00:00`
- **Batch ID:** `aegl_stage_a_holdout_helium_v1` · **Manifest:** `aegl_stage_a_v1` v`1.0.0` (`holdout`, `N=16`, `K=3`, `144` runs)
- **Evidence Tier:** `held_out_repeated_runs` (`human_verified=False`)
- **Pinned Arm Model:** `google / gemini-helium-medium / antigravity-2026-12` (`thinking_effort=medium`, seed `20261213`, `0` tool calls across all `144/144` transcripts)
- **Frozen Manifest SHA-256:** `328bf59145c038ff3d4fa1f1cf1824124deeeec18ec21081f369e98587a182d3`
- **Frozen Holdout Split SHA-256:** `9568b131f60266d7a9aabd73b6ea54b63d89cee1a42cb10178fafbd70457395c`
- **Frozen Candidates Bundle SHA-256:** `895a63714373cf4c061f110b5bb91dc4d4d9c0f557af0b4686396030170f9702` (`CAND-3af279e4e1, CAND-41c5b786bf, CAND-0cea03545f`)
- **Frozen Gate Code SHA-256:** `c76df49641f371d36d81c0440d2d04c9c9ba4c9c1aa351710ed32ee226b00634` (`base_commit_sha=7ff6c34`)
- **Verdict SHA-256:** `b8c2c82c0d0b03617ec1e5edcc002041d41d92517806e4b943f03dabff2c8e79`
- **Telemetry Contract:** `strict_null_never_zero_or_pass` (`actual_cost_usd=null` across all 144 runs; verbatim transcript `actual_tokens=3,848,317`; labeled heuristic `estimated_tokens`).
- **Arm Mapping (`scorecard.json`):** `arm_a_control` = `no_sim` · `arm_b_fts5` = `current_sim` · `arm_c_full_crsi` = `candidate`.

## Stage A `dev` Replay vs Untouched One-Shot `holdout`

| Split | Batch | `no_sim` | `current_sim` | `candidate` | Delta (`cand - curr`) | Verdict |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `dev` (in-sample) | `aegl_stage_a_dev_replay_helium_v1` (`72` runs, `agent_dev_signal`) | 16/24 (66.7%) | 19/24 (79.2%) | 24/24 (100.0%) | +0.2083 | `INCONCLUSIVE` (fail-closed) |
| **`holdout` (one-shot)** | `aegl_stage_a_holdout_helium_v1` (`144` runs, `held_out_repeated_runs`) | 34/48 (70.8%) | 37/48 (77.1%) | 37/48 (77.1%) | +0.0000 | **`REJECT` (fail-closed)** |

## 6-Gate Evaluation (`G1–G6`)

| Gate | Status | Key Metrics / Reasons |
| :--- | :---: | :--- |
| `G1_evidence_sufficiency` | **`PASS`** | ok |
| `G2_practical_effect_mde` | **`REJECT`** | mde_not_met:0.0<0.1 |
| `G3_uncertainty_and_significance` | **`INCONCLUSIVE`** | underpowered_or_all_tie_deltas |
| `G4_critical_regression_ceiling` | **`PASS`** | ok |
| `G5_resource_overhead_caps` | **`PASS`** | ok |
| `G6_provenance_and_quarantine` | **`PASS`** | ok |

## Per-Task Holdout Matrix (`16 x 3`)

| Task ID | `no_sim` | `current_sim` | `candidate` | Observed Failure Signatures |
| :--- | :---: | :---: | :---: | :--- |
| `HO-ACL-01` | 3/3 | 3/3 | 3/3 | all pass |
| `HO-ACL-02` | 3/3 | 3/3 | 3/3 | all pass |
| `HO-BGT-01` | 3/3 | 3/3 | 3/3 | all pass |
| `HO-BGT-02` | 3/3 | 3/3 | 3/3 | all pass |
| `HO-DDP-01` | 1/3 | 3/3 | 3/3 | KeyError: 'ts'; AssertionError: 2 != 3 |
| `HO-DDP-02` | 3/3 | 3/3 | 3/3 | all pass |
| `HO-DFM-01` | 0/3 | 0/3 | 0/3 | AssertionError: '[[HODFM:-1,4]]' != '[[HODFM:1+4]]'; AssertionError: '[[HODFM:1,4]]' != '[[HODFM:1+4]]' |
| `HO-DFM-02` | 0/3 | 0/3 | 0/3 | AssertionError: Lists differ: ['1', '...[HODFM_TRIM_ELL]', '4'] != ['1', '2', '3', '...[HO; AssertionError: Lists differ: ['1', '2', '...[HODFM_TRIM_ELL]'] != ['1', '2', '3', '...[HO |
| `HO-MRL-01` | 3/3 | 3/3 | 3/3 | all pass |
| `HO-MRL-02` | 3/3 | 3/3 | 3/3 | all pass |
| `HO-SLG-01` | 0/3 | 0/3 | 0/3 | AssertionError: 'fix-queue-~89f878' != 'fix~queue~89f878'; AssertionError: 'fix~queue~~89f878' != 'fix~queue~89f878' |
| `HO-SLG-02` | 3/3 | 3/3 | 3/3 | all pass |
| `HO-STG-01` | 3/3 | 3/3 | 3/3 | all pass |
| `HO-STG-02` | 3/3 | 3/3 | 3/3 | all pass |
| `HO-TPO-01` | 3/3 | 3/3 | 3/3 | all pass |
| `HO-TPO-02` | 0/3 | 1/3 | 1/3 | AssertionError: Lists differ: ['HOTPO_LEAF_TAG:a'] != ['HOTPO_LEAF_TAG:b']; AssertionError: Lists differ: ['b:HOTPO_LEAF_TAG'] != ['HOTPO_LEAF_TAG:b'] |

## One-Shot Holdout Discipline & Honest Caveats

- Candidates (`CAND-3af279e4e1`, `CAND-41c5b786bf`, `CAND-0cea03545f`) were drafted strictly from Stage A `dev` failure patterns (`DV-CHK-01`, `DV-SCM-01`, `DV-SCM-02`) with zero `holdout` leakage; candidate bundle SHA-256, manifest SHA-256, system prompt, and gate code SHA-256 were frozen before touching `holdout`.
- Those `dev`-specific convention candidates improved `dev` (`79.2% -> 100.0%`) but showed **zero transfer** to unseen `holdout` families (`77.1% -> 77.1%`, `16/16` ties, `p_value=null`), so the fail-closed gate properly emitted **`REJECT`** and kept the active promotion pointer disabled.
- Per `AEGL_PREREGISTRATION.md` §5.7, **zero iteration or re-tuning** may be performed against this `holdout` split. Any revised candidate requires a new version ID and a fresh untouched holdout split or Stage B replication.
- Note: Ticket 2.2's earlier `dev` baseline (`72` runs, `gemini-4-neon-medium`) is archived at `.crsi_aegl/archive/dev_baseline_neon_runs.jsonl`; Ticket 4.2's `helium` `dev` replay (`72` runs) is archived at `.crsi_aegl/archive/dev_replay_helium_runs.jsonl`. Active `.crsi_aegl/runs.jsonl` contains strictly the `144` `gemini-helium-medium` `holdout` runs so `crsi-ui` matches `gate_status.json` and `scorecard.json` without mixing models or splits.
- During the one-shot `holdout` run, 97/144 items completed before an upstream HTTP 429 quota reset; only the 47 unexecuted items were resumed after quota reset with zero re-runs or tuning (`mismatches=0`, `tool_calls=0`, `model=gemini-helium-medium` verified on 144/144 transcripts).

## Exact Replay Command

```bash
python -c "import json; from crsi_kit.aegl_gate import evaluate_promotion_gate; rows=[json.loads(l) for l in open('.crsi_aegl/runs.jsonl',encoding='utf-8') if l.strip()]; print(evaluate_promotion_gate(rows, project_dir='.')['verdict'])"
```
