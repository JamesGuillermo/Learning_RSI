"""Backward-compatibility re-export shim for crsi_kit.evaluator_contract (Plan 9 Phase 9.2)."""

from __future__ import annotations

from crsi_kit.evaluator_contract import (
    LEGACY_EVAL_DEPRECATION_WARNING as LEGACY_EVAL_DEPRECATION_WARNING,
    REQUIRED_FIELDS as REQUIRED_FIELDS,
    SCHEMA_VERSION as SCHEMA_VERSION,
    VALID_EVAL_ROLES as VALID_EVAL_ROLES,
    VALID_EVALUATOR_TYPES as VALID_EVALUATOR_TYPES,
    EvalResult as EvalResult,
    __all__ as __all__,
    _build_legacy_json_eval_result as _build_legacy_json_eval_result,
    _dedupe as _dedupe,
    _extract_failure_signatures as _extract_failure_signatures,
    _normalize_blocking_failures as _normalize_blocking_failures,
    _parse_legacy_eval_output as _parse_legacy_eval_output,
    _reject_non_finite_constant as _reject_non_finite_constant,
    is_eval_timeout as is_eval_timeout,
    parse_eval_output as parse_eval_output,
    validate_strict_eval_payload as validate_strict_eval_payload,
)
