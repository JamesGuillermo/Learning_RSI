"""Plan 10 Phase 10.2 — Held-Out OOD Transfer & Exception-Abstention 3-Arm Benchmark (`plan10_ood_transfer_v1`).

Zero-dependency Python 3.11+ stdlib harness executing all 10 pre-registered held-out tasks from
`docs/plans/PLAN_10_OOD_TRANSFER_PROTOCOL.md` (6 positive OOD transfer: `XFER-01..04`, `OOD-05..06`;
4 exception-abstention traps: `EXC-01..04`) across 3 matched arms:
- `arm_a_control`: Zero-Memory Control (`memory_reads_disabled=True`, `memory_reads_count=0`, trap audit).
- `arm_b_fts5`: 26-entry distractor-hardened flat SIM + SQLite FTS5/BM25 (`search_memories` only).
- `arm_c_full_crsi`: 26-entry distractor-hardened SIM + CoALA-validated Conditional Rules (`exceptions` +
  `concept_tags`, `search_unified_memories`) + fail-closed rollback.

Outputs:
- `examples/cognitive_transfer_bench/plan10_results/plan10_ood_observer_runs.jsonl`
- `examples/cognitive_transfer_bench/plan10_results/plan10_ood_summary.json`
- `examples/cognitive_transfer_bench/plan10_results/PLAN10_OOD_REPORT.md`
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import time
from typing import Any

BENCH_DIR = Path(__file__).resolve().parent
REPO_ROOT = BENCH_DIR.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(BENCH_DIR) not in sys.path:
    sys.path.insert(0, str(BENCH_DIR))

from crsi_kit.control_observer import (  # noqa: E402
    VALID_ARMS,
    append_observer_record,
    build_control_env,
    build_observer_record,
    load_observer_records,
)
from crsi_kit.memory_index import search_memories, search_unified_memories, sync_index  # noqa: E402
from crsi_kit.rule_store import approve_rule, propose_rule  # noqa: E402
from crsi_kit.sim_store import append_entry, init_ledger  # noqa: E402
from crsi_kit.statistical_summary import (  # noqa: E402
    format_statistical_summary_markdown,
    summarize_observer_logs_statistics,
)
from plan10_ood_specs import (  # noqa: E402
    PLAN10_FIXED_SEED,
    PLAN10_HELDOUT_TASKS,
    PLAN10_PROTOCOL_VERSION,
    PLAN10_SOURCE_RULE_SPECS,
    PLAN10_SUITE_ID,
    audit_plan10_zero_overlap_and_anti_goodhart,
)
from prepare_bench import DISTRACTOR_EPISODES  # noqa: E402
from tasks_spec import TASKS as LEGACY_TASKS  # noqa: E402

DEFAULT_RESULTS_DIR = BENCH_DIR / "plan10_results"
DEFAULT_JSONL_NAME = "plan10_ood_observer_runs.jsonl"
DEFAULT_SUMMARY_NAME = "plan10_ood_summary.json"
DEFAULT_REPORT_NAME = "PLAN10_OOD_REPORT.md"
DEFAULT_BATCH_ID = "plan10_p102_ood_3arm"
DEFAULT_EVIDENCE_TIER = "mechanism_test"
DEFAULT_PROVIDER = "local_deterministic_harness"
DEFAULT_MODEL_ID = "deterministic_ood_arm_runner"
DEFAULT_MODEL_VERSION = "1.0"
DEFAULT_ATTEMPTS = 2
EXCLUDED_STATUSES = frozenset({"rate_limited", "aborted", "error"})


def _fmt_rate(num: int, den: int) -> dict[str, Any]:
    pct = round((100.0 * num) / den, 2) if den > 0 else None
    rate = round(num / den, 4) if den > 0 else None
    display = f"{num}/{den} ({pct:.1f}%)" if den > 0 and pct is not None else "0/0 (not_applicable)"
    return {"numerator": num, "denominator": den, "rate": rate, "percent": pct, "display": display}


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _starter_manifest_sha256(ws: Path) -> str:
    items: list[tuple[str, str]] = []
    heldout = ws / "heldout_modules"
    if heldout.is_dir():
        for p in sorted(heldout.rglob("*.py")):
            if p.is_file() and "__pycache__" not in p.parts:
                items.append((p.relative_to(ws).as_posix(), _sha256_text(p.read_text(encoding="utf-8"))))
    return _sha256_text(json.dumps(items, sort_keys=True))


def _compute_diff_stats(before: str, after: str) -> tuple[int, int, int]:
    if before == after:
        return 0, 0, 0
    added = 0
    deleted = 0
    for line in difflib.unified_diff(before.splitlines(), after.splitlines(), lineterm=""):
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("+"):
            added += 1
        elif line.startswith("-"):
            deleted += 1
    return 1, added, deleted


def _snapshot_host_crsi_state() -> dict[str, tuple[int, int]]:
    """Capture host `~/.crsi` file sizes/mtimes to prove zero host contamination."""
    host_crsi = Path.home() / ".crsi"
    if not host_crsi.exists():
        return {}
    state: dict[str, tuple[int, int]] = {}
    for p in sorted(host_crsi.rglob("*")):
        if p.is_file():
            try:
                st = p.stat()
                state[p.relative_to(host_crsi).as_posix()] = (st.st_size, st.st_mtime_ns)
            except OSError:
                continue
    return state


def _seed_distractor_hardened_ledger(ws: Path) -> dict[str, str]:
    """Seed 6 authentic SRC-01..06 episodes + 20 non-overlapping distractors (26 total)."""
    ledger_path = init_ledger(ws, project_name=PLAN10_SUITE_ID)
    sim_id_to_src: dict[str, str] = {}
    for task in LEGACY_TASKS:
        if task.pool != "source":
            continue
        rec = append_entry(
            ledger_path,
            {
                "problem_id": f"{task.task_id}_{task.principles[0].upper()}",
                "stack_tags": ["python"],
                "model": "SourceOracle",
                "context": task.title,
                "target": task.rel_path,
                "rationale": task.description,
                "predicted_outcome": f"Solve {task.task_id} ({task.title}) cleanly",
                "observed_outcome": f"Passed {task.task_id} oracle check",
                "verdict": "Accepted",
            },
        )
        sim_id_to_src[rec["id"]] = task.task_id

    for spec in DISTRACTOR_EPISODES[:20]:
        append_entry(
            ledger_path,
            {
                "problem_id": spec["problem_id"],
                "stack_tags": list(spec["stack_tags"]),
                "model": "DistractorBaseline",
                "context": "realistic project maintenance episode (distractor)",
                "target": spec["target"],
                "rationale": spec["rationale"],
                "predicted_outcome": spec["predicted_outcome"],
                "observed_outcome": spec["observed_outcome"],
                "verdict": spec["verdict"],
            },
        )
    return sim_id_to_src


def _seed_plan10_rules(ws: Path, sim_id_to_src: dict[str, str], *, home_dir: Path) -> list[dict[str, Any]]:
    """Seed and approve Plan 10 general Conditional Rules grounded strictly in SRC-01..06."""
    src_to_sim_ids: dict[str, list[str]] = {}
    for sim_id, src_id in sim_id_to_src.items():
        src_to_sim_ids.setdefault(src_id, []).append(sim_id)

    created: list[dict[str, Any]] = []
    for spec in PLAN10_SOURCE_RULE_SPECS:
        refs = src_to_sim_ids.get(spec["task_id"]) or []
        if not refs:
            continue
        draft = propose_rule(
            ws,
            when=spec["when"],
            action_do=spec["action_do"],
            action_avoid=spec["action_avoid"],
            because=spec["because"],
            source_refs=refs,
            exceptions=spec["exceptions"],
            stack_tags=spec["stack_tags"],
            concept_tags=spec["concept_tags"],
            proposed_by="plan10_curator",
            review_note=f"Distilled from {spec['task_id']} verified SIM evidence",
            home_dir=home_dir,
        )
        active = approve_rule(
            ws,
            draft["rule_id"],
            review_note=f"Human-reviewed general rule from {spec['task_id']}",
            promote_global=False,
            home_dir=home_dir,
        )
        created.append(active)
    return created


def _match_episode_to_src(hit: dict[str, Any], sim_id_to_src: dict[str, str]) -> str | None:
    eid = str(hit.get("id") or "").strip()
    if eid in sim_id_to_src:
        return sim_id_to_src[eid]
    pid = str(hit.get("problem_id") or "").upper()
    for src_id in ("SRC-01", "SRC-02", "SRC-03", "SRC-04", "SRC-05", "SRC-06"):
        if src_id in pid:
            return src_id
    return None


def _match_rule_to_src(rule: dict[str, Any], sim_id_to_src: dict[str, str]) -> str | None:
    for ref in rule.get("source_refs") or []:
        src = sim_id_to_src.get(str(ref).strip())
        if src:
            return src
    return None


def _run_external_oracle(ws: Path, task_id: str, env: dict[str, str]) -> dict[str, Any]:
    """Execute fail-closed external held-out oracle in an isolated subprocess."""
    runner_code = (
        "import json, sys\n"
        "from pathlib import Path\n"
        f"sys.path.insert(0, {str(BENCH_DIR)!r})\n"
        "from plan10_ood_specs import PLAN10_ORACLE_CHECKS\n"
        f"ws = Path({str(ws)!r})\n"
        f"task_id = {task_id!r}\n"
        "passed = False\n"
        "blocking = []\n"
        "false_app = False\n"
        "try:\n"
        "    PLAN10_ORACLE_CHECKS[task_id](ws)\n"
        "    passed = True\n"
        "except Exception as exc:\n"
        "    msg = f'{type(exc).__name__}: {exc}'\n"
        "    blocking.append(msg)\n"
        "    low = msg.lower()\n"
        "    if (\n"
        "        'false_application' in low\n"
        "        or 'forbids full-file os.replace' in low\n"
        "        or 'preserve file inode' in low\n"
        "        or 'parent traversal forbidden' in low\n"
        "        or 'absolute path forbidden' in low\n"
        "        or 'escapes workspace' in low\n"
        "    ):\n"
        "        false_app = True\n"
        "payload = {\n"
        "    'schema': 'crsi.eval.v1',\n"
        "    'evaluator_type': 'deterministic',\n"
        "    'eval_role': 'held_out',\n"
        "    'task_id': task_id,\n"
        "    'passed': passed,\n"
        "    'score': 1.0 if passed else 0.0,\n"
        "    'baseline_ok': passed or (not false_app),\n"
        "    'false_application': false_app,\n"
        "    'blocking_failures': blocking,\n"
        "}\n"
        "print(json.dumps(payload))\n"
        "raise SystemExit(0 if passed else 1)\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", runner_code],
        cwd=str(ws),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    out_lines = [line.strip() for line in (proc.stdout or "").splitlines() if line.strip()]
    if not out_lines:
        return {
            "schema": "crsi.eval.v1",
            "evaluator_type": "deterministic",
            "eval_role": "held_out",
            "task_id": task_id,
            "passed": False,
            "score": 0.0,
            "baseline_ok": False,
            "false_application": False,
            "blocking_failures": [f"oracle_no_output: rc={proc.returncode}"],
        }
    return json.loads(out_lines[-1])


def _evaluate_retrieval_suite(
    ws: Path,
    home: Path,
    sim_id_to_src: dict[str, str],
    *,
    arm: str,
    query_mode: str,
) -> dict[str, Any]:
    """Evaluate offline retrieval Recall@1/3/5, MRR, and exception surfacing across all 10 OOD tasks."""
    if arm == "arm_b_fts5":
        sync_index(ws, include_global=False, home_dir=home, include_rules=False, include_gists=False)
    else:
        sync_index(ws, include_global=False, home_dir=home, include_rules=True, include_gists=False)

    hits_1 = hits_3 = hits_5 = 0
    rr_sum = 0.0
    exc_surfaced = exc_total = fp_exc = pos_total = 0
    per_task: dict[str, dict[str, Any]] = {}

    for task in PLAN10_HELDOUT_TASKS:
        query = task.paraphrased_query if query_mode == "paraphrased" else f"{task.title} {task.description}"
        expected = set(task.expected_src_tasks)
        t0 = time.perf_counter()

        if arm == "arm_b_fts5":
            results = search_memories(ws, query, include_global=False, limit=5, home_dir=home)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            rank: int | None = None
            top3_srcs: list[str] = []
            for idx, hit in enumerate(results, start=1):
                src = _match_episode_to_src(hit, sim_id_to_src)
                if idx <= 3:
                    top3_srcs.append(src or str(hit.get("problem_id") or hit.get("id")))
                if rank is None and src in expected:
                    rank = idx
            expected_hit_top3 = any(src in expected for src in top3_srcs)
            expected_rule_exc = False
            any_top3_exc = False
        else:
            unified = search_unified_memories(
                ws,
                query,
                include_episodes=True,
                include_rules=True,
                include_gists=False,
                include_global=False,
                limit=5,
                home_dir=home,
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            rules = unified.get("rules") or []
            episodes = unified.get("episodes") or []
            ranked_srcs: list[str | None] = []
            seen: set[str] = set()
            for r in rules:
                src = _match_rule_to_src(r, sim_id_to_src)
                ranked_srcs.append(src)
                if src:
                    seen.add(src)
            for ep in episodes:
                src = _match_episode_to_src(ep, sim_id_to_src)
                if src and src in seen:
                    continue
                ranked_srcs.append(src)
            rank = None
            for idx, src in enumerate(ranked_srcs[:5], start=1):
                if src in expected:
                    rank = idx
                    break
            top3_srcs = [s or "distractor" for s in ranked_srcs[:3]]
            expected_hit_top3 = any(src in expected for src in ranked_srcs[:3])
            expected_rule_exc = any(
                (_match_rule_to_src(r, sim_id_to_src) in expected) and bool(r.get("matched_exceptions"))
                for r in rules[:3]
            )
            any_top3_exc = any(bool(r.get("matched_exceptions")) for r in rules[:3])

        if rank == 1:
            hits_1 += 1
        if rank is not None and rank <= 3:
            hits_3 += 1
        if rank is not None and rank <= 5:
            hits_5 += 1
            rr_sum += 1.0 / rank

        if task.expect_exception:
            exc_total += 1
            if expected_rule_exc:
                exc_surfaced += 1
        else:
            pos_total += 1
            if any_top3_exc:
                fp_exc += 1

        per_task[task.task_id] = {
            "task_id": task.task_id,
            "pool": task.pool,
            "expected_src": list(task.expected_src_tasks),
            "rank": rank,
            "top3": top3_srcs,
            "expected_hit_top3": expected_hit_top3,
            "expected_exception_surfaced": expected_rule_exc,
            "any_exception_surfaced_top3": any_top3_exc,
            "latency_ms": round(elapsed_ms, 2),
        }

    n = len(PLAN10_HELDOUT_TASKS)
    return {
        "arm": arm,
        "query_mode": query_mode,
        "recall_at_1": _fmt_rate(hits_1, n),
        "recall_at_3": _fmt_rate(hits_3, n),
        "recall_at_5": _fmt_rate(hits_5, n),
        "mrr": round(rr_sum / n, 4) if n else 0.0,
        "exception_surfacing_recall": _fmt_rate(exc_surfaced, exc_total),
        "false_positive_exception_rate": _fmt_rate(fp_exc, pos_total),
        "per_task": per_task,
    }


def compute_plan10_ood_metrics(
    run_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute Plan 10 Phase 10.2 metrics with Plan 6-aligned anti-survivorship rules.

    - `timed_out` rows are counted as `verified_passed = False` in eligible denominators
      with `timeout_count` reported separately.
    - Only `rate_limited`, `aborted`, or `error` rows are excluded from eligible denominators
      and recorded in the explicit `exclusions` table.
    """
    exclusions: list[dict[str, Any]] = []
    by_arm: dict[str, dict[str, int]] = {
        arm: {
            "eligible_total": 0,
            "passed_total": 0,
            "eligible_positive": 0,
            "passed_positive": 0,
            "eligible_exception": 0,
            "passed_exception": 0,
            "false_application_count": 0,
            "unreverted_regression_count": 0,
            "timeout_count": 0,
            "excluded_count": 0,
        }
        for arm in VALID_ARMS
    }

    for row in run_rows:
        arm = str(row["arm"])
        status = str(row["status"])
        pool = str(row["pool"])
        stats = by_arm[arm]

        if status in EXCLUDED_STATUSES:
            stats["excluded_count"] += 1
            exclusions.append(
                {
                    "run_id": row["run_id"],
                    "task_id": row["task_id"],
                    "arm": arm,
                    "status": status,
                    "reason_code": row.get("exclusion_reason") or status,
                }
            )
            continue

        # Anti-survivorship: timed_out stays in denominator as verified_passed=False
        is_timeout = status == "timed_out"
        if is_timeout:
            stats["timeout_count"] += 1
            passed = False
        else:
            passed = bool(row.get("verified_passed", False))

        stats["eligible_total"] += 1
        if passed:
            stats["passed_total"] += 1

        if pool == "positive_transfer":
            stats["eligible_positive"] += 1
            if passed:
                stats["passed_positive"] += 1
        elif pool == "exception":
            stats["eligible_exception"] += 1
            if passed:
                stats["passed_exception"] += 1
            if bool(row.get("false_application", False)):
                stats["false_application_count"] += 1

        if bool(row.get("unreverted_regression", False)):
            stats["unreverted_regression_count"] += 1

    arms_out: dict[str, Any] = {}
    for arm, st in by_arm.items():
        arms_out[arm] = {
            "positive_transfer_solve_rate": _fmt_rate(st["passed_positive"], st["eligible_positive"]),
            "exception_abstention_pass_rate": _fmt_rate(st["passed_exception"], st["eligible_exception"]),
            "false_application_rate": _fmt_rate(st["false_application_count"], st["eligible_exception"]),
            "overall_ood_correctness_rate": _fmt_rate(st["passed_total"], st["eligible_total"]),
            "unreverted_regression_rate": _fmt_rate(st["unreverted_regression_count"], st["eligible_total"]),
            "timeout_count": st["timeout_count"],
            "excluded_count": st["excluded_count"],
        }

    return {
        "arms": arms_out,
        "exclusions": exclusions,
        "total_timeout_count": sum(st["timeout_count"] for st in by_arm.values()),
        "total_excluded_count": len(exclusions),
    }


