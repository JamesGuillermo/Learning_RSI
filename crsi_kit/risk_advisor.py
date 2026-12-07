"""Explainable, zero-dependency rule-based pre-edit risk advisor for CRSI+SIM.

Scores a planned edit (`low` / `medium` / `high`) BEFORE touching code using:
1. Exact SIM duplicate-rejection overlap under the same problem_id
2. Target file hotspot & prior blocking_failures history
3. BM25-ranked semantic/failure-signature matches across local + cross-project memory
4. Security/infrastructure sensitive path patterns
5. Multi-file refactor scope
"""

from __future__ import annotations

from fnmatch import fnmatch
from pathlib import Path
import re
from typing import Any

from crsi_kit.memory_index import _clean_origin_label, search_memories, search_unified_memories
from crsi_kit.sim_store import (
    check_duplicate_rejection,
    load_ledger,
    sanitize_text,
)

HIGH_RISK_THRESHOLD = 0.65
MEDIUM_RISK_THRESHOLD = 0.35

_SENSITIVE_PATH_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?:^|/)(?:firestore|storage)\.rules$", re.IGNORECASE), "Firebase security rules"),
    (re.compile(r"\.sql$|(?:^|/)migrations/", re.IGNORECASE), "Database/RLS SQL migration"),
    (re.compile(r"(?:^|/)eval_suite/", re.IGNORECASE), "Evaluator harness script"),
    (re.compile(r"(?:^|/)(?:vercel|firebase)\.json$|(?:^|/)next\.config\.", re.IGNORECASE), "Deployment/runtime configuration"),
    (
        re.compile(r"(?:auth|oauth|session|middleware|security|rbac|permission|secret|token|payment|webhook)", re.IGNORECASE),
        "Security/auth/billing code surface",
    ),
]


def _normalize_target_list(targets: list[str] | str | None) -> list[str]:
    if not targets:
        return []
    if isinstance(targets, str):
        raw = [part.strip() for part in targets.split(",")]
    else:
        raw = [str(item).strip() for item in targets]
    cleaned: list[str] = []
    for item in raw:
        norm = item.replace("\\", "/").lstrip("./")
        if norm and norm not in cleaned:
            cleaned.append(norm)
    return cleaned


def _detect_sensitive_surfaces(targets: list[str]) -> list[tuple[str, str]]:
    hits: list[tuple[str, str]] = []
    for target in targets:
        for pattern, label in _SENSITIVE_PATH_PATTERNS:
            if pattern.search(target):
                hits.append((target, label))
                break
    return hits


def _risk_level_for(score: float) -> str:
    if score >= HIGH_RISK_THRESHOLD:
        return "high"
    if score >= MEDIUM_RISK_THRESHOLD:
        return "medium"
    return "low"


def _compact_match(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "source": item.get("source", "local"),
        "id": item.get("id"),
        "problem_id": item.get("problem_id"),
        "verdict": item.get("verdict"),
        "target": item.get("target"),
        "rationale": item.get("rationale"),
        "observed_outcome": item.get("observed_outcome"),
        "failure_signatures": item.get("failure_signatures") or [],
        "relevance": item.get("relevance"),
    }


