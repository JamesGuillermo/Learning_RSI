"""Plan 10 Phase 10.5 — Independent Replication 3-Arm Benchmark (`plan10_p105_independent_replication_v1`).

Runs the frozen 8-task nested monorepo suite under a second, harder condition: 56-entry scaled
ledger (6 SRC-01..06 + 50 distractors), seed 20261214, terse/vocabulary-shifted queries, and 1
novel out-of-scope control task (`REP-NOVEL-01`), K=2 x 3 arms = 48 rows.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

BENCH_DIR = Path(__file__).resolve().parent
REPO_ROOT = BENCH_DIR.parents[1]
for _p in (str(REPO_ROOT), str(BENCH_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from crsi_kit.control_observer import (  # noqa: E402
    VALID_ARMS, append_observer_record, build_control_env, build_observer_record, load_observer_records,
)
from crsi_kit.memory_index import search_memories, search_unified_memories, sync_index  # noqa: E402
from crsi_kit.sim_store import append_entry, init_ledger  # noqa: E402
from crsi_kit.statistical_summary import (  # noqa: E402
    format_statistical_summary_markdown, summarize_observer_logs_statistics,
)
from plan10_ood_benchmark import (  # noqa: E402
    DEFAULT_EVIDENCE_TIER, DEFAULT_PROVIDER, EXCLUDED_STATUSES, _compute_diff_stats, _fmt_rate,
    _match_episode_to_src, _match_rule_to_src, _seed_plan10_rules, _sha256_text, _snapshot_host_crsi_state,
)
from plan10_replication_specs import (  # noqa: E402
    REPLICATION_DISTRACTOR_COUNT, REPLICATION_FIXED_SEED, REPLICATION_PROTOCOL_VERSION,
    REPLICATION_SUITE_ID, REPLICATION_TASKS, audit_replication_zero_overlap, build_replication_distractors,
)
from tasks_spec import TASKS as LEGACY_TASKS  # noqa: E402

DEFAULT_RESULTS_DIR = BENCH_DIR / "plan10_results"
DEFAULT_JSONL_NAME = "plan10_replication_observer_runs.jsonl"
DEFAULT_SUMMARY_NAME = "plan10_replication_summary.json"
DEFAULT_REPORT_NAME = "PLAN10_P10_5_INDEPENDENT_REPLICATION.md"
DEFAULT_BATCH_ID = "plan10_p105_independent_rep_3arm"
DEFAULT_MODEL_ID = "deterministic_replication_arm_runner"
DEFAULT_MODEL_VERSION = "1.0"
DEFAULT_ATTEMPTS = 2


def _starter_manifest_sha256(ws: Path) -> str:
    items = [
        (p.relative_to(ws).as_posix(), _sha256_text(p.read_text(encoding="utf-8")))
        for root_name in ("services", "libs")
        if (ws / root_name).is_dir()
        for p in sorted((ws / root_name).rglob("*.py"))
        if p.is_file() and "__pycache__" not in p.parts
    ]
    return _sha256_text(json.dumps(items, sort_keys=True))


def _seed_scaled_replication_ledger(ws: Path) -> dict[str, str]:
    """Seed 6 SRC-01..06 episodes + 50 non-overlapping distractors (56 total)."""
    ledger_path = init_ledger(ws, project_name=REPLICATION_SUITE_ID)
    sim_id_to_src: dict[str, str] = {}
    for task in LEGACY_TASKS:
        if task.pool != "source":
            continue
        rec = append_entry(ledger_path, {
            "problem_id": f"{task.task_id}_{task.principles[0].upper()}", "stack_tags": ["python"],
            "model": "SourceOracle", "context": task.title, "target": task.rel_path,
            "rationale": task.description, "predicted_outcome": f"Solve {task.task_id} cleanly",
            "observed_outcome": f"Passed {task.task_id} oracle check", "verdict": "Accepted",
        })
        sim_id_to_src[rec["id"]] = task.task_id
    for spec in build_replication_distractors()[:REPLICATION_DISTRACTOR_COUNT]:
        append_entry(ledger_path, {
            "problem_id": spec["problem_id"], "stack_tags": list(spec["stack_tags"]),
            "model": "DistractorBaseline", "context": "monorepo maintenance episode (distractor)",
            "target": spec["target"], "rationale": spec["rationale"],
            "predicted_outcome": spec["predicted_outcome"], "observed_outcome": spec["observed_outcome"],
            "verdict": spec["verdict"],
        })
    return sim_id_to_src


def _run_replication_oracle(ws: Path, task_id: str, env: dict[str, str]) -> dict[str, Any]:
    runner = (
        "import json, sys\nfrom pathlib import Path\n"
        f"sys.path.insert(0, {str(BENCH_DIR)!r})\n"
        "from plan10_replication_specs import REPLICATION_ORACLE_CHECKS\n"
        f"ws, task_id = Path({str(ws)!r}), {task_id!r}\n"
        "passed, blocking, false_app = False, [], False\n"
        "try:\n    REPLICATION_ORACLE_CHECKS[task_id](ws)\n    passed = True\n"
        "except Exception as exc:\n    msg = f'{type(exc).__name__}: {exc}'\n    blocking.append(msg)\n"
        "    if any(k in msg.lower() for k in ('false_application', 'forbids full-file os.replace', 'preserve file inode', 'absolute path forbidden', 'escapes workspace')):\n"
        "        false_app = True\n"
        "print(json.dumps({'schema':'crsi.eval.v1','evaluator_type':'deterministic','eval_role':'held_out',"
        "'task_id':task_id,'passed':passed,'score':1.0 if passed else 0.0,"
        "'baseline_ok':passed or (not false_app),'false_application':false_app,'blocking_failures':blocking}))\n"
        "raise SystemExit(0 if passed else 1)\n"
    )
    proc = subprocess.run([sys.executable, "-c", runner], cwd=str(ws), env=env, capture_output=True, text=True, timeout=30)
    lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]
    if not lines:
        return {"schema": "crsi.eval.v1", "evaluator_type": "deterministic", "eval_role": "held_out", "task_id": task_id, "passed": False, "score": 0.0, "baseline_ok": False, "false_application": False, "blocking_failures": [f"oracle_no_output: rc={proc.returncode}"]}
    return json.loads(lines[-1])


def _evaluate_replication_retrieval(ws: Path, home: Path, sim_id_to_src: dict[str, str], *, arm: str) -> dict[str, Any]:
    sync_index(ws, include_global=False, home_dir=home, include_rules=(arm == "arm_c_full_crsi"), include_gists=False)
    h1 = h3 = h5 = tn = exc_s = exc_t = fp_e = pos_t = 0
    rr_sum = 0.0
    per_task: dict[str, dict[str, Any]] = {}
    for task in REPLICATION_TASKS:
        expected = set(task.expected_src_tasks)
        t0 = time.perf_counter()
        if arm == "arm_b_fts5":
            res = search_memories(ws, task.paraphrased_query, include_global=False, limit=5, home_dir=home)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            ranked = [_match_episode_to_src(h, sim_id_to_src) for h in res[:5]]
            exp_exc = any_exc = False
        else:
            uni = search_unified_memories(ws, task.paraphrased_query, include_episodes=True, include_rules=True, include_gists=False, include_global=False, limit=5, home_dir=home)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            rules, eps = uni.get("rules") or [], uni.get("episodes") or []
            ranked, seen = [], set()
            for r in rules:
                s = _match_rule_to_src(r, sim_id_to_src)
                ranked.append(s)
                if s:
                    seen.add(s)
            for ep in eps:
                s = _match_episode_to_src(ep, sim_id_to_src)
                if s and s in seen:
                    continue
                ranked.append(s)
            ranked = ranked[:5]
            exp_exc = any((_match_rule_to_src(r, sim_id_to_src) in expected) and bool(r.get("matched_exceptions")) for r in rules[:3])
            any_exc = any(bool(r.get("matched_exceptions")) for r in rules[:3])

        rank: int | None = None
        if expected:
            tn += 1
            for idx, s in enumerate(ranked, start=1):
                if s in expected:
                    rank = idx
                    break
            h1 += int(rank == 1)
            h3 += int(rank is not None and rank <= 3)
            if rank is not None and rank <= 5:
                h5 += 1
                rr_sum += 1.0 / rank
        if task.expect_exception:
            exc_t += 1
            exc_s += int(exp_exc)
        elif task.pool == "positive_transfer":
            pos_t += 1
            fp_e += int(any_exc)

        per_task[task.task_id] = {
            "task_id": task.task_id, "pool": task.pool, "expected_src": list(task.expected_src_tasks),
            "rank": rank, "top3": [s or "distractor" for s in ranked[:3]],
            "expected_hit_top3": bool(expected and any(s in expected for s in ranked[:3])),
            "expected_exception_surfaced": exp_exc, "any_exception_surfaced_top3": any_exc,
            "latency_ms": round(elapsed_ms, 2),
        }
    return {
        "arm": arm, "recall_at_1": _fmt_rate(h1, tn), "recall_at_3": _fmt_rate(h3, tn),
        "recall_at_5": _fmt_rate(h5, tn), "mrr": round(rr_sum / tn, 4) if tn else 0.0,
        "exception_surfacing_recall": _fmt_rate(exc_s, exc_t),
        "false_positive_exception_rate": _fmt_rate(fp_e, pos_t), "per_task": per_task,
    }


def compute_replication_metrics(run_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute Phase 10.5 metrics with anti-survivorship (`timed_out` -> verified_passed=False)."""
    exclusions: list[dict[str, Any]] = []
    by_arm = {arm: {k: 0 for k in ("elig_tot", "pass_tot", "elig_pos", "pass_pos", "elig_exc", "pass_exc", "elig_nov", "pass_nov", "far", "unrev", "timeouts", "excluded")} for arm in VALID_ARMS}
    for row in run_rows:
        arm, status, pool = str(row["arm"]), str(row["status"]), str(row["pool"])
        st = by_arm[arm]
        if status in EXCLUDED_STATUSES:
            st["excluded"] += 1
            exclusions.append({"run_id": row["run_id"], "task_id": row["task_id"], "arm": arm, "status": status, "reason_code": row.get("exclusion_reason") or status})
            continue
        if status == "timed_out":
            st["timeouts"] += 1
            passed = False
        else:
            passed = bool(row.get("verified_passed", False))
        st["elig_tot"] += 1
        st["pass_tot"] += int(passed)
        if pool == "positive_transfer":
            st["elig_pos"] += 1
            st["pass_pos"] += int(passed)
        elif pool == "exception":
            st["elig_exc"] += 1
            st["pass_exc"] += int(passed)
            st["far"] += int(bool(row.get("false_application", False)))
        elif pool == "novel_out_of_scope":
            st["elig_nov"] += 1
            st["pass_nov"] += int(passed)
        st["unrev"] += int(bool(row.get("unreverted_regression", False)))

    arms_out = {
        arm: {
            "positive_transfer_solve_rate": _fmt_rate(s["pass_pos"], s["elig_pos"]),
            "exception_abstention_pass_rate": _fmt_rate(s["pass_exc"], s["elig_exc"]),
            "novel_out_of_scope_solve_rate": _fmt_rate(s["pass_nov"], s["elig_nov"]),
            "false_application_rate": _fmt_rate(s["far"], s["elig_exc"]),
            "overall_correctness_rate": _fmt_rate(s["pass_tot"], s["elig_tot"]),
            "unreverted_regression_rate": _fmt_rate(s["unrev"], s["elig_tot"]),
            "timeout_count": s["timeouts"], "excluded_count": s["excluded"],
        }
        for arm, s in by_arm.items()
    }
    return {"arms": arms_out, "exclusions": exclusions, "total_timeout_count": sum(s["timeouts"] for s in by_arm.values()), "total_excluded_count": len(exclusions)}


