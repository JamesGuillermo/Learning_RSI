# CRSI Strict Evaluator Result Contract (`crsi.eval.v1`)

> **Status:** Active Specification (Plan 1, Phase `1.1` — Human-Approved)
> **Authority:** [ADR 0001](adr/0001-trust-boundary.md) (Section 2.2) and [Plan 05 Master Backlog](plans/PLAN_05_LCOS_MASTER_BACKLOG.md) (Plan 1)
> **Scope:** All `crsi-kit` evaluator integrations, `crsi-run` verification gates, and scaffolded evaluator templates.

---

## 1. Purpose

In `crsi-kit`, an evaluator acceptance must mean **"declared independent checks passed"** — never **"the subprocess exited with code 0."**

This document specifies the strict, versioned JSON contract (`crsi.eval.v1`), fail-closed validation rules, gate-authority constraints, and the time-bounded `--legacy-eval` migration policy.

---

## 2. Strict JSON Schema (`crsi.eval.v1`)

An evaluator running in strict mode (the default) MUST emit **exactly one** RFC 8259 JSON object on `stdout` (optional surrounding whitespace allowed).

### 2.1 Required Fields

| Field | Type | Constraints | Description |
| --- | --- | --- | --- |
| `schema` | `string` | Exact match `"crsi.eval.v1"` | Contract version identifier. |
| `score` | `number` | Finite JSON number (`int \| float`, strictly NOT `bool`, no `NaN`/`Infinity`) in `[0.0, 1.0]` | Normalized aggregate evaluation score. |
| `passed` | `boolean` | Strict JSON `true` or `false` (NOT integer `0`/`1`) | Overall pass/fail verdict of the evaluator. |
| `evaluator_type` | `string` | Enum: `"deterministic"`, `"human"`, `"llm_judge"` | Trust class of the evaluator producing the verdict. |
| `eval_role` | `string` | Enum: `"dev_signal"`, `"held_out"` | Role of the benchmark/check in the evaluation protocol. |
| `checks` | `array<object>` | Non-empty list (`len >= 1`) | Individual check outcomes backing the verdict. |
| `blocking_failures` | `array<string>` | List of non-empty strings (may be `[]`) | Hard-gate failure tags that force rejection regardless of score. |
| `summary` | `string` | Non-empty trimmed string | Concise human-readable summary of the run. |

### 2.2 `checks[]` Item Schema

Each element in `checks` MUST be a JSON object with:

| Field | Type | Required | Constraints |
| --- | --- | --- | --- |
| `name` | `string` | Yes | Non-empty trimmed check identifier. |
| `passed` | `boolean` | Yes | Strict JSON `true` or `false`. |
| `detail` | `string` | Yes | Human-readable detail string (may be empty `""`). |
| `blocking` | `boolean` | No | Strict JSON `bool` (defaults to `false`). If `true` and `passed` is `false`, `blocking_failures` MUST be non-empty. |

### 2.3 Optional Extension Fields

Evaluators may include additional metadata fields (for example: `mode`, `failures`, `metrics`, `duration_ms`, `passed_checks`, `total_checks`) for diagnostics or reporting. Extension fields MUST NOT override or contradict required fields.

### 2.4 Canonical Examples

#### Passing Deterministic Payload (`exit_code = 0`)

```json
{
  "schema": "crsi.eval.v1",
  "score": 1.0,
  "passed": true,
  "evaluator_type": "deterministic",
  "eval_role": "dev_signal",
  "checks": [
    {"name": "py_compile", "passed": true, "detail": "compiled 24 files"},
    {"name": "privacy_hygiene", "passed": true, "detail": "passed", "blocking": true},
    {"name": "unit_tests", "passed": true, "detail": "120 passed"}
  ],
  "blocking_failures": [],
  "summary": "3/3 deterministic checks passed (score=1.000)"
}
```

#### Failing Deterministic Payload (`exit_code = 1`)

```json
{
  "schema": "crsi.eval.v1",
  "score": 0.6667,
  "passed": false,
  "evaluator_type": "deterministic",
  "eval_role": "held_out",
  "checks": [
    {"name": "py_compile", "passed": true, "detail": "ok"},
    {"name": "privacy_hygiene", "passed": false, "detail": "leaked path detected", "blocking": true},
    {"name": "unit_tests", "passed": true, "detail": "ok"}
  ],
  "blocking_failures": ["privacy_hygiene_failed"],
  "summary": "2/3 checks passed; blocked by privacy_hygiene_failed"
}
```

---

## 3. Fail-Closed Parsing & Validation Rules

