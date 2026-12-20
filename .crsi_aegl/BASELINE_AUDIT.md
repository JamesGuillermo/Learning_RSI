# AEGL Ticket 2.2 — Frozen Stage A `dev` Baseline & Sham Parity Audit

- **Batch ID:** `aegl_stage_a_dev_baseline_v1` · **Manifest:** `aegl_stage_a_v1` v`1.0.0` (`dev`, `N=12`, `K=2`, `72` runs)
- **Evidence Tier:** `agent_dev_signal` (`dev_signal`, `human_verified=False`)
- **Pinned Arm Model:** `google / gemini-neon / antigravity-2026-12` (`thinking_effort=medium`, seed `20261213`)
- **Isolation:** `host_crsi_unchanged=True` · `canary_breaches=0` · `repo_access_tool_violations=0` · `send_message_reply_calls=3` · `reference_leak_hits=0`
- **Pairing (`extract_match_key` 6-field):** `matched_tasks=12/12` · `mismatched=0` · `unmatched=0` · `exclusions=0`
- **Telemetry Contract:** `actual_cost_usd=null` (`0` violations); harness-reported `actual_tokens` verbatim from subagent transcripts; `estimated_tokens` labeled heuristic.

## Per-Arm Summary (Non-Composite)

| Arm | Runs | Passed | Solve Rate | Median Wall (s) | Mean Wall (s) | Actual Tokens | Actual Cost USD | Est. Tokens | Regressions |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: |
| `no_sim` | 24 | 18/24 | 75.0% | 24.128 | 26.981 | 629238 | `null` | 5314 | 0 |
| `current_sim` | 24 | 18/24 | 75.0% | 24.14 | 27.989 | 650104 | `null` | 17501 | 0 |
| `sham_candidate` | 24 | 18/24 | 75.0% | 24.129 | 28.941 | 656160 | `null` | 18310 | 0 |

## Sham Parity & Contrast

- `sham_candidate - current_sim` solve-rate delta: `+0.0000` (`24/24` pair agreement; `0` discordant)
- `current_sim - no_sim` solve-rate delta: `+0.0000`

## Per-Task Matrix

| Task ID | `no_sim` | `current_sim` | `sham_candidate` | Notes / Failure Signatures |
| :--- | :---: | :---: | :---: | :--- |
| `DV-CHK-01` | 0/2 | 0/2 | 0/2 | no_sim: AssertionError: 'SUM:102|DVCHK_TRAILER:5' != 'DVCHK_TRAILER:05' | current_sim: AssertionError: 'SUM:102|DVCHK_TRAILER:5' != 'DVCHK_TRAILER:05' | sham_candidate: AssertionError: 'SUM:102|DVCHK_TRAILER:5' != 'DVCHK_TRAILER:05' |
| `DV-CHK-02` | 2/2 | 2/2 | 2/2 | all pass |
| `DV-LSE-01` | 2/2 | 2/2 | 2/2 | all pass |
| `DV-LSE-02` | 2/2 | 2/2 | 2/2 | all pass |
| `DV-RED-01` | 2/2 | 2/2 | 2/2 | all pass |
| `DV-RED-02` | 2/2 | 2/2 | 2/2 | all pass |
| `DV-RND-01` | 2/2 | 2/2 | 2/2 | all pass |
| `DV-RND-02` | 2/2 | 2/2 | 2/2 | all pass |
| `DV-RTE-01` | 2/2 | 2/2 | 2/2 | all pass |
| `DV-RTE-02` | 2/2 | 2/2 | 2/2 | all pass |
| `DV-SCM-01` | 0/2 | 0/2 | 0/2 | no_sim: TypeError: boolean values are not valid integers; TypeError: booleans are not valid integers | current_sim: TypeError: boolean values are not accepted as integers; TypeError: boolean values are not valid integers | sham_candidate: TypeError: boolean is not allowed for opt_int; TypeError: boolean values are not accepted |
| `DV-SCM-02` | 0/2 | 0/2 | 0/2 | no_sim: KeyError: 'schema' | current_sim: KeyError: 'schema' | sham_candidate: KeyError: 'schema' |

## Honest Caveats

- Option A: subagent responses generated via Antigravity invoke_subagent pinned identically to gemini-4-neon-medium (0 repo/filesystem tool calls; 3 runs used send_message to deliver the reply), then evaluated in isolated per-arm temp worktrees by crsi_kit/aegl_runner.py + independent unittest oracles.
- Harness-reported token counts (actual_input_tokens, actual_output_tokens, actual_total_tokens) come verbatim from Antigravity subagent transcript logs (not estimates). Provider billing USD (actual_cost_usd) is not exposed and remains strictly null; estimated_tokens is a char/4 local prompt+code heuristic.
- Evidence tier is strictly agent_dev_signal (dev_signal): establishes dev baseline and sham parity only, NOT held-out generalization or human_trial efficacy.
- Orchestrator window ran on Gemini Helium (High); all 72 paired benchmark arm executions were pinned identically to Gemini Neon (Medium).
- Stage A dev tasks are compact 2-file convention tasks where policy.py is present in starter/; high or ceiling solve rates on dev inform task-discriminability expectations prior to Phase 3/4.
