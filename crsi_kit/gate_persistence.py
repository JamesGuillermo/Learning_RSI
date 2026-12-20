"""Gate verdict evaluation and SIM ledger/event persistence boundary.

Canonical Plan 9 Phase 9.4 subsystem extracted from ``crsi_kit.loop_runner``.
Separates pure, side-effect-free gate/verdict evaluation (Section 1) from
SIM ledger writes, decision event emission, global lesson logging, and
optional sync bundle export (Section 2).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

from crsi_kit.evaluator_contract import EvalResult
from crsi_kit.events import emit_event
from crsi_kit.sim_store import append_entry, record_global_lesson

VALID_GATES = ("auto", "improve", "no-regress")

__all__ = [
    "DecisionContext",
    "GateVerdict",
    "VALID_GATES",
    "_fast_eval_regressed",
    "_resolve_gate",
    "assess_integrity_tamper",
    "build_fast_short_circuit_notes",
    "build_full_decision_notes",
    "evaluate_gate_verdict",
    "persist_fast_short_circuit_rejection",
    "persist_full_eval_decision",
    "persist_tamper_rejection",
]


# =============================================================================
# Section 1: Pure Gate & Verdict Evaluation (zero I/O)
# =============================================================================


@dataclass(frozen=True)
class GateVerdict:
    """Immutable outcome of applying a selection gate to a candidate EvalResult."""

    passed_gate: bool
    verdict: str
    improved: bool
    has_blocking: bool
    effective_gate: str


@dataclass(frozen=True)
class DecisionContext:
    """Shared cycle metadata passed across the gate -> persistence boundary."""

    root: Path
    ledger_path: Path
    problem_id: str
    stack_tags: list[str] | None
    model: str
    context: str
    target_display: str
    rationale: str
    predicted_outcome: str
    baseline_score: float
    effective_gate: str
    changed_count: int
    total_lines_added: int
    total_lines_removed: int
    unexpected_changes: dict[str, list[str]]
    recovery_summary: dict[str, Any]
    global_log: bool = True
    home_dir: str | Path | None = None
    auto_export: bool = False
    emit_aegl_candidate: bool = False
    append_entry_fn: Callable[..., dict[str, Any]] = append_entry
    emit_event_fn: Callable[..., Any] = emit_event
    record_global_lesson_fn: Callable[..., Any] = record_global_lesson


def _resolve_gate(gate: str, allow_tie: bool, baseline_score: float, baseline_exit_code: int) -> str:
    if gate not in VALID_GATES:
        raise ValueError(f"Invalid gate '{gate}'. Must be one of: {', '.join(VALID_GATES)}")
    if allow_tie:
        return "no-regress"
    if gate == "auto":
        return "no-regress" if (baseline_score >= 1.0 and baseline_exit_code == 0) else "improve"
    return gate


def _fast_eval_regressed(
    fast_res: EvalResult,
    baseline_score: float | None,
    baseline_exit_code: int | None,
    baseline_blocking: list[str] | None = None,
) -> bool:
    """Return True if Tier 1 fast eval introduced a regression or triggered any mandatory blocking failure."""
    _ = baseline_blocking  # Mandatory blocking failures ALWAYS block regardless of baseline.
    if fast_res.blocking_failures:
        return True
    if baseline_score is None:
        return fast_res.exit_code != 0 or fast_res.score < 1.0
    return fast_res.score < float(baseline_score) or (baseline_exit_code == 0 and fast_res.exit_code != 0)


def evaluate_gate_verdict(candidate: EvalResult, baseline_score: float, effective_gate: str) -> GateVerdict:
    """Pure gate evaluation: map candidate EvalResult + baseline + gate to a GateVerdict."""
    if effective_gate not in ("improve", "no-regress"):
        raise ValueError(f"Invalid effective gate '{effective_gate}'. Must be 'improve' or 'no-regress'.")
    improved = candidate.score >= baseline_score if effective_gate == "no-regress" else candidate.score > baseline_score
    has_blocking = bool(candidate.blocking_failures)
    passed_gate = improved and candidate.exit_code == 0 and not has_blocking and candidate.passed is not False
    return GateVerdict(
        passed_gate=passed_gate,
        verdict="Accepted" if passed_gate else "Rejected",
        improved=improved,
        has_blocking=has_blocking,
        effective_gate=effective_gate,
    )


def assess_integrity_tamper(
    changed_evaluators: Iterable[str],
    changed_tests: Iterable[str],
    *,
    allow_eval_change: bool,
) -> dict[str, Any]:
    """Pure assessment of unauthorized evaluator/test modifications."""
    eval_list = list(changed_evaluators)
    test_list = list(changed_tests)
    tampered_evaluators = [] if allow_eval_change else eval_list
    tampered_tests = [] if allow_eval_change else test_list
    tampered_all = sorted(set(tampered_evaluators + tampered_tests))
    eval_changed = bool(allow_eval_change and (eval_list or test_list))
    block_tags = (
        (["evaluator_tampered"] if tampered_evaluators else [])
        + (["test_tampered"] if tampered_tests else [])
    )
    violation_label = (
        "Evaluator/test integrity violation" if tampered_tests else "Evaluator integrity violation"
    )
    tamper_list = ", ".join(tampered_all)
    tamper_summary = (
        f"{violation_label}: unauthorized modification to {tamper_list}" if tampered_all else ""
    )
    return {
        "tampered_evaluators": tampered_evaluators,
        "tampered_tests": tampered_tests,
        "tampered_all": tampered_all,
        "eval_changed": eval_changed,
        "block_tags": block_tags,
        "violation_label": violation_label,
        "tamper_list": tamper_list,
        "tamper_summary": tamper_summary,
    }


def _flatten_unexpected_changes(unexpected_changes: dict[str, list[str]]) -> list[str]:
    return (
        list(unexpected_changes.get("modified", []))
        + list(unexpected_changes.get("created", []))
        + list(unexpected_changes.get("deleted", []))
    )


def build_fast_short_circuit_notes(
    effective_gate: str,
    blocking_failures: list[str],
    unexpected_changes: dict[str, list[str]],
) -> str:
    """Build deterministic SIM ledger notes for a Tier 1 fast-eval short-circuit rejection."""
    notes = [
        f"Short-circuited at Tier 1 fast eval (skipped full eval; gate={effective_gate}). Auto-reverted to snapshot."
    ]
    if blocking_failures:
        notes.append(f"Blocked by critical failure(s): {', '.join(blocking_failures)}.")
    unexpected_flat = _flatten_unexpected_changes(unexpected_changes)
    if unexpected_flat:
        notes.append(
            f"Warning: non-target files changed ({', '.join(unexpected_flat[:5])}) and were not in --target backup."
        )
    return " ".join(notes)


def build_full_decision_notes(
    effective_gate: str,
    reverted: bool,
    blocking_failures: list[str],
    unexpected_changes: dict[str, list[str]],
    *,
    eval_changed: bool = False,
    changed_evaluators: Iterable[str] = (),
    changed_tests: Iterable[str] = (),
) -> str:
    """Build deterministic SIM ledger notes for a full-evaluator Accepted/Rejected decision."""
    notes_parts = [
        f"Auto-reverted to snapshot (gate={effective_gate})."
        if reverted
        else f"Kept candidate edit (gate={effective_gate})."
    ]
    if blocking_failures:
        notes_parts.append(f"Blocked by critical failure(s): {', '.join(blocking_failures)}.")
    unexpected_flat = _flatten_unexpected_changes(unexpected_changes)
    if unexpected_flat:
        notes_parts.append(
            f"Warning: non-target files changed ({', '.join(unexpected_flat[:5])}) and were not in --target backup."
        )
    if eval_changed:
        all_eval_changed = sorted(set(list(changed_evaluators) + list(changed_tests)))
        notes_parts.append(f"[eval_changed=true: {', '.join(all_eval_changed)}]")
    return " ".join(notes_parts)


# =============================================================================
# Section 2: Persistence Boundary (SIM ledger, events, global lesson, sync)
# =============================================================================


def _persist_decision(
    ctx: DecisionContext,
    *,
    observed_outcome: str,
    candidate_score: float,
    verdict: str,
    notes: str,
    eval_duration_ms: int,
    eval_exit_code: int | None,
    reverted: bool,
    failure_signatures: list[str],
    blocking_failures: list[str],
    event_type: str,
    event_message_fn: Callable[[dict[str, Any]], str],
    event_status: str,
    event_extra: dict[str, Any],
    result_extra: dict[str, Any],
) -> dict[str, Any]:
    """Commit SIM entry, emit decision event, record global lesson, and optionally export sync bundle."""
    entry = ctx.append_entry_fn(
        ctx.ledger_path,
        {
            "problem_id": ctx.problem_id,
            "stack_tags": ctx.stack_tags or [],
            "model": ctx.model,
            "context": ctx.context,
            "target": ctx.target_display,
            "rationale": ctx.rationale,
            "predicted_outcome": ctx.predicted_outcome,
            "observed_outcome": observed_outcome,
            "baseline_score": ctx.baseline_score,
            "candidate_score": candidate_score,
            "verdict": verdict,
            "notes": notes,
            "eval_duration_ms": eval_duration_ms,
            "eval_exit_code": eval_exit_code,
            "gate": ctx.effective_gate,
            "reverted": reverted,
            "files_changed": ctx.changed_count,
            "lines_added": ctx.total_lines_added,
            "lines_removed": ctx.total_lines_removed,
            "failure_signatures": failure_signatures,
            "blocking_failures": blocking_failures,
        },
    )
    event_data = {
        "id": entry["id"],
        "problem_id": ctx.problem_id,
        "verdict": verdict,
        "reverted": reverted,
        "gate": ctx.effective_gate,
        "baseline_score": ctx.baseline_score,
        "candidate_score": candidate_score,
        "score_delta": entry["score_delta"],
        "target": ctx.target_display,
        "rationale": ctx.rationale,
        **event_extra,
        "recovery_summary": ctx.recovery_summary,
    }
    ctx.emit_event_fn(
        ctx.root,
        "decision",
        event_type,
        event_message_fn(entry),
        status=event_status,
        data=event_data,
    )
    recorded = ctx.record_global_lesson_fn(entry, home_dir=ctx.home_dir) if ctx.global_log else None
    result: dict[str, Any] = {
        "verdict": verdict,
        "gate": ctx.effective_gate,
        "reverted": reverted,
        "baseline_score": ctx.baseline_score,
        "candidate_score": candidate_score,
        "score_delta": entry["score_delta"],
        "unexpected_changes": ctx.unexpected_changes,
        "recovery_summary": ctx.recovery_summary,
        "blocking_failures": blocking_failures,
        **result_extra,
        "global_lesson_recorded": recorded is not None,
        "sim_entry": entry,
    }
    if ctx.auto_export:
        from crsi_kit.workspace_sync import export_sync_bundle

        result["sync_export"] = export_sync_bundle(ctx.ledger_path)
    if ctx.emit_aegl_candidate:
        from crsi_kit.aegl_candidates import emit_post_task_candidate

        try:
            result["aegl_candidate"] = emit_post_task_candidate(ctx.root, entry)
        except ValueError as exc:
            result["aegl_candidate_skipped"] = str(exc)
    return result


def persist_tamper_rejection(
    ctx: DecisionContext,
    *,
    tamper_assessment: dict[str, Any],
) -> dict[str, Any]:
    """Persist an integrity-tamper rejection to SIM, events, and optional global/sync stores."""
    tampered_all = tamper_assessment["tampered_all"]
    tampered_tests = tamper_assessment["tampered_tests"]
    tamper_list = tamper_assessment["tamper_list"]
    violation_label = tamper_assessment["violation_label"]
    block_tags = tamper_assessment["block_tags"]

    return _persist_decision(
        ctx,
        observed_outcome=tamper_assessment["tamper_summary"],
        candidate_score=0.0,
        verdict="Rejected",
        notes=(
            f"Auto-reverted to snapshot ({violation_label.lower()}: {tamper_list}). "
            "Pass --allow-eval-change explicitly if updating evaluator scripts or existing tests is intentional."
        ),
        eval_duration_ms=0,
        eval_exit_code=None,
        reverted=True,
        failure_signatures=block_tags,
        blocking_failures=block_tags,
        event_type="rejected",
        event_message_fn=lambda e: f"{e['id']} Rejected (integrity tampered: {tamper_list}) for {ctx.problem_id}",
        event_status="rejected",
        event_extra={"evaluator_tampered": tampered_all, "test_tampered": tampered_tests},
        result_extra={"evaluator_tampered": tampered_all, "test_tampered": tampered_tests},
    )


def persist_fast_short_circuit_rejection(
    ctx: DecisionContext,
    *,
    fast_res: EvalResult,
    fast_cache_hit: bool,
    exec_policy: dict[str, Any],
) -> dict[str, Any]:
    """Persist a Tier 1 fast-eval short-circuit rejection to SIM, events, and optional global/sync stores."""
    return _persist_decision(
        ctx,
        observed_outcome=f"[Tier 1 fast eval] {fast_res.summary}",
        candidate_score=fast_res.score,
        verdict="Rejected",
        notes=build_fast_short_circuit_notes(
            ctx.effective_gate, fast_res.blocking_failures, ctx.unexpected_changes
        ),
        eval_duration_ms=fast_res.duration_ms,
        eval_exit_code=fast_res.exit_code,
        reverted=True,
        failure_signatures=fast_res.failure_signatures,
        blocking_failures=fast_res.blocking_failures,
        event_type="rejected",
        event_message_fn=lambda e: f"{e['id']} Rejected at Tier 1 fast eval ({fast_res.summary}) for {ctx.problem_id}",
        event_status="rejected",
        event_extra={
            "eval_tier": "fast",
            "short_circuited": True,
            "cache_hit": fast_cache_hit,
            "blocking_failures": fast_res.blocking_failures,
        },
        result_extra={
            "eval_tier": "fast",
            "short_circuited": True,
            "cache_hit": fast_cache_hit,
            "fast_eval_duration_ms": fast_res.duration_ms,
            "evaluator_tampered": [],
            "test_tampered": [],
            **exec_policy,
        },
    )


def persist_full_eval_decision(
    ctx: DecisionContext,
    *,
    gate_verdict: GateVerdict,
    candidate: EvalResult,
    reverted: bool,
    eval_changed: bool,
    changed_evaluators: Iterable[str],
    changed_tests: Iterable[str],
    cache_hit: bool,
    fast_duration_ms: int | None,
    effective_legacy_eval: bool,
    exec_policy: dict[str, Any],
) -> dict[str, Any]:
    """Persist a full-evaluator Accepted/Rejected decision to SIM, events, and optional global/sync stores."""
    verdict = gate_verdict.verdict
    return _persist_decision(
        ctx,
        observed_outcome=candidate.summary,
        candidate_score=candidate.score,
        verdict=verdict,
        notes=build_full_decision_notes(
            ctx.effective_gate,
            reverted,
            candidate.blocking_failures,
            ctx.unexpected_changes,
            eval_changed=eval_changed,
            changed_evaluators=changed_evaluators,
            changed_tests=changed_tests,
        ),
        eval_duration_ms=candidate.duration_ms,
        eval_exit_code=candidate.exit_code,
        reverted=reverted,
        failure_signatures=candidate.failure_signatures,
        blocking_failures=candidate.blocking_failures,
        event_type=verdict.lower(),
        event_message_fn=lambda e: (
            f"{e['id']} {verdict} ({ctx.baseline_score:.3f} -> {candidate.score:.3f}) for {ctx.problem_id}"
        ),
        event_status="accepted" if verdict == "Accepted" else "rejected",
        event_extra={"blocking_failures": candidate.blocking_failures, **exec_policy},
        result_extra={
            "eval_changed": eval_changed,
            "eval_tier": "full",
            "short_circuited": False,
            "cache_hit": cache_hit,
            "fast_eval_duration_ms": fast_duration_ms,
            "evaluator_tampered": [],
            "test_tampered": [],
            "legacy_eval": effective_legacy_eval,
            **exec_policy,
        },
    )
