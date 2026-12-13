"""Backward-compatibility re-export shim for crsi_kit.evaluator_contract (Plan 9 Phase 9.2)."""

from __future__ import annotations

from crsi_kit.evaluator_contract import (
    LEGACY_EVAL_DEPRECATION_WARNING,
    REQUIRED_FIELDS,
    SCHEMA_VERSION,
    VALID_EVAL_ROLES,
    VALID_EVALUATOR_TYPES,
    EvalResult,
    __all__,
    _build_legacy_json_eval_result,
    _dedupe,
    _extract_failure_signatures,
    _normalize_blocking_failures,
    _parse_legacy_eval_output,
    _reject_non_finite_constant,
    is_eval_timeout,
    parse_eval_output,
    validate_strict_eval_payload,
)