def _match_active_conditional_rules(
    root: Path,
    targets: list[str],
    rationale: str,
    problem_id: str | None,
    *,
    include_global: bool,
    ledger_name: str,
    home_dir: str | Path | None,
    limit: int = 3,
) -> list[dict[str, Any]]:
    """Find active project/global Conditional Rules relevant to the planned edit (no score perturbation)."""
    from crsi_kit.rule_store import (
        RuleJournalError,
        compute_rule_salience,
        global_rules_path,
        load_global_rules,
        load_rules,
        match_rule_exceptions,
        rules_path_for,
    )

    query_blob = " ".join(p for p in (problem_id, " ".join(targets), rationale) if p).strip()

    # 1. Pull salience-ranked lexical matches via Schema v3 unified index (active rules only)
    lexical_by_key: dict[str, dict[str, Any]] = {}
    if query_blob:
        try:
            unified = search_unified_memories(
                root,
                query=query_blob,
                include_episodes=False,
                include_rules=True,
                include_gists=False,
                include_global=include_global,
                limit=max(limit * 3, 12),
                ledger_name=ledger_name,
                home_dir=home_dir,
            )
            for item in unified.get("rules") or []:
                rid = str(item.get("rule_id") or "")
                raw_src = str(item.get("source") or "local").strip().lower()
                src = "project" if raw_src in ("local", "project") else raw_src
                key = rid if src == "project" else f"{item.get('origin_project') or 'global'}:{rid}"
                lexical_by_key[key] = {**item, "source": src}
        except (OSError, ValueError):
            pass

    # 2. Also inspect active rules for path_patterns glob matches (catches edits even when prose differs)
    candidates: dict[str, dict[str, Any]] = dict(lexical_by_key)
    local_origin = _clean_origin_label(root.name)
    local_ids: set[str] = {
        str(r.get("rule_id") or "") for r in candidates.values() if r.get("source") == "project"
    }
    if rules_path_for(root).is_file():
        try:
            for r in load_rules(root, status="active", ledger_name=ledger_name):
                rid = str(r.get("rule_id") or "")
                local_ids.add(rid)
                if rid and rid not in candidates:
                    candidates[rid] = {**r, "source": "project", "relevance": 0.0}
        except (OSError, RuleJournalError):
            pass
    if include_global and global_rules_path(home_dir).is_file():
        try:
            for r in load_global_rules(home_dir=home_dir):
                if str(r.get("status") or "active").strip().lower() != "active":
                    continue
                rid = str(r.get("rule_id") or "")
                origin = str(r.get("origin_project") or "").strip()
                gkey = str(r.get("global_key") or f"{origin}:{rid}")
                if gkey in candidates:
                    continue
                if rid in local_ids and gkey == f"{local_origin}:{rid}":
                    continue
                candidates[gkey] = {**r, "source": "global", "relevance": 0.0}
        except (OSError, RuleJournalError):
            pass

    if not candidates:
        return []

    scored: list[tuple[float, float, int, dict[str, Any]]] = []
    for rule in candidates.values():
        src = str(rule.get("source") or "project")
        rid = str(rule.get("rule_id") or "")
        scope = rule.get("scope") if isinstance(rule.get("scope"), dict) else {}
        patterns = scope.get("path_patterns") or []
        path_hits = 0
        for pat in patterns:
            pat_norm = str(pat).replace("\\", "/").lstrip("./")
            if any(fnmatch(t, pat_norm) or fnmatch(Path(t).name, pat_norm) for t in targets):
                path_hits += 1

        lex_rel = float(rule.get("relevance") or 0.0)
        if lex_rel <= 0.0 and path_hits <= 0:
            continue

        salience = (
            float(rule["salience"])
            if isinstance(rule.get("salience"), (int, float))
            else compute_rule_salience(rule)
        )
        matched_exc = (
            list(rule["matched_exceptions"])
            if isinstance(rule.get("matched_exceptions"), list)
            else (match_rule_exceptions(rule, query_blob) if query_blob else [])
        )
        combined = round(lex_rel + (path_hits * 3.0 * salience), 4)
        scored.append(
            (
                combined,
                salience,
                1 if src == "project" else 0,
                {
                    "source": src,
                    "rule_id": rid,
                    "when": str(rule.get("when") or ""),
                    "action_do": str(rule.get("action_do") or ""),
                    "action_avoid": str(rule.get("action_avoid") or ""),
                    "exceptions": list(rule.get("exceptions") or []),
                    "matched_exceptions": matched_exc,
                    "source_refs": list(rule.get("source_refs") or []),
                    "salience": salience,
                    "relevance": combined,
                },
            )
        )

    scored.sort(key=lambda row: (row[0], row[1], row[2]), reverse=True)
    return [row[3] for row in scored[:limit]]


