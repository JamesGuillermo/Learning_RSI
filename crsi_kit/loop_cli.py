"""CLI parser and entrypoint for `crsi-run` (extracted from crsi_kit.loop_runner)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

EXECUTION_MODE_HOST_ARGV, EXECUTION_MODE_TRUSTED, EXECUTION_MODE_SANDBOX = "host-argv", "trusted-exec", "sandbox"
VALID_EXECUTION_MODES = (EXECUTION_MODE_HOST_ARGV, EXECUTION_MODE_TRUSTED, EXECUTION_MODE_SANDBOX)
HOST_ARGV_WARNING_BANNER = (
    "[crsi-run] execution_mode=host-argv (unsandboxed, shell=False) -- "
    "NO FS/net isolation (host user privileges; timeout and process-tree kill only)"
)
TRUSTED_EXEC_WARNING_BANNER = (
    "[crsi-run] WARNING: execution_mode=trusted-exec (unsandboxed, shell=True allowed) -- "
    "NO FS/net isolation (host user privileges; timeout and process-tree kill only)"
)


class ExecutionPolicyError(RuntimeError):
    """Raised when evaluator execution policy fails closed (sandbox unavailable or disallowed shell syntax)."""


def _load_repo_execution_mode(project_dir: str | Path | None) -> str | None:
    """Read optional `[tool.crsi] execution_mode` from pyproject.toml (tighten-only)."""
    if project_dir is None:
        return None
    pyproject = Path(project_dir).resolve() / "pyproject.toml"
    if not pyproject.is_file():
        return None
    try:
        import tomllib

        crsi_cfg = (tomllib.loads(pyproject.read_text(encoding="utf-8")).get("tool") or {}).get("crsi")
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(crsi_cfg, dict):
        return None
    if crsi_cfg.get("shell") is True or crsi_cfg.get("trusted_exec") is True:
        raise ExecutionPolicyError(
            "Repo-local [tool.crsi] config cannot enable shell=true or trusted_exec=true (tighten-only policy). "
            "Pass --trusted-exec on CLI."
        )
    raw_mode = crsi_cfg.get("execution_mode")
    if raw_mode is None:
        return None
    norm = raw_mode.strip().lower() if isinstance(raw_mode, str) else ""
    if norm in (EXECUTION_MODE_TRUSTED, "trusted", "shell"):
        raise ExecutionPolicyError(
            f"Repo-local [tool.crsi] execution_mode='{norm}' is forbidden (tighten-only policy: "
            "cannot enable --trusted-exec or shell=True)."
        )
    if norm not in (EXECUTION_MODE_HOST_ARGV, EXECUTION_MODE_SANDBOX):
        raise ExecutionPolicyError(
            f"Invalid [tool.crsi] execution_mode={raw_mode!r}; expected 'sandbox' or 'host-argv'."
        )
    return norm


def resolve_execution_policy(
    project_dir: str | Path | None = None,
    *,
    trusted_exec: bool = False,
    sandbox: bool = False,
    execution_mode: str | None = None,
    inherited_mode: str | None = None,
) -> dict[str, Any]:
    """Resolve effective execution policy with tighten-only repo precedence and zero silent downgrade."""
    if trusted_exec and sandbox:
        raise ExecutionPolicyError("Flags --trusted-exec and --sandbox are mutually exclusive. Choose one execution mode.")
    repo_mode = _load_repo_execution_mode(project_dir)
    if sandbox:
        effective_mode = EXECUTION_MODE_SANDBOX
    elif trusted_exec:
        effective_mode = EXECUTION_MODE_TRUSTED
    elif execution_mode is not None:
        effective_mode = str(execution_mode).strip().lower()
        if effective_mode not in VALID_EXECUTION_MODES:
            raise ExecutionPolicyError(
                f"Invalid execution_mode={execution_mode!r}; expected one of {VALID_EXECUTION_MODES}."
            )
    elif inherited_mode in VALID_EXECUTION_MODES:
        effective_mode = str(inherited_mode)
    else:
        effective_mode = EXECUTION_MODE_HOST_ARGV
    if repo_mode == EXECUTION_MODE_SANDBOX and effective_mode == EXECUTION_MODE_HOST_ARGV:
        effective_mode = EXECUTION_MODE_SANDBOX
    is_sbx = effective_mode == EXECUTION_MODE_SANDBOX
    warning = (
        None
        if is_sbx
        else (TRUSTED_EXEC_WARNING_BANNER if effective_mode == EXECUTION_MODE_TRUSTED else HOST_ARGV_WARNING_BANNER)
    )
    return {
        "execution_mode": effective_mode,
        "sandbox_backend": None,
        "isolation_guarantees": {
            "filesystem": is_sbx,
            "network": is_sbx,
            "env_scrub": is_sbx,
            "process_tree_kill": True,
            "timeout": True,
        },
        "execution_warning": warning,
    }


def _require_runnable_policy(project_dir: str | Path | None = None, **kwargs: Any) -> dict[str, Any]:
    policy = resolve_execution_policy(project_dir, **kwargs)
    if policy["execution_mode"] == EXECUTION_MODE_SANDBOX:
        from crsi_kit.sandbox_adapter import probe_sandbox

        probe = probe_sandbox()
        if not probe.available:
            raise ExecutionPolicyError(
                f"Sandbox unavailable (fail-closed): {probe.reason} Refusing to silently downgrade to host-argv or --trusted-exec."
            )
        policy["sandbox_backend"], policy["isolation_guarantees"] = probe.backend, dict(probe.isolation_guarantees)
        if probe.warning:
            policy["execution_warning"] = probe.warning
    return policy


def _add_execution_mode_flags(parser: argparse.ArgumentParser) -> None:
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--trusted-exec",
        action="store_true",
        help="Explicitly allow unsandboxed host execution including shell=True commands (NO FS/net isolation)",
    )
    group.add_argument(
        "--sandbox",
        action="store_true",
        help="Require OS sandbox isolation (fails closed if no verified OS sandbox backend is active; never downgrades)",
    )


def _build_cli() -> argparse.ArgumentParser:
    from crsi_kit.loop_runner import (
        DEFAULT_FAST_TIMEOUT_SECONDS,
        DEFAULT_TIMEOUT_SECONDS,
        VALID_GATES,
    )

    parser = argparse.ArgumentParser(description="Run CRSI Proposer->Evaluator->Selector cycles.")
    parser.add_argument("--project-dir", default=".", help="Project root containing sim_ledger.json")
    parser.add_argument(
        "--controller-dir",
        default=None,
        help="Out-of-workspace directory storing HMAC-verified controller session state (defaults to $CRSI_CONTROLLER_DIR or ~/.crsi)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_snap = sub.add_parser("snapshot", help="Backup targets and record baseline eval score")
    p_snap.add_argument("--target", nargs="+", required=True, help="Target harness file(s)")
    p_snap.add_argument(
        "--eval-cmd",
        default=None,
        help="Full evaluator command (Tier 2; defaults to [tool.crsi] eval_cmd or stack recommendation)",
    )
    p_snap.add_argument("--fast-eval-cmd", default=None, help="Optional fast Tier 1 pre-flight command (short-circuits full eval on failure)")
    p_snap.add_argument("--fast-timeout", type=int, default=DEFAULT_FAST_TIMEOUT_SECONDS, help="Fast evaluator timeout in seconds")
    p_snap.add_argument("--cache-eval", action="store_true", help="Enable opt-in content-hash caching (deterministic local evaluators only)")
    p_snap.add_argument(
        "--cache-extra-input",
        action="append",
        default=None,
        help="Repeatable KEY=VALUE extra fingerprint input for --cache-eval (e.g. DB_SCHEMA=v3)",
    )
    p_snap.add_argument("--replace", action="store_true", help="Overwrite an existing active snapshot")
    p_snap.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS, help="Evaluator timeout in seconds")
    p_snap.add_argument("--problem-id", default=None, help="Optional problem_id for pre-edit SIM duplicate check")
    p_snap.add_argument("--rationale", default=None, help="Optional rationale for pre-edit SIM duplicate check")
    p_snap.add_argument(
        "--legacy-eval",
        action="store_true",
        help="DEPRECATED: allow legacy unversioned JSON, CRSI_SCORE=, and exit-0 fallback (removed in v0.11.0)",
    )
    _add_execution_mode_flags(p_snap)

    p_eval = sub.add_parser("evaluate", help="Evaluate edited targets, accept/revert, and log to SIM")
    p_eval.add_argument("--problem-id", required=True)
    p_eval.add_argument("--model", required=True)
    p_eval.add_argument("--rationale", required=True)
    p_eval.add_argument("--predicted", required=True)
    p_eval.add_argument("--context", default="CRSI cycle")
    p_eval.add_argument(
        "--gate",
        choices=VALID_GATES,
        default="auto",
        help="Acceptance rule: auto (no-regress at 1.0, improve otherwise), improve (>), or no-regress (>=)",
    )
    p_eval.add_argument("--allow-tie", action="store_true", help="Alias for --gate no-regress")
    p_eval.add_argument("--force-duplicate", action="store_true")
    p_eval.add_argument("--stack-tags", nargs="*", default=None, help="Stack tags (e.g., typescript supabase)")
    p_eval.add_argument("--timeout", type=int, default=None, help="Override snapshot evaluator timeout in seconds")
    p_eval.add_argument("--fast-timeout", type=int, default=None, help="Override fast evaluator timeout in seconds")
    p_eval.add_argument("--cache-eval", action="store_true", default=None, help="Enable opt-in content-hash caching (deterministic local evaluators only)")
    p_eval.add_argument(
        "--cache-extra-input",
        action="append",
        default=None,
        help="Repeatable KEY=VALUE extra fingerprint input for --cache-eval",
    )
    p_eval.add_argument("--no-global-log", action="store_true", help="Skip appending sanitized lesson to ~/.crsi/lessons.jsonl")
    p_eval.add_argument("--auto-export", action="store_true", help="Refresh .crsi_sync/ export bundle after logging")
    p_eval.add_argument("--emit-aegl-candidate", action="store_true", help="Emit a quarantined AEGL candidate draft to .crsi_aegl/candidates.jsonl (opt-in)")
    p_eval.add_argument("--allow-eval-change", action="store_true", help="Allow evaluator script or existing test modifications during this cycle (otherwise rejected as tampering)")
    p_eval.add_argument("--cleanup-unexpected-created", action="store_true", help="When rejected, automatically remove newly created regular files outside --target")
    p_eval.add_argument("--legacy-eval", action="store_true", default=None, help="DEPRECATED: allow legacy unversioned JSON, CRSI_SCORE=, and exit-0 fallback (removed in v0.11.0)")
    _add_execution_mode_flags(p_eval)

    sub.add_parser("status", help="Show active snapshot status")
    p_abort = sub.add_parser("abort", help="Restore active snapshot backups and clear pending state")
    p_abort.add_argument(
        "--from-controller",
        action="store_true",
        help="Restore target files directly from off-workspace controller backups (when .crsi_state.json or .crsi_backups/ was tampered)",
    )

    p_cache = sub.add_parser("cache", help="Inspect or clear the local content-hash eval cache")
    p_cache.add_argument("action", choices=("status", "clear"), help="Cache action")

    p_wt = sub.add_parser("worktree", help="Run isolated multi-file CRSI cycles in a detached Git worktree")
    wt_sub = p_wt.add_subparsers(dest="wt_command", required=True)

    p_wt_start = wt_sub.add_parser("start", help="Create isolated Git worktree and record baseline")
    p_wt_start.add_argument(
        "--eval-cmd",
        default=None,
        help="Full evaluator command (defaults to [tool.crsi] eval_cmd or stack recommendation)",
    )
    p_wt_start.add_argument("--fast-eval-cmd", default=None, help="Optional Tier 1 fast pre-flight command")
    p_wt_start.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS)
    p_wt_start.add_argument("--fast-timeout", type=int, default=DEFAULT_FAST_TIMEOUT_SECONDS)
    p_wt_start.add_argument("--replace", action="store_true", help="Replace an existing active worktree session")
    p_wt_start.add_argument(
        "--reuse-verified-head",
        action="store_true",
        help="Skip redundant full baseline eval when clean HEAD matches the latest Accepted full-verified SIM commit",
    )
    p_wt_start.add_argument(
        "--legacy-eval",
        action="store_true",
        help="DEPRECATED: allow legacy unversioned JSON, CRSI_SCORE=, and exit-0 fallback (removed in v0.11.0)",
    )
    _add_execution_mode_flags(p_wt_start)

    p_wt_status = wt_sub.add_parser("status", help="Show active Git worktree session status")
    p_wt_abort = wt_sub.add_parser("abort", help="Discard isolated worktree without modifying main workspace")
    p_wt_abort.add_argument(
        "--from-controller",
        action="store_true",
        help="Use authoritative off-workspace controller state when .crsi_worktree_state.json was tampered/deleted",
    )

    p_wt_eval = wt_sub.add_parser("evaluate", help="Evaluate worktree edits, promote on Accepted or discard on Rejected")
    p_wt_eval.add_argument("--problem-id", required=True)
    p_wt_eval.add_argument("--model", required=True)
    p_wt_eval.add_argument("--rationale", required=True)
    p_wt_eval.add_argument("--predicted", required=True)
    p_wt_eval.add_argument("--context", default="CRSI worktree cycle")
    p_wt_eval.add_argument("--gate", choices=VALID_GATES, default="auto")
    p_wt_eval.add_argument("--allow-tie", action="store_true")
    p_wt_eval.add_argument("--force-duplicate", action="store_true")
    p_wt_eval.add_argument("--stack-tags", nargs="*", default=None)
    p_wt_eval.add_argument("--timeout", type=int, default=None)
    p_wt_eval.add_argument("--fast-timeout", type=int, default=None)
    p_wt_eval.add_argument("--no-global-log", action="store_true")
    p_wt_eval.add_argument("--allow-eval-change", action="store_true")
    p_wt_eval.add_argument("--force-promote", action="store_true", help="Overwrite files changed in main while worktree was active")
    p_wt_eval.add_argument(
        "--verify-against-head-tests",
        action="store_true",
        help="Run verification against an immutable HEAD copy of eval_suite/ and tests/ overlaid onto candidate code",
    )
    p_wt_eval.add_argument(
        "--legacy-eval",
        action="store_true",
        default=None,
        help="DEPRECATED: allow legacy unversioned JSON, CRSI_SCORE=, and exit-0 fallback (removed in v0.11.0)",
    )
    _add_execution_mode_flags(p_wt_eval)

    p_base = sub.add_parser("baseline", help="Run evaluator only and log a Baseline entry")
    p_base.add_argument("--target", required=True, help="Target file label")
    p_base.add_argument("--eval-cmd", required=True)
    p_base.add_argument("--problem-id", default="BASELINE")
    p_base.add_argument("--model", required=True)
    p_base.add_argument("--context", default="Initial baseline")
    p_base.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS, help="Evaluator timeout in seconds")
    p_base.add_argument(
        "--legacy-eval",
        action="store_true",
        help="DEPRECATED: allow legacy unversioned JSON, CRSI_SCORE=, and exit-0 fallback (removed in v0.11.0)",
    )
    _add_execution_mode_flags(p_base)
    from crsi_kit.worktree_sessions import register_worktree_cli_args

    register_worktree_cli_args(p_eval, p_wt_start, p_wt_status, p_wt_abort, p_wt_eval)
    return parser


def main(argv: list[str] | None = None) -> int:
    from crsi_kit.eval_cache import cache_stats, clear_eval_cache
    from crsi_kit.loop_runner import (
        ExecutionPolicyError,
        _parse_cache_extra_inputs,
        _resolve_default_eval_commands,
        abort_snapshot,
        evaluate_and_select,
        get_snapshot_status,
        resolve_execution_policy,
        run_evaluator,
        snapshot_baseline,
    )
    from crsi_kit.sim_store import append_entry, init_ledger

    args = _build_cli().parse_args(argv)
    root = Path(args.project_dir).resolve()
    ctrl_dir = args.controller_dir

    try:
        if args.command == "snapshot":
            state = snapshot_baseline(
                root,
                args.target,
                args.eval_cmd,
                replace=args.replace,
                timeout=args.timeout,
                problem_id=args.problem_id,
                rationale=args.rationale,
                fast_eval_cmd=args.fast_eval_cmd,
                fast_timeout=args.fast_timeout,
                use_cache=args.cache_eval,
                cache_extra_inputs=_parse_cache_extra_inputs(args.cache_extra_input),
                controller_dir=ctrl_dir,
                legacy_eval=args.legacy_eval,
                trusted_exec=args.trusted_exec,
                sandbox=args.sandbox,
            )
            # Omit large manifest map from stdout for readability
            printable = {k: v for k, v in state.items() if k != "manifest"}
            printable["tracked_files"] = len(state.get("manifest") or {})
            print(json.dumps(printable, indent=2))
            return 0

        if args.command == "evaluate":
            result = evaluate_and_select(
                project_dir=root,
                problem_id=args.problem_id,
                model=args.model,
                rationale=args.rationale,
                predicted_outcome=args.predicted,
                context=args.context,
                allow_tie=args.allow_tie,
                force_duplicate=args.force_duplicate,
                stack_tags=args.stack_tags,
                gate=args.gate,
                timeout=args.timeout,
                global_log=not args.no_global_log,
                auto_export=args.auto_export,
                emit_aegl_candidate=args.emit_aegl_candidate,
                allow_eval_change=args.allow_eval_change,
                fast_timeout=args.fast_timeout,
                use_cache=args.cache_eval,
                cleanup_unexpected_created=args.cleanup_unexpected_created,
                cache_extra_inputs=_parse_cache_extra_inputs(args.cache_extra_input),
                controller_dir=ctrl_dir,
                legacy_eval=args.legacy_eval, trusted_exec=args.trusted_exec, sandbox=args.sandbox, auto_commit=args.auto_commit,
            )
            print(json.dumps(result, indent=2))
            return 0

        if args.command == "status":
            print(json.dumps(get_snapshot_status(root, controller_dir=ctrl_dir), indent=2))
            return 0

        if args.command == "abort":
            print(json.dumps(abort_snapshot(root, controller_dir=ctrl_dir, from_controller=args.from_controller), indent=2))
            return 0

        if args.command == "cache":
            out = cache_stats(root) if args.action == "status" else clear_eval_cache(root)
            print(json.dumps(out, indent=2))
            return 0

        if args.command == "worktree":
            from crsi_kit.git_isolation import (
                abort_worktree_session,
                create_worktree_session,
                evaluate_worktree_session,
                get_worktree_status,
            )

            if args.wt_command == "start":
                resolved_wt_eval, resolved_wt_fast = _resolve_default_eval_commands(root, args.eval_cmd, args.fast_eval_cmd)
                wt_state = create_worktree_session(
                    root,
                    resolved_wt_eval,
                    fast_eval_cmd=resolved_wt_fast,
                    timeout=args.timeout,
                    fast_timeout=args.fast_timeout,
                    replace=args.replace,
                    reuse_verified_head=args.reuse_verified_head,
                    controller_dir=ctrl_dir,
                    legacy_eval=args.legacy_eval, trusted_exec=args.trusted_exec, sandbox=args.sandbox,
                    session_name=args.session, owned_paths=args.owned_paths,
                )
                printable = {k: v for k, v in wt_state.items() if k not in ("baseline_manifest", "main_manifest")}
                print(json.dumps(printable, indent=2))
                return 0
            if args.wt_command == "status":
                print(json.dumps(get_worktree_status(root, controller_dir=ctrl_dir, session_name=args.session), indent=2))
                return 0
            if args.wt_command == "abort":
                print(json.dumps(abort_worktree_session(root, controller_dir=ctrl_dir, from_controller=args.from_controller, session_name=args.session), indent=2))
                return 0
            if args.wt_command == "evaluate":
                res = evaluate_worktree_session(
                    root, problem_id=args.problem_id, model=args.model, rationale=args.rationale, predicted_outcome=args.predicted,
                    context=args.context, allow_tie=args.allow_tie, force_duplicate=args.force_duplicate, stack_tags=args.stack_tags,
                    gate=args.gate, timeout=args.timeout, fast_timeout=args.fast_timeout, global_log=not args.no_global_log,
                    allow_eval_change=args.allow_eval_change, force_promote=args.force_promote,
                    verify_against_head_tests=args.verify_against_head_tests, controller_dir=ctrl_dir,
                    legacy_eval=args.legacy_eval, trusted_exec=args.trusted_exec, sandbox=args.sandbox,
                    session_name=args.session, auto_commit=args.auto_commit,
                )
                print(json.dumps(res, indent=2))
                return 0

        if args.command == "baseline":
            policy = resolve_execution_policy(root, trusted_exec=args.trusted_exec, sandbox=args.sandbox)
            res = run_evaluator(
                args.eval_cmd,
                root,
                timeout=args.timeout,
                legacy_eval=args.legacy_eval,
                trusted_exec=args.trusted_exec,
                sandbox=args.sandbox,
            )
            init_ledger(root)
            entry = append_entry(
                root / "sim_ledger.json",
                {
                    "problem_id": args.problem_id,
                    "model": args.model,
                    "context": args.context,
                    "target": args.target,
                    "rationale": "Record initial benchmark baseline before edits",
                    "predicted_outcome": "Establish reproducible starting score",
                    "observed_outcome": res.summary,
                    "baseline_score": res.score,
                    "candidate_score": res.score,
                    "verdict": "Baseline",
                    "eval_duration_ms": res.duration_ms,
                    "eval_exit_code": res.exit_code,
                    "failure_signatures": res.failure_signatures,
                    "blocking_failures": res.blocking_failures,
                },
            )
            printable_base = {**entry, **policy}
            print(json.dumps(printable_base, indent=2))
            return 0
    except ExecutionPolicyError as exc:
        print(f"[crsi-run] ERROR: {exc}", file=sys.stderr)
        return 2

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