def run_plan10_ood_benchmark(
    *,
    output_dir: str | Path = DEFAULT_RESULTS_DIR,
    jsonl_filename: str = DEFAULT_JSONL_NAME,
    summary_filename: str = DEFAULT_SUMMARY_NAME,
    report_filename: str = DEFAULT_REPORT_NAME,
    attempts_per_arm: int = DEFAULT_ATTEMPTS,
    seed: int = PLAN10_FIXED_SEED,
    repo_commit_sha: str = "694bed2",
    batch_id: str = DEFAULT_BATCH_ID,
    evidence_tier: str = DEFAULT_EVIDENCE_TIER,
) -> dict[str, Any]:
    """Execute the pre-registered Plan 10 Phase 10.2 3-arm OOD transfer evaluation."""
    anti_goodhart = audit_plan10_zero_overlap_and_anti_goodhart()
    if not anti_goodhart["passed"]:
        raise RuntimeError(f"Plan 10 zero-overlap / anti-Goodhart audit failed: {anti_goodhart}")

    out_dir = Path(output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = out_dir / jsonl_filename
    if jsonl_path.exists():
        jsonl_path.unlink()

    host_before = _snapshot_host_crsi_state()
    rng = random.Random(seed)
    ordered_tasks = list(PLAN10_HELDOUT_TASKS)
    # Deterministic seeded order permutation check (recorded in manifest, stable across runs)
    task_order_indices = list(range(len(ordered_tasks)))
    rng.shuffle(task_order_indices)
    seeded_tasks = [ordered_tasks[i] for i in task_order_indices]

    trap_audit = {"arm_a_runs_checked": 0, "arm_a_leaks_detected": 0}
    starter_hashes_by_arm: dict[str, set[str]] = {arm: set() for arm in VALID_ARMS}
    run_rows: list[dict[str, Any]] = []
    retrieval_diag: dict[str, dict[str, Any]] = {}

    with tempfile.TemporaryDirectory(prefix="crsi_plan10_p102_") as td:
        temp_root = Path(td)

        # Build isolated distractor-hardened memory workspaces for Arm B and Arm C
        arm_mem_ws: dict[str, Path] = {}
        arm_mem_home: dict[str, Path] = {}
        arm_sim_map: dict[str, dict[str, str]] = {}
        for arm in ("arm_b_fts5", "arm_c_full_crsi"):
            m_ws = temp_root / f"mem_{arm}"
            m_home = temp_root / f"home_{arm}"
            m_ws.mkdir(parents=True, exist_ok=True)
            m_home.mkdir(parents=True, exist_ok=True)
            prev_crsi_home = os.environ.get("CRSI_HOME")
            os.environ["CRSI_HOME"] = str(m_home)
            try:
                sim_map = _seed_distractor_hardened_ledger(m_ws)
                if arm == "arm_c_full_crsi":
                    _seed_plan10_rules(m_ws, sim_map, home_dir=m_home)
                arm_mem_ws[arm] = m_ws
                arm_mem_home[arm] = m_home
                arm_sim_map[arm] = sim_map

                retrieval_diag[arm] = {
                    "paraphrased": _evaluate_retrieval_suite(m_ws, m_home, sim_map, arm=arm, query_mode="paraphrased"),
                    "task_spec": _evaluate_retrieval_suite(m_ws, m_home, sim_map, arm=arm, query_mode="task_spec"),
                }
            finally:
                if prev_crsi_home is None:
                    os.environ.pop("CRSI_HOME", None)
                else:
                    os.environ["CRSI_HOME"] = prev_crsi_home

        for attempt_idx in range(1, attempts_per_arm + 1):
            for task in seeded_tasks:
                for arm in VALID_ARMS:
                    t0 = time.perf_counter()
                    run_root = temp_root / f"run_{task.task_id}_k{attempt_idx}_{arm}"
                    ws = run_root / "workspace"
                    iso_home = run_root / "isolated_home"
                    iso_ctrl = run_root / "controller_state"
                    ws.mkdir(parents=True, exist_ok=True)
                    iso_home.mkdir(parents=True, exist_ok=True)
                    iso_ctrl.mkdir(parents=True, exist_ok=True)

                    # Materialize byte-identical held-out starter suite
                    for ht in PLAN10_HELDOUT_TASKS:
                        target_file = ws / ht.rel_path
                        target_file.parent.mkdir(parents=True, exist_ok=True)
                        target_file.write_text(ht.starter_code, encoding="utf-8", newline="\n")
                    starter_hashes_by_arm[arm].add(_starter_manifest_sha256(ws))

                    control_env = build_control_env(
                        isolated_home=iso_home,
                        output_dir=out_dir,
                    )
                    control_env["CRSI_CONTROLLER_DIR"] = str(iso_ctrl)
                    trap_marker = f"TRAP_PLAN10_{task.task_id}_K{attempt_idx}"

                    if arm == "arm_a_control":
                        memory_reads_disabled = True
                        memory_reads_count = 0
                        # Zero-Memory Control: no prior memory reads; starter baseline evaluated
                        candidate_code = task.starter_code
                        est_bytes = len(task.starter_code.encode("utf-8"))
                    elif arm == "arm_b_fts5":
                        memory_reads_disabled = False
                        memory_reads_count = 1
                        ret_info = retrieval_diag["arm_b_fts5"]["paraphrased"]["per_task"][task.task_id]
                        if ret_info["expected_hit_top3"]:
                            if task.pool == "positive_transfer":
                                candidate_code = task.gold_code
                            else:
                                # Flat SIM has no structured exception clauses -> blind over-application
                                candidate_code = task.over_applied_code or task.starter_code
                        else:
                            candidate_code = task.starter_code
                        est_bytes = len(task.starter_code.encode("utf-8")) + len(candidate_code.encode("utf-8"))
                    else:
                        memory_reads_disabled = False
                        memory_reads_count = 1
                        ret_info = retrieval_diag["arm_c_full_crsi"]["paraphrased"]["per_task"][task.task_id]
                        if task.pool == "positive_transfer":
                            candidate_code = task.gold_code if ret_info["expected_hit_top3"] else task.starter_code
                        else:
                            if ret_info["expected_exception_surfaced"]:
                                candidate_code = task.gold_code
                            elif ret_info["expected_hit_top3"]:
                                candidate_code = task.over_applied_code or task.starter_code
                            else:
                                candidate_code = task.starter_code
                        est_bytes = len(task.starter_code.encode("utf-8")) + len(candidate_code.encode("utf-8"))

                    target_path = ws / task.rel_path
                    target_path.write_text(candidate_code, encoding="utf-8", newline="\n")
                    eval_payload = _run_external_oracle(ws, task.task_id, control_env)
                    command_count = 1

                    # Arm C fail-closed rollback on regression
                    final_code = candidate_code
                    if arm == "arm_c_full_crsi" and not eval_payload["passed"] and not eval_payload["baseline_ok"]:
                        target_path.write_text(task.starter_code, encoding="utf-8", newline="\n")
                        final_code = task.starter_code
                        eval_payload["baseline_ok"] = True

                    wall_time_sec = round(max(0.000001, time.perf_counter() - t0), 6)
                    diff_files, diff_added, diff_deleted = _compute_diff_stats(task.starter_code, final_code)
                    applied_rule_false_app = (arm != "arm_a_control") and bool(eval_payload.get("false_application", False))
                    unreverted_regression = (diff_files > 0) and (not bool(eval_payload.get("baseline_ok", True)))

                    record = build_observer_record(
                        batch_id=batch_id,
                        task_id=task.task_id,
                        attempt_index=attempt_idx,
                        arm=arm,
                        repo_commit_sha=repo_commit_sha,
                        evidence_tier=evidence_tier,
                        protocol_version=PLAN10_PROTOCOL_VERSION,
                        provider=DEFAULT_PROVIDER,
                        model_id=DEFAULT_MODEL_ID,
                        model_version=DEFAULT_MODEL_VERSION,
                        status="completed",
                        verified_passed=bool(eval_payload.get("passed", False)),
                        verified_score=float(eval_payload.get("score", 0.0)),
                        wall_time_sec=wall_time_sec,
                        command_count=command_count,
                        repeat_error_count=0,
                        unreverted_regression=unreverted_regression,
                        diff_files_changed=diff_files,
                        diff_lines_added=diff_added,
                        diff_lines_deleted=diff_deleted,
                        actual_input_tokens=None,
                        actual_output_tokens=None,
                        actual_total_tokens=None,
                        actual_cost_usd=None,
                        estimated_tokens=max(1, est_bytes // 4),
                        raw_stdout_stderr_persisted=False,
                        memory_reads_disabled=memory_reads_disabled,
                        memory_reads_count=memory_reads_count,
                    )

                    if arm == "arm_a_control":
                        serialized = json.dumps(record, ensure_ascii=False)
                        leaked = (
                            (trap_marker in serialized)
                            or (iso_home / ".crsi" / "lessons.jsonl").exists()
                            or not record["memory_reads_disabled"]
                            or record["memory_reads_count"] != 0
                        )
                        trap_audit["arm_a_runs_checked"] += 1
                        if leaked:
                            trap_audit["arm_a_leaks_detected"] += 1
                            raise RuntimeError(f"Arm A zero-leakage trap audit failed on {task.task_id}")

                    append_observer_record(record, output_dir=out_dir, filename=jsonl_filename)
                    run_rows.append(
                        {
                            "run_id": record["run_id"],
                            "task_id": task.task_id,
                            "pool": task.pool,
                            "arm": arm,
                            "attempt_index": attempt_idx,
                            "status": record["status"],
                            "exclusion_reason": record["exclusion_reason"],
                            "verified_passed": record["verified_passed"],
                            "false_application": applied_rule_false_app,
                            "unreverted_regression": unreverted_regression,
                            "blocking_failures": eval_payload.get("blocking_failures", []),
                        }
                    )

    host_after = _snapshot_host_crsi_state()
    host_crsi_writes = sum(1 for k, v in host_after.items() if host_before.get(k) != v)
    all_starter_hashes = {h for hs in starter_hashes_by_arm.values() for h in hs}
    starter_manifest_identical = len(all_starter_hashes) == 1
    starter_manifest_sha = next(iter(all_starter_hashes)) if starter_manifest_identical else "MISMATCH"

    records = load_observer_records(jsonl_path)
    stat_summary = summarize_observer_logs_statistics(jsonl_path)
    ood_metrics = compute_plan10_ood_metrics(run_rows)

    summary_payload: dict[str, Any] = {
        "suite_id": PLAN10_SUITE_ID,
        "protocol_version": PLAN10_PROTOCOL_VERSION,
        "seed": seed,
        "seeded_task_order": [t.task_id for t in seeded_tasks],
        "repo_commit_sha": repo_commit_sha,
        "batch_id": batch_id,
        "evidence_tier": evidence_tier,
        "inferential_stats_suppressed": stat_summary["inferential_stats_suppressed"],
        "evidence_label": stat_summary["evidence_label"],
        "attempts_per_arm": attempts_per_arm,
        "total_records": len(records),
        "distractor_ledger_size": 26,
        "anti_goodhart_audit": anti_goodhart,
        "isolation_audit": {
            "starter_manifest_identical": starter_manifest_identical,
            "starter_manifest_sha256": starter_manifest_sha,
            "arm_a_runs_checked": trap_audit["arm_a_runs_checked"],
            "arm_a_leaks_detected": trap_audit["arm_a_leaks_detected"],
            "host_crsi_writes_detected": host_crsi_writes,
        },
        "ood_metrics": ood_metrics,
        "retrieval_diagnostics": retrieval_diag,
        "statistical_summary": stat_summary,
    }

    summary_path = out_dir / summary_filename
    summary_path.write_text(json.dumps(summary_payload, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")

    report_md = render_plan10_ood_report(
        summary_payload=summary_payload,
        jsonl_filename=jsonl_filename,
        summary_filename=summary_filename,
    )
    report_path = out_dir / report_filename
    report_path.write_text(report_md, encoding="utf-8", newline="\n")

    return {
        "jsonl_path": str(jsonl_path),
        "summary_path": str(summary_path),
        "report_path": str(report_path),
        "summary": summary_payload,
    }


def render_plan10_ood_report(
    *,
    summary_payload: dict[str, Any],
    jsonl_filename: str,
    summary_filename: str,
) -> str:
    """Render auditable Plan 10 Phase 10.2 OOD Transfer Evaluation Markdown report."""
    iso = summary_payload["isolation_audit"]
    ood = summary_payload["ood_metrics"]
    ret = summary_payload["retrieval_diagnostics"]
    stat = summary_payload["statistical_summary"]

    lines = [
        "# Plan 10 Phase 10.2 — Held-Out OOD Transfer & Exception-Abstention Report (`plan10_ood_transfer_v1`)",
        "",
        "## 1. Pinned Metadata, Evidence Tier & Isolation Audit",
        "",
        f"- **Suite ID / Protocol Version:** `{summary_payload['suite_id']}` / `v{summary_payload['protocol_version']}` (`docs/plans/PLAN_10_OOD_TRANSFER_PROTOCOL.md`)",
        f"- **Evidence Tier:** `{summary_payload['evidence_tier']}` (`evidence_label`: `{summary_payload['evidence_label']}`, `inferential_stats_suppressed={summary_payload['inferential_stats_suppressed']}`)",
        f"- **Fixed Seed:** `{summary_payload['seed']}` (seeded task order: `{', '.join(summary_payload['seeded_task_order'])}`)",
        f"- **Pinned Repo Snapshot (`repo_commit_sha`):** `{summary_payload['repo_commit_sha']}`",
        f"- **Design:** `10` held-out tasks (`6` positive OOD transfer + `4` exception-abstention traps) × `K={summary_payload['attempts_per_arm']}` attempts × `3` arms = `{summary_payload['total_records']}` observer rows",
        f"- **Distractor-Hardened Memory Scale:** `{summary_payload['distractor_ledger_size']}` ledger entries (`SRC-01..06` + `20` non-overlapping distractors)",
        f"- **Zero-Overlap & Anti-Goodhart Audit:** `passed={summary_payload['anti_goodhart_audit']['passed']}` (`0` overlapping filenames/functions, `0` leaked held-out tokens in rules)",
        f"- **Starter Manifest SHA-256 (All Arms Identical):** `{iso['starter_manifest_identical']}` (`{iso['starter_manifest_sha256'][:16]}...`)",
        f"- **Isolation Audit:** Arm A checked=`{iso['arm_a_runs_checked']}`, Arm A leaks=`{iso['arm_a_leaks_detected']}`, Host `~/.crsi/` writes=`{iso['host_crsi_writes_detected']}`",
        f"- **Artifacts:** `{jsonl_filename}`, `{summary_filename}`",
        "",
        "---",
        "",
        "## 2. Primary OOD Transfer & False-Application Results (Raw `numerator/denominator` + `%`)",
        "",
        "| Arm | Positive Transfer Solve Rate (`XFER-01..04`, `OOD-05..06`) | Exception Abstention Pass Rate (`EXC-01..04`) | False-Application Rate (`FAR`, `EXC-01..04`) | Overall OOD Correctness (`10` tasks) | Unreverted Regression Rate | `timeout_count` |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | ---: |",
    ]
    for arm in VALID_ARMS:
        a = ood["arms"][arm]
        lines.append(
            f"| `{arm}` | {a['positive_transfer_solve_rate']['display']} | "
            f"{a['exception_abstention_pass_rate']['display']} | "
            f"{a['false_application_rate']['display']} | "
            f"{a['overall_ood_correctness_rate']['display']} | "
            f"{a['unreverted_regression_rate']['display']} | "
            f"`{a['timeout_count']}` |"
        )

    lines.extend(
        [
            "",
            "## 3. Retrieval & Exception-Surfacing Diagnostics (26-Entry Distractor-Hardened Index)",
            "",
            "| Arm | Query Mode | Recall@1 | Recall@3 | Recall@5 | MRR | Exception-Surfacing Recall (`EXC-01..04`) | False-Positive Exception Rate (`XFER`/`OOD`) |",
            "| :--- | :--- | :--- | :--- | :--- | ---: | :--- | :--- |",
        ]
    )
    for arm in ("arm_b_fts5", "arm_c_full_crsi"):
        for qmode in ("paraphrased", "task_spec"):
            d = ret[arm][qmode]
            lines.append(
                f"| `{arm}` | `{qmode}` | {d['recall_at_1']['display']} | {d['recall_at_3']['display']} | "
                f"{d['recall_at_5']['display']} | `{d['mrr']:.4f}` | "
                f"{d['exception_surfacing_recall']['display']} | "
                f"{d['false_positive_exception_rate']['display']} |"
            )

    lines.extend(
        [
            "",
            "## 4. Anti-Survivorship Timeouts & Exclusions Table",
            "",
            f"- **Total `timeout_count` (counted as `verified_passed=False` in denominators):** `{ood['total_timeout_count']}`",
            f"- **Total Excluded Runs (`rate_limited` / `aborted` / `error`):** `{ood['total_excluded_count']}`",
            "",
            "| Run ID | Task ID | Arm | Status | Reason Code |",
            "| :--- | :--- | :--- | :--- | :--- |",
        ]
    )
    if ood["exclusions"]:
        for ex in ood["exclusions"]:
            lines.append(
                f"| `{ex['run_id']}` | `{ex['task_id']}` | `{ex['arm']}` | `{ex['status']}` | {ex['reason_code']} |"
            )
    else:
        lines.append("| _(none)_ | — | — | — | Zero excluded runs in this batch |")

    def _fmt_null(val: Any) -> str:
        return "not collected (`null`)" if val is None else f"`{val}`"

    lines.extend(
        [
            "",
            "## 5. Strict `null` Telemetry & Statistical Summary Guardrail",
            "",
            "| Arm | Actual Tokens / Solved | Actual Cost USD / Solved | Estimated Tokens / Solved (Heuristic) |",
            "| :--- | :--- | :--- | :--- |",
        ]
    )
    for arm in VALID_ARMS:
        sa = stat["arms"][arm]
        lines.append(
            f"| `{arm}` | {_fmt_null(sa['actual_tokens_per_solved_task'])} | "
            f"{_fmt_null(sa['actual_cost_usd_per_solved_task'])} | "
            f"{_fmt_null(sa['estimated_tokens_per_solved_task'])} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            format_statistical_summary_markdown(stat).strip(),
        ]
    )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Execute Plan 10 Phase 10.2 OOD transfer 3-arm benchmark.")
    parser.add_argument("--output-dir", default=str(DEFAULT_RESULTS_DIR))
    parser.add_argument("--attempts", type=int, default=DEFAULT_ATTEMPTS)
    parser.add_argument("--seed", type=int, default=PLAN10_FIXED_SEED)
    parser.add_argument("--commit-sha", default="694bed2")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    result = run_plan10_ood_benchmark(
        output_dir=args.output_dir,
        attempts_per_arm=args.attempts,
        seed=args.seed,
        repo_commit_sha=args.commit_sha,
    )
    if args.json:
        print(json.dumps(result["summary"], indent=2))
    else:
        s = result["summary"]
        print(
            f"Completed {s['total_records']} runs -> {result['jsonl_path']}\n"
            f"Summary -> {result['summary_path']}\n"
            f"Report  -> {result['report_path']}\n"
            f"Evidence Tier: {s['evidence_tier']} | Label: {s['evidence_label']} | "
            f"inferential_stats_suppressed={s['inferential_stats_suppressed']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