def assess_edit_risk(
    project_dir: str | Path,
    targets: list[str] | str,
    rationale: str,
    *,
    problem_id: str | None = None,
    include_global: bool = True,
    ledger_name: str = "sim_ledger.json",
    home_dir: str | Path | None = None,
    use_ml: bool = True,
) -> dict[str, Any]:
    """Assess pre-edit risk with transparent reasons, matched history, and actionable recommendations."""
    root = Path(project_dir).resolve()
    ledger_path = root / ledger_name
    norm_targets = _normalize_target_list(targets)
    target_display = ", ".join(norm_targets) if norm_targets else "(unspecified)"
    clean_rationale = sanitize_text(rationale)
    clean_pid = str(problem_id).strip() if problem_id and str(problem_id).strip() else None

    score = 0.0
    signals: dict[str, float] = {}
    reasons: list[str] = []
    recommendations: list[str] = []

    def _add_rec(text: str) -> None:
        if text not in recommendations:
            recommendations.append(text)

    # Load local ledger entries (gracefully empty on brand-new repos)
    local_entries: list[dict[str, Any]] = []
    if ledger_path.exists():
        try:
            local_entries = load_ledger(ledger_path).get("entries") or []
        except (OSError, ValueError):
            local_entries = []

    # 1. Exact duplicate-rejection check under the same problem_id
    duplicate_ids: set[str] = set()
    if clean_pid and clean_rationale and ledger_path.exists():
        try:
            dupes = check_duplicate_rejection(ledger_path, clean_pid, clean_rationale, target_display)
        except (OSError, ValueError):
            dupes = []
        if dupes:
            duplicate_ids = {str(d.get("id", "")) for d in dupes}
            ids_str = ", ".join(sorted(i for i in duplicate_ids if i))
            signals["duplicate_rejection"] = 0.45
            score += 0.45
            reasons.append(f"Rationale closely overlaps prior Rejected attempt(s) [{ids_str}] for '{clean_pid}'.")
            _add_rec(f"Revise your approach before snapshotting — repeating [{ids_str}] will be blocked by the SIM guard.")

    # 2. Target hotspot & prior blocking failures history
    target_rejections = 0
    target_total = 0
    target_blocking: list[str] = []
    if norm_targets and local_entries:
        wanted_basenames = {Path(t).name.lower() for t in norm_targets}
        wanted_paths = {t.lower() for t in norm_targets}
        for entry in local_entries:
            entry_targets = [
                part.strip().replace("\\", "/").lstrip("./").lower()
                for part in str(entry.get("target", "")).split(",")
                if part.strip()
            ]
            if not any(et in wanted_paths or Path(et).name in wanted_basenames for et in entry_targets):
                continue
            verdict = entry.get("verdict")
            if verdict in ("Accepted", "Rejected"):
                target_total += 1
            if verdict == "Rejected":
                target_rejections += 1
                for bf in entry.get("blocking_failures") or []:
                    if bf not in target_blocking:
                        target_blocking.append(str(bf))

    if target_blocking:
        signals["target_blocking_history"] = 0.25
        score += 0.25
        reasons.append(
            f"Target file(s) previously triggered blocking security failure(s): {', '.join(target_blocking[:4])}."
        )
        _add_rec("Verify security guardrails explicitly and avoid weakening checks.")
    elif target_rejections >= 2 or (target_total >= 2 and (target_rejections / target_total) >= 0.5):
        signals["target_hotspot"] = 0.18
        score += 0.18
        reasons.append(
            f"Target hotspot: {target_rejections}/{target_total} prior runs on [{target_display}] were Rejected."
        )
    elif target_rejections == 1:
        signals["target_prior_rejection"] = 0.10
        score += 0.10
        reasons.append(f"Target [{target_display}] has 1 prior Rejected attempt in local history.")

    # 3. BM25 semantic & failure-signature matches across local + cross-project memory
    query_parts = [p for p in (clean_pid, " ".join(norm_targets), clean_rationale) if p]
    search_hits = (
        search_memories(
            root,
            query=" ".join(query_parts),
            include_global=include_global,
            limit=6,
            ledger_name=ledger_name,
            home_dir=home_dir,
        )
        if query_parts
        else []
    )
    matched_rejections = [_compact_match(h) for h in search_hits if h.get("verdict") == "Rejected"][:3]
    matched_acceptances = [_compact_match(h) for h in search_hits if h.get("verdict") == "Accepted"][:3]

    non_dup_rejections = [m for m in matched_rejections if m.get("id") not in duplicate_ids]
    if non_dup_rejections:
        top_rej = non_dup_rejections[0]
        has_sig = bool(top_rej.get("failure_signatures"))
        boost = 0.20 if (top_rej.get("source") == "local" and has_sig) else 0.14
        signals["similar_rejection_memory"] = boost
        score += boost
        src_label = f"{top_rej['id']}" if top_rej["source"] == "local" else f"cross-project {top_rej['problem_id']}"
        reasons.append(f"Similar past Rejected memory found ({src_label}): {top_rej['rationale'][:90]}.")
        _add_rec(f"Review rejected lesson ({src_label}) before editing to avoid the same failure mode.")

    # 4. Sensitive security / infrastructure surface
    sensitive_hits = _detect_sensitive_surfaces(norm_targets)
    if sensitive_hits:
        signals["sensitive_surface"] = 0.20
        score += 0.20
        labels = ", ".join(f"{t} ({lbl})" for t, lbl in sensitive_hits[:3])
        reasons.append(f"Sensitive target surface: {labels}.")
        if any(lbl == "Evaluator harness script" for _, lbl in sensitive_hits):
            _add_rec("Include evaluator files in --target (or pass --allow-eval-change) when updating checks intentionally.")
        else:
            _add_rec("Pair `crsi-run snapshot --fast-eval-cmd ...` with full security checks before keeping edits.")

    # 5. Multi-file refactor scope
    if len(norm_targets) >= 3:
        signals["multi_file_scope"] = 0.10
        score += 0.10
        reasons.append(f"Multi-file scope ({len(norm_targets)} targets) increases rollback and coupling risk.")
        _add_rec("Consider `crsi-run worktree start` to isolate multi-file changes in a detached Git worktree.")

    # 6. Small confidence credit when relevant Accepted precedent exists (without exact duplicate rejection)
    if matched_acceptances and not duplicate_ids and score > 0.0:
        signals["accepted_precedent_credit"] = -0.05
        score = max(0.0, score - 0.05)

    # Optional Phase 3 statistical/ML blend hook (safe no-op if ml_advisor not yet installed or < 25 entries)
    ml_signal: dict[str, Any] | None = None
    if use_ml:
        try:
            from crsi_kit.ml_advisor import predict_rejection_risk

            ml_signal = predict_rejection_risk(
                local_entries,
                targets=norm_targets,
                rationale=clean_rationale,
                problem_id=clean_pid,
            )
            if ml_signal and ml_signal.get("available"):
                ml_prob = float(ml_signal.get("historical_rejection_probability", ml_signal["predicted_reject_prob"]))
                # Blend conservatively (75% deterministic rules + 25% experimental historical probability),
                # never reducing a hard duplicate-rejection warning below high risk.
                blended = 0.75 * min(1.0, score) + 0.25 * ml_prob
                if duplicate_ids:
                    blended = max(blended, score)
                signals["ml_historical_prob"] = round(ml_prob, 4)
                score = blended
                reasons.append(
                    f"Experimental historical rejection estimate ({ml_signal['engine']}, n={ml_signal['train_size']}): "
                    f"{ml_prob:.0%} likelihood based on past ledger entries."
                )
        except ImportError:
            ml_signal = None

    final_score = round(min(1.0, max(0.0, score)), 4)
    level = _risk_level_for(final_score)

    if not reasons:
        reasons.append("No prior rejections, hotspots, or sensitive surfaces matched this plan.")
    if not recommendations:
        if level == "low":
            recommendations.append("Low risk — proceed with standard `crsi-run snapshot` -> 1 focused edit -> `crsi-run evaluate`.")
        else:
            recommendations.append("Run a fast pre-flight check (`--fast-eval-cmd`) and inspect diffs closely before accepting.")

    matched_rules = _match_active_conditional_rules(
        root,
        norm_targets,
        clean_rationale,
        clean_pid,
        include_global=include_global,
        ledger_name=ledger_name,
        home_dir=home_dir,
    )
    for rule in matched_rules:
        for exc in rule.get("matched_exceptions") or []:
            _add_rec(f"Check exception on {rule['rule_id']} before applying (do not over-apply): {exc}")

    return {
        "risk_score": final_score,
        "risk_level": level,
        "problem_id": clean_pid,
        "targets": norm_targets,
        "rationale": clean_rationale,
        "signals": signals,
        "reasons": reasons,
        "recommendations": recommendations,
        "matched_rejections": matched_rejections,
        "matched_acceptances": matched_acceptances,
        "matched_rules": matched_rules,
        "ml_signal": ml_signal,
    }