In strict mode, any violation below MUST **fail closed** (verdict `Rejected`, score coerced to `0.0`, machine-readable code appended to `blocking_failures`):

| Rule | Failure Condition | Rejection Code |
| --- | --- | --- |
| **Single JSON Object** | Empty `stdout`, malformed JSON, non-object top-level JSON (`[]`, primitive), leading/trailing non-JSON text, or multiple JSON objects in `stdout` (including newline-delimited JSON smuggling). | `invalid_eval_json` / `multiple_json_objects` |
| **Schema Version** | Missing `schema` or `schema != "crsi.eval.v1"`. | `invalid_schema_version` |
| **Required Fields** | Any required field missing or wrong JSON type (including boolean `score` or integer `passed`). | `missing_required_field` / `invalid_field_type` |
| **Finite Bounded Score** | `NaN`, `Infinity`, `-Infinity`, `< 0.0`, or `> 1.0`. | `invalid_score` |
| **Valid Enums** | `evaluator_type` not in `{"deterministic", "human", "llm_judge"}` or `eval_role` not in `{"dev_signal", "held_out"}`. | `invalid_evaluator_type` / `invalid_eval_role` |
| **Non-Empty Checks** | `checks` is empty or any item violates the `checks[]` schema. | `invalid_checks` |
| **Nonzero Exit Code** | Subprocess `exit_code != 0` ALWAYS fails closed; if payload also claims `passed: true`, reject as contradiction. | `nonzero_exit_code` / `contradictory_exit_code` |
| **Contradictory `passed: true`** | `passed == true` while `blocking_failures` is non-empty, OR any check has `passed == false`, OR `score <= 0.0`, OR `exit_code != 0`. | `contradictory_eval_payload` |
| **Contradictory `passed: false`** | `passed == false` while `score == 1.0`, `blocking_failures == []`, and every check has `passed == true`. | `contradictory_eval_payload` |
| **Unreported Blocking Check** | Any check has `blocking == true` and `passed == false` while `blocking_failures` is empty. | `contradictory_blocking_failures` |
| **No Exit-0 Fallback** | `exit_code == 0` with absent or non-JSON `stdout` is NEVER treated as `score = 1.0`. | `missing_eval_payload` |

---

## 4. Gate Authority Rules (`evaluator_type` and `eval_role`)

1. **Deterministic Gate Authority:**
   - Default `crsi-run` gates require `evaluator_type == "deterministic"`.
   - An evaluator with `evaluator_type == "llm_judge"` MUST be **Rejected** (`llm_judge_cannot_satisfy_deterministic_gate`) if it attempts to satisfy a deterministic gate.
   - `evaluator_type == "human"` is permitted only when the gate explicitly authorizes human sign-off.
2. **Evaluation Role Separation (`eval_role`):**
   - `"dev_signal"` indicates development/iterative checks (e.g., local unit tests, pre-flight checks).
   - `"held_out"` indicates held-out benchmark or verification suites.
   - Downstream telemetry and SIM ledger entries MUST preserve `eval_role` without upgrading `"dev_signal"` to `"held_out"`.

---

## 5. Legacy Compatibility Mode (`--legacy-eval`) & Migration Window

Per [ADR 0001](adr/0001-trust-boundary.md):

1. **Default Behavior (Strict Immediately):** Strict `crsi.eval.v1` parsing is the default immediately upon Phase `1.2` implementation for all new and updated projects.
2. **Explicit Opt-In Only:** Legacy parsing — unversioned JSON containing `"score"`, `CRSI_SCORE=<float>` stdout markers, or `exit_code == 0 -> 1.0` fallback — is disabled by default and available **only** when the caller explicitly passes `--legacy-eval`.
3. **Mandatory Deprecation Warning:** Whenever `--legacy-eval` is used, `crsi-kit` MUST emit a visible deprecation warning to `stderr` and record a legacy-mode marker in run logs/status output:
   > `WARNING: --legacy-eval is deprecated and will be removed in v0.11.0. Upgrade your evaluator to emit crsi.eval.v1 JSON (see docs/EVALUATOR_CONTRACT.md).`
4. **Time-Bounded Migration Window:** `--legacy-eval` is retained for **1 minor release** (`v0.10.x` deprecation window) and scheduled for removal in `v0.11.0`.
5. **Self-Evaluator Transition Note:** `eval_suite/eval.py` currently emits legacy unversioned JSON with an integer `"passed"` count. It will be upgraded to emit `crsi.eval.v1` (`"passed": bool` plus optional `"passed_checks"` / `"total_checks"`) during Phases `1.2`–`1.3`.