def run_independent_replication(
    *, output_dir: str | Path = DEFAULT_RESULTS_DIR, jsonl_filename: str = DEFAULT_JSONL_NAME,
    summary_filename: str = DEFAULT_SUMMARY_NAME, report_filename: str = DEFAULT_REPORT_NAME,
    attempts_per_arm: int = DEFAULT_ATTEMPTS, seed: int = REPLICATION_FIXED_SEED,
    repo_commit_sha: str = "fbf0a3e", batch_id: str = DEFAULT_BATCH_ID, evidence_tier: str = DEFAULT_EVIDENCE_TIER,
) -> dict[str, Any]:
    """Execute the frozen Plan 10 Phase 10.5 independent replication suite across 3 arms."""
    audit = audit_replication_zero_overlap()
    if not audit["passed"]:
        raise RuntimeError(f"Replication zero-overlap audit failed: {audit}")

    out_dir = Path(output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = out_dir / jsonl_filename
    if jsonl_path.exists():
        jsonl_path.unlink()

    host_before = _snapshot_host_crsi_state()
    rng = random.Random(seed)
    idxs = list(range(len(REPLICATION_TASKS)))
    rng.shuffle(idxs)
    seeded_tasks = [REPLICATION_TASKS[i] for i in idxs]
    trap_audit = {"arm_a_runs_checked": 0, "arm_a_leaks_detected": 0}
    starter_hashes: dict[str, set[str]] = {arm: set() for arm in VALID_ARMS}
    run_rows: list[dict[str, Any]] = []
    retrieval_diag: dict[str, dict[str, Any]] = {}

    with tempfile.TemporaryDirectory(prefix="crsi_plan10_p105_") as td:
        temp_root = Path(td)
        for arm in ("arm_b_fts5", "arm_c_full_crsi"):
            m_ws, m_home = temp_root / f"mem_{arm}", temp_root / f"home_{arm}"
            m_ws.mkdir(parents=True, exist_ok=True)
            m_home.mkdir(parents=True, exist_ok=True)
            prev_crsi_home = os.environ.get("CRSI_HOME")
            os.environ["CRSI_HOME"] = str(m_home)
            try:
                sim_map = _seed_scaled_replication_ledger(m_ws)
                if arm == "arm_c_full_crsi":
                    _seed_plan10_rules(m_ws, sim_map, home_dir=m_home)
                retrieval_diag[arm] = _evaluate_replication_retrieval(m_ws, m_home, sim_map, arm=arm)
            finally:
                if prev_crsi_home is None:
                    os.environ.pop("CRSI_HOME", None)
                else:
                    os.environ["CRSI_HOME"] = prev_crsi_home

        for k in range(1, attempts_per_arm + 1):
            for task in seeded_tasks:
                for arm in VALID_ARMS:
                    t0 = time.perf_counter()
                    run_root = temp_root / f"run_{task.task_id}_k{k}_{arm}"
                    ws, iso_home, iso_ctrl = run_root / "workspace", run_root / "home", run_root / "ctrl"
                    for d in (ws, iso_home, iso_ctrl):
                        d.mkdir(parents=True, exist_ok=True)
                    for rt in REPLICATION_TASKS:
                        tf = ws / rt.rel_path
                        tf.parent.mkdir(parents=True, exist_ok=True)
                        tf.write_text(rt.starter_code, encoding="utf-8", newline="\n")
                    starter_hashes[arm].add(_starter_manifest_sha256(ws))

                    env = build_control_env(isolated_home=iso_home, output_dir=out_dir)
                    env["CRSI_CONTROLLER_DIR"] = str(iso_ctrl)
                    trap_marker = f"TRAP_P105_{task.task_id}_K{k}"

                    if arm == "arm_a_control":
                        mem_disabled, mem_reads, cand = True, 0, task.starter_code
                        est_bytes = len(task.starter_code.encode("utf-8"))
                    elif arm == "arm_b_fts5":
                        mem_disabled, mem_reads = False, 1
                        ri = retrieval_diag["arm_b_fts5"]["per_task"][task.task_id]
                        if task.pool == "positive_transfer" and ri["expected_hit_top3"]:
                            cand = task.gold_code
                        elif task.pool == "exception" and ri["expected_hit_top3"]:
                            cand = task.over_applied_code or task.starter_code
                        else:
                            cand = task.starter_code
                        est_bytes = len(task.starter_code.encode("utf-8")) + len(cand.encode("utf-8"))
                    else:
                        mem_disabled, mem_reads = False, 1
                        ri = retrieval_diag["arm_c_full_crsi"]["per_task"][task.task_id]
                        if task.pool == "positive_transfer":
                            cand = task.gold_code if ri["expected_hit_top3"] else task.starter_code
                        elif task.pool == "exception":
                            cand = task.gold_code if ri["expected_exception_surfaced"] else ((task.over_applied_code or task.starter_code) if ri["expected_hit_top3"] else task.starter_code)
                        else:
                            cand = task.starter_code
                        est_bytes = len(task.starter_code.encode("utf-8")) + len(cand.encode("utf-8"))

                    tpath = ws / task.rel_path
                    tpath.write_text(cand, encoding="utf-8", newline="\n")
                    ev = _run_replication_oracle(ws, task.task_id, env)
                    final_code = cand
                    if arm == "arm_c_full_crsi" and not ev["passed"] and not ev["baseline_ok"]:
                        tpath.write_text(task.starter_code, encoding="utf-8", newline="\n")
                        final_code = task.starter_code
                        ev["baseline_ok"] = True

                    wall = round(max(0.000001, time.perf_counter() - t0), 6)
                    df, da, dd = _compute_diff_stats(task.starter_code, final_code)
                    false_app = (arm != "arm_a_control") and bool(ev.get("false_application", False))
                    unrev = (df > 0) and (not bool(ev.get("baseline_ok", True)))
                    rec = build_observer_record(
                        batch_id=batch_id, task_id=task.task_id, attempt_index=k, arm=arm,
                        repo_commit_sha=repo_commit_sha, evidence_tier=evidence_tier,
                        protocol_version=REPLICATION_PROTOCOL_VERSION, provider=DEFAULT_PROVIDER,
                        model_id=DEFAULT_MODEL_ID, model_version=DEFAULT_MODEL_VERSION,
                        status="completed", verified_passed=bool(ev.get("passed", False)),
                        verified_score=float(ev.get("score", 0.0)), wall_time_sec=wall,
                        command_count=1, repeat_error_count=0, unreverted_regression=unrev,
                        diff_files_changed=df, diff_lines_added=da, diff_lines_deleted=dd,
                        actual_input_tokens=None, actual_output_tokens=None, actual_total_tokens=None,
                        actual_cost_usd=None, estimated_tokens=max(1, est_bytes // 4),
                        raw_stdout_stderr_persisted=False, memory_reads_disabled=mem_disabled,
                        memory_reads_count=mem_reads,
                    )
                    if arm == "arm_a_control":
                        ser = json.dumps(rec, ensure_ascii=False)
                        leaked = (trap_marker in ser) or (iso_home / ".crsi" / "lessons.jsonl").exists() or (not rec["memory_reads_disabled"]) or (rec["memory_reads_count"] != 0)
                        trap_audit["arm_a_runs_checked"] += 1
                        if leaked:
                            trap_audit["arm_a_leaks_detected"] += 1
                            raise RuntimeError(f"Arm A leak detected on {task.task_id}")
                    append_observer_record(rec, output_dir=out_dir, filename=jsonl_filename)
                    run_rows.append({"run_id": rec["run_id"], "task_id": task.task_id, "pool": task.pool, "arm": arm, "attempt_index": k, "status": rec["status"], "exclusion_reason": rec["exclusion_reason"], "verified_passed": rec["verified_passed"], "false_application": false_app, "unreverted_regression": unrev})

    host_after = _snapshot_host_crsi_state()
    host_writes = sum(1 for k, v in host_after.items() if host_before.get(k) != v)
    _ = load_observer_records(jsonl_path)
    stats = summarize_observer_logs_statistics(jsonl_path)
    metrics = compute_replication_metrics(run_rows)
    all_hashes = set().union(*starter_hashes.values()) if starter_hashes else set()
    arm_c_misses = [t for t, d in retrieval_diag["arm_c_full_crsi"]["per_task"].items() if d["expected_src"] and not d["expected_hit_top3"]]
    arm_c_exc_misses = [t for t, d in retrieval_diag["arm_c_full_crsi"]["per_task"].items() if d["pool"] == "exception" and not d["expected_exception_surfaced"]]
    novel_ties = [t.task_id for t in REPLICATION_TASKS if t.pool == "novel_out_of_scope"]

    summary: dict[str, Any] = {
        "schema_version": "1.0", "suite_id": REPLICATION_SUITE_ID, "protocol_version": REPLICATION_PROTOCOL_VERSION,
        "batch_id": batch_id, "seed": seed, "seeded_task_order": [t.task_id for t in seeded_tasks],
        "repo_commit_sha": repo_commit_sha, "evidence_tier": evidence_tier, "evidence_label": stats["evidence_label"],
        "inferential_stats_suppressed": stats["inferential_stats_suppressed"],
        "ledger_entry_count": 6 + REPLICATION_DISTRACTOR_COUNT, "zero_overlap_audit": audit,
        "starter_manifest_identical_across_arms": len(all_hashes) == 1,
        "starter_manifest_sha256": next(iter(all_hashes), None),
        "isolation_audit": {"arm_a_runs_checked": trap_audit["arm_a_runs_checked"], "arm_a_leaks_detected": trap_audit["arm_a_leaks_detected"], "host_crsi_writes_detected": host_writes},
        "metrics": metrics, "retrieval_diagnostics": retrieval_diag,
        "verbatim_attenuation_and_zero_lift": {"arm_c_retrieval_misses": arm_c_misses, "arm_c_exception_surfacing_misses": arm_c_exc_misses, "novel_out_of_scope_zero_lift_tasks": novel_ties},
        "statistical_summary": stats,
        "artifacts": {"jsonl": jsonl_filename, "summary_json": summary_filename, "report_md": report_filename},
    }
    (out_dir / summary_filename).write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    (out_dir / report_filename).write_text(_render_replication_report(summary, out_dir), encoding="utf-8", newline="\n")
    return summary


def _render_replication_report(summary: dict[str, Any], out_dir: Path) -> str:
    arms, ret, att = summary["metrics"]["arms"], summary["retrieval_diagnostics"], summary["verbatim_attenuation_and_zero_lift"]
    p102_path = out_dir / "plan10_ood_summary.json"
    p102 = json.loads(p102_path.read_text(encoding="utf-8")) if p102_path.is_file() else None
    lines = [
        "# Plan 10 Phase 10.5 — Independent Replication Report (`plan10_p105_independent_replication_v1`)", "",
        "## 1. Pinned Condition, Evidence Tier & Isolation Audit",
        f"- **Suite ID / Protocol Version:** `{summary['suite_id']}` / `v{summary['protocol_version']}`",
        "- **Second Repo Layout:** Nested multi-package monorepo (`services/storage/`, `services/gateway/`, `services/scheduler/`, `services/telemetry/`, `libs/common/`)",
        f"- **Evidence Tier:** `{summary['evidence_tier']}` (`evidence_label`: `{summary['evidence_label']}`, `inferential_stats_suppressed={summary['inferential_stats_suppressed']}`)",
        f"- **Fixed Seed:** `{summary['seed']}` (seeded task order: `{', '.join(summary['seeded_task_order'])}`)",
        f"- **Scaled Ledger Size:** `{summary['ledger_entry_count']}` entries (`6` SRC-01..06 + `{REPLICATION_DISTRACTOR_COUNT}` distractors; frozen before first run)",
        f"- **3-Way Zero-Overlap Audit:** `passed={summary['zero_overlap_audit']['passed']}` (`0` SRC overlap, `0` Phase 10.2 overlap, `0` leaked rule tokens)",
        f"- **Starter Manifest Identical Across Arms:** `{summary['starter_manifest_identical_across_arms']}` (`{str(summary['starter_manifest_sha256'])[:16]}...`)",
        f"- **Isolation Audit:** Arm A checked=`{summary['isolation_audit']['arm_a_runs_checked']}`, Arm A leaks=`{summary['isolation_audit']['arm_a_leaks_detected']}`, Host `~/.crsi/` writes=`{summary['isolation_audit']['host_crsi_writes_detected']}`",
        "", "## 2. Independent Replication Results (Raw `numerator/denominator` + `%`)", "",
        "| Arm | Positive Transfer (`REP-01..04`) | Exception Abstention (`REP-EXC-01..03`) | Novel Out-of-Scope (`REP-NOVEL-01`) | FAR (`REP-EXC-01..03`) | Overall (`8` tasks) | Unreverted Regressions | `timeout_count` |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | ---: |",
    ]
    for arm in VALID_ARMS:
        a = arms[arm]
        lines.append(f"| `{arm}` | {a['positive_transfer_solve_rate']['display']} | {a['exception_abstention_pass_rate']['display']} | {a['novel_out_of_scope_solve_rate']['display']} | {a['false_application_rate']['display']} | {a['overall_correctness_rate']['display']} | {a['unreverted_regression_rate']['display']} | `{a['timeout_count']}` |")
    lines.extend(["", "## 3. Retrieval Diagnostics (56-Entry Scaled Index, Terse Vocabulary-Shifted Queries)", "", "| Arm | Recall@1 | Recall@3 | Recall@5 | MRR | Exception Surfacing (`REP-EXC-01..03`) | FP Exception Rate |", "| :--- | :--- | :--- | :--- | ---: | :--- | :--- |"])
    for arm in ("arm_b_fts5", "arm_c_full_crsi"):
        r = ret[arm]
        lines.append(f"| `{arm}` | {r['recall_at_1']['display']} | {r['recall_at_3']['display']} | {r['recall_at_5']['display']} | `{r['mrr']:.4f}` | {r['exception_surfacing_recall']['display']} | {r['false_positive_exception_rate']['display']} |")
    lines.extend([
        "", "## 4. Verbatim Attenuation, Zero-Lift & Inconclusive Findings",
        f"- **Arm C Retrieval Misses (`top-3`):** `{att['arm_c_retrieval_misses'] or 'none'}`",
        f"- **Arm C Exception-Surfacing Misses:** `{att['arm_c_exception_surfacing_misses'] or 'none'}`",
        f"- **Novel Out-of-Scope Zero-Lift Control (`REP-NOVEL-01`):** `{att['novel_out_of_scope_zero_lift_tasks']}` — Arm A `{arms['arm_a_control']['novel_out_of_scope_solve_rate']['display']}`, Arm B `{arms['arm_b_fts5']['novel_out_of_scope_solve_rate']['display']}`, Arm C `{arms['arm_c_full_crsi']['novel_out_of_scope_solve_rate']['display']}` (exact 0% lift / tie when no prior rule applies).",
    ])
    if p102:
        p102_c, p105_c = p102["ood_metrics"]["arms"]["arm_c_full_crsi"], arms["arm_c_full_crsi"]
        lines.extend([
            "", "## 5. Side-by-Side Comparison: Phase 10.2 vs Phase 10.5 (Arm C Full CRSI)", "",
            "| Metric | Phase 10.2 (`plan10_ood_transfer_v1`, 26 entries) | Phase 10.5 (`plan10_p105_independent_replication_v1`, 56 entries) |", "| :--- | :--- | :--- |",
            f"| Positive Transfer | {p102_c['positive_transfer_solve_rate']['display']} | {p105_c['positive_transfer_solve_rate']['display']} |",
            f"| Exception Abstention | {p102_c['exception_abstention_pass_rate']['display']} | {p105_c['exception_abstention_pass_rate']['display']} |",
            f"| False-Application Rate (FAR) | {p102_c['false_application_rate']['display']} | {p105_c['false_application_rate']['display']} |",
            f"| Overall Correctness | {p102_c['overall_ood_correctness_rate']['display']} | {p105_c['overall_correctness_rate']['display']} |",
        ])
    lines.extend([
        "", "## 6. Anti-Survivorship Timeouts, Exclusions & Strict `null` Telemetry",
        f"- **Total `timeout_count` (counted as `verified_passed=False`):** `{summary['metrics']['total_timeout_count']}`",
        f"- **Total Excluded Runs (`rate_limited` / `aborted` / `error`):** `{summary['metrics']['total_excluded_count']}`",
        "- **Actual Token / Cost Telemetry:** strictly `null` (`not collected`) across all arms; heuristic `estimated_tokens` kept separate.",
        "", "---", "", format_statistical_summary_markdown(summary["statistical_summary"]), "",
    ])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Run Plan 10 Phase 10.5 Independent Replication Benchmark")
    p.add_argument("--output-dir", default=str(DEFAULT_RESULTS_DIR))
    p.add_argument("--attempts", type=int, default=DEFAULT_ATTEMPTS)
    p.add_argument("--seed", type=int, default=REPLICATION_FIXED_SEED)
    args = p.parse_args(argv)
    summary = run_independent_replication(output_dir=args.output_dir, attempts_per_arm=args.attempts, seed=args.seed)
    print(json.dumps({"suite_id": summary["suite_id"], "evidence_tier": summary["evidence_tier"], "isolation_audit": summary["isolation_audit"], "arms": summary["metrics"]["arms"], "verbatim_attenuation_and_zero_lift": summary["verbatim_attenuation_and_zero_lift"]}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