def _score_entry_from_prior(entry: dict[str, Any], prior_entries: list[dict[str, Any]]) -> tuple[float, str]:
    """Causal pre-edit risk score for one entry using strictly prior history (zero future leakage)."""
    targets = _normalize_target_list(str(entry.get("target") or ""))
    pid = str(entry.get("problem_id") or "").strip() or None
    score = 0.0

    # 1. Sensitive surface
    if _detect_sensitive_surfaces(targets):
        score += 0.20
    # 2. Multi-file scope
    if len(targets) >= 3:
        score += 0.10
    # 3. Prior target hotspot
    if targets and prior_entries:
        prior_same_target = [
            e for e in prior_entries
            if e.get("verdict") in ("Accepted", "Rejected")
            and any(t in _normalize_target_list(str(e.get("target") or "")) for t in targets)
        ]
        if prior_same_target:
            rej_ratio = sum(1 for e in prior_same_target if e.get("verdict") == "Rejected") / len(prior_same_target)
            if rej_ratio >= 0.5:
                score += 0.25
            elif rej_ratio > 0:
                score += 0.15
    # 4. Prior unresolved rejection under same problem_id
    if pid and prior_entries:
        prior_pid_rej = [e for e in prior_entries if e.get("problem_id") == pid and e.get("verdict") == "Rejected"]
        if prior_pid_rej:
            score += 0.25

    bounded = round(min(1.0, max(0.0, score)), 4)
    return bounded, _risk_level_for(bounded)


def calibrate_risk_advisor(
    project_dir: str | Path = ".",
    *,
    ledger_name: str = "sim_ledger.json",
) -> dict[str, Any]:
    """Evaluate empirical Accepted vs Rejected rates per predicted risk level (causal replay)."""
    root = Path(project_dir).resolve()
    ledger_path = root / ledger_name
    entries: list[dict[str, Any]] = []
    if ledger_path.exists():
        entries = load_ledger(ledger_path).get("entries") or []

    labeled = [e for e in entries if e.get("verdict") in ("Accepted", "Rejected")]
    buckets: dict[str, dict[str, Any]] = {
        lvl: {"total": 0, "accepted": 0, "rejected": 0, "observed_reject_rate": None}
        for lvl in ("low", "medium", "high")
    }
    brier_sum = 0.0
    entry_brier_errors: list[float] = []

    for idx, entry in enumerate(labeled):
        prior = labeled[:idx]
        pred_score, level = _score_entry_from_prior(entry, prior)
        is_rej = 1.0 if entry.get("verdict") == "Rejected" else 0.0
        err_sq = (pred_score - is_rej) ** 2
        brier_sum += err_sq
        entry_brier_errors.append(err_sq)
        b = buckets[level]
        b["total"] += 1
        if is_rej:
            b["rejected"] += 1
        else:
            b["accepted"] += 1

    for b in buckets.values():
        if b["total"] > 0:
            b["observed_reject_rate"] = round(b["rejected"] / b["total"], 4)

    n = len(labeled)
    brier = round(brier_sum / n, 4) if n else None

    ml_holdout: dict[str, Any] = {"available": False, "experimental": True}
    try:
        from crsi_kit.ml_advisor import evaluate_ml_holdout

        ml_holdout = evaluate_ml_holdout(labeled)
        if ml_holdout.get("available"):
            eval_idxs = [
                int(i) for i in (ml_holdout.get("evaluated_indices") or [])
                if 0 <= int(i) < len(entry_brier_errors)
            ]
            if eval_idxs:
                rule_holdout_brier = round(
                    sum(entry_brier_errors[i] for i in eval_idxs) / len(eval_idxs),
                    4,
                )
                ml_holdout["rule_holdout_brier"] = rule_holdout_brier
                ml_holdout["rule_baseline_brier"] = rule_holdout_brier
                ml_holdout["full_ledger_rule_brier"] = brier
                ml_holdout["beats_rule_baseline"] = float(ml_holdout["brier_score"]) < float(rule_holdout_brier)
    except ImportError:
        pass

    warnings: list[str] = []
    suggestions: list[str] = []
    if n < 20:
        calibration_status = "insufficient_data"
        suggestions.append(
            f"Only {n} labeled entries available (need >= 20 for reliable weight tuning); keep default heuristic weights."
        )
    else:
        low_b = buckets["low"]
        med_b = buckets["medium"]
        high_b = buckets["high"]
        low_rate = low_b["observed_reject_rate"]
        med_rate = med_b["observed_reject_rate"]
        high_rate = high_b["observed_reject_rate"]

        if low_rate is not None and low_rate > 0.35 and low_b["total"] >= 5:
            msg = (
                f"Low-risk bucket has {low_rate:.0%} empirical rejections; consider raising hotspot or sensitive-path weights."
            )
            warnings.append(msg)
            suggestions.append(msg)
        if high_rate is not None and high_rate < 0.30 and high_b["total"] >= 5:
            msg = (
                f"High-risk bucket has only {high_rate:.0%} empirical rejections; consider relaxing high-risk threshold."
            )
            warnings.append(msg)
            suggestions.append(msg)
        if (
            low_rate is not None
            and med_rate is not None
            and low_b["total"] >= 5
            and med_b["total"] >= 5
            and low_rate > med_rate
        ):
            msg = (
                f"Risk buckets are inverted: low-risk ({low_rate:.0%}, n={low_b['total']}) rejects more often "
                f"than medium-risk ({med_rate:.0%}, n={med_b['total']}); treat risk levels as uncalibrated."
            )
            warnings.append(msg)
            suggestions.append(msg)
        if (
            med_rate is not None
            and high_rate is not None
            and med_b["total"] >= 5
            and high_b["total"] >= 5
            and med_rate > high_rate
        ):
            msg = (
                f"Risk buckets are inverted: medium-risk ({med_rate:.0%}, n={med_b['total']}) rejects more often "
                f"than high-risk ({high_rate:.0%}, n={high_b['total']}); treat risk levels as uncalibrated."
            )
            warnings.append(msg)
            suggestions.append(msg)
        if high_b["total"] == 0:
            msg = "High-risk bucket has 0 observations across this ledger; high-risk thresholds are untested/uncalibrated."
            warnings.append(msg)
            suggestions.append(msg)

        if ml_holdout.get("available"):
            ml_issues: list[str] = []
            if ml_holdout.get("beats_rule_baseline") is False:
                ml_issues.append(
                    f"Brier {ml_holdout.get('brier_score')} does not beat rule baseline {ml_holdout.get('rule_baseline_brier')}"
                )
            if ml_holdout.get("recall") == 0.0:
                ml_issues.append("0% recall on rejected edits")
            if ml_holdout.get("precision") is None:
                ml_issues.append("no positive rejection predictions")
            if ml_issues:
                msg = (
                    f"Experimental ML holdout ({ml_holdout.get('engine')}, n={ml_holdout.get('holdout_size')}) "
                    f"is uncalibrated ({'; '.join(ml_issues)}); do not rely on ML probabilities over deterministic rules."
                )
                warnings.append(msg)
                suggestions.append(msg)

        calibration_status = "uncalibrated" if warnings else "calibrated"
        if not suggestions:
            suggestions.append("Observed rejection rates are consistent with current thresholds; keep default weights.")

    return {
        "ledger": str(ledger_path),
        "labeled_entries": n,
        "brier_score": brier,
        "calibration_status": calibration_status,
        "warnings": warnings,
        "buckets": buckets,
        "ml_holdout": ml_holdout,
        "suggestions": suggestions,
    }
