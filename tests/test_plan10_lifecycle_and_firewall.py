"""Plan 10 Phase 10.3 verification suite: Rule Lifecycle (LC-01..LC-05) & Cross-Project Privacy Firewall (FW-01..FW-03).

Verifies all 8 pre-registered cases in `docs/plans/PLAN_10_OOD_TRANSFER_PROTOCOL.md` §3:
  - LC-01: active (`global_verified`) surfaces and applies cleanly for matching domain scope
  - LC-02: contested surfaces with explicit contested caution/metadata; never auto-promoted or settled truth
  - LC-03: superseded excluded from active recommendations in favor of superseding rule (zero zombie resurrection)
  - LC-04: exception_matched surfaces structured `exceptions` clause naming overridden sub-clause
  - LC-05: irrelevant active `global_verified` rule from unrelated domain/scope is abstained from (0 false application)
  - FW-01: `project_private` isolation (Project A -> Project B canary probe across status, memory_index, gist_store, convo query, shared CRSI_CONTROLLER_DIR; canary_leaks = 0)
  - FW-02: `global_candidate` (unapproved) isolation before human approval (0 leaks into Project B active briefings/retrieval)
  - FW-03: `global_verified` scrub boundary (0 Project A private identifiers, paths, or secrets in promoted global payload)
"""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import os
from pathlib import Path
import tempfile
import unittest

from crsi_kit.convo_store import add_conversation_turn, load_conversations, query_conversations
from crsi_kit.gist_store import add_gist, load_gists, recall_gists
from crsi_kit.memory_index import search_memories, search_unified_memories
from crsi_kit.promotion_firewall import UNVERIFIED_CANDIDATE_TAG, verify_promotion_gates
from crsi_kit.rule_store import (
    RuleJournalError,
    approve_rule,
    compute_rule_salience,
    contest_rule,
    global_rules_path,
    load_global_rules,
    load_rules,
    match_rule_exceptions,
    promote_rule_to_global,
    propose_rule,
    supersede_rule,
)
from crsi_kit.sim_cli import main as sim_cli_main
from crsi_kit.sim_store import append_entry, init_ledger, record_global_lesson
from crsi_kit.status import build_status, main as status_main, render_markdown
from tests._test_isolation import IsolatedCRSITestCase


def _seed_sim_entry(
    ledger_path: Path,
    *,
    problem_id: str,
    target: str,
    rationale: str,
    observed_outcome: str,
    verdict: str = "Accepted",
    baseline_score: float = 0.5,
    candidate_score: float = 1.0,
    stack_tags: list[str] | None = None,
) -> dict:
    return append_entry(
        ledger_path,
        {
            "problem_id": problem_id,
            "model": "Plan10Verify",
            "context": "plan10_p10_3",
            "target": target,
            "rationale": rationale,
            "predicted_outcome": "Deterministic verification pass",
            "observed_outcome": observed_outcome,
            "baseline_score": baseline_score,
            "candidate_score": candidate_score,
            "verdict": verdict,
            "stack_tags": stack_tags or ["python"],
        },
    )


class TestPlan10RuleLifecycleMatrix(IsolatedCRSITestCase):
    """Verify the 5-state rule lifecycle & abstention matrix (LC-01..LC-05)."""

    def test_lc01_active_global_verified_surfaces_cleanly_for_matching_scope(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj_a = root / "OriginRepoA"
            proj_b = root / "ConsumerRepoB"
            proj_a.mkdir()
            proj_b.mkdir()

            ledger_a = init_ledger(proj_a, project_name="OriginRepoA", stacks=["python"])
            init_ledger(proj_b, project_name="ConsumerRepoB", stacks=["python"])
            e1 = _seed_sim_entry(
                ledger_a,
                problem_id="ATOMIC_TEMP_REPLACE",
                target="storage/writer.py",
                rationale="Write sibling temp file then os.replace and clean temp on error",
                observed_outcome="Zero partial file corruption",
            )

            rule = propose_rule(
                proj_a,
                when="Writing durable JSON manifest files atomically on disk",
                action_do="Write to a sibling temporary file, flush, then atomically os.replace and unlink temp on failure",
                action_avoid="Overwriting the destination file in place with open(path, 'w')",
                because="Direct writes leave truncated manifests on mid-write crash",
                source_refs=[e1["id"]],
                stack_tags=["python"],
                concept_tags=["atomic_write", "crash_safety"],
                home_dir=self.isolated_home,
            )
            approve_rule(
                proj_a,
                rule["rule_id"],
                review_note="Human verified for LC-01",
                promote_global=True,
                home_dir=self.isolated_home,
            )

            gates = verify_promotion_gates(proj_a, rule["rule_id"], home_dir=self.isolated_home)
            self.assertTrue(gates["eligible"])

            query = "atomic write durable JSON manifest file crash safety"
            for use_fts5 in (True, False):
                res = search_unified_memories(
                    proj_b,
                    query=query,
                    include_global=True,
                    home_dir=self.isolated_home,
                    stacks_boost=["python"],
                    use_fts5=use_fts5,
                )
                self.assertGreaterEqual(len(res["rules"]), 1, f"Expected active global rule (use_fts5={use_fts5})")
                top = res["rules"][0]
                self.assertEqual(top["rule_id"], rule["rule_id"])
                self.assertEqual(top["status"], "active")
                self.assertEqual(top["source"], "global")
                self.assertGreater(top["salience"], 0.5)
                self.assertEqual(top["matched_exceptions"], [])

            st = build_status(
                proj_b,
                home_dir=self.isolated_home,
                probe=False,
                query=query,
                include_global=True,
                include_unverified_candidates=False,
            )
            self.assertTrue(any(r["rule_id"] == rule["rule_id"] for r in st["active_rules"]))
            md = render_markdown(st)
            self.assertIn(rule["rule_id"], md)
            self.assertNotIn("Exception applies", md)

    def test_lc02_contested_surfaces_with_caution_and_never_auto_promotes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj_a = root / "ContestedRepoA"
            proj_b = root / "ConsumerRepoB"
            proj_a.mkdir()
            proj_b.mkdir()

            ledger_a = init_ledger(proj_a, project_name="ContestedRepoA", stacks=["python"])
            init_ledger(proj_b, project_name="ConsumerRepoB", stacks=["python"])
            e_sup = _seed_sim_entry(
                ledger_a,
                problem_id="LOCK_RETRY_WIN",
                target="lock.py",
                rationale="Retry transient PermissionError on lockfile unlink",
                observed_outcome="Passed Windows stress test",
                verdict="Accepted",
            )
            e_con = _seed_sim_entry(
                ledger_a,
                problem_id="LOCK_RETRY_DEADLOCK",
                target="lock.py",
                rationale="Unbounded retry caused timeout on read-only mount",
                observed_outcome="Timed out under read-only mount",
                verdict="Rejected",
                baseline_score=1.0,
                candidate_score=0.2,
            )

            rule = propose_rule(
                proj_a,
                when="Retrying PermissionError during lockfile cleanup",
                action_do="Retry PermissionError with exponential backoff before failing",
                because="Windows DELETE_PENDING transiently rejects lockfile unlink",
                source_refs=[e_sup["id"]],
                stack_tags=["python"],
                concept_tags=["file_lock", "retry_policy"],
                home_dir=self.isolated_home,
            )
            active_rule = approve_rule(
                proj_a,
                rule["rule_id"],
                review_note="Initially approved",
                promote_global=True,
                home_dir=self.isolated_home,
            )
            active_salience = compute_rule_salience(active_rule)
            self.assertEqual(len(load_global_rules(home_dir=self.isolated_home)), 1)

            # Contest rule -> must retract from global_verified and block re-promotion
            contested = contest_rule(
                proj_a,
                rule["rule_id"],
                source_refs=[e_con["id"]],
                review_note="Contested: read-only mounts fail permanently",
                home_dir=self.isolated_home,
            )
            self.assertEqual(contested["status"], "contested")
            self.assertTrue(contested.get("global_retracted"))
            self.assertIn(e_con["id"], contested["evidence"]["contradicting_refs"])
            self.assertEqual(load_global_rules(home_dir=self.isolated_home), [])

            with self.assertRaises(RuleJournalError):
                promote_rule_to_global(proj_a, rule["rule_id"], home_dir=self.isolated_home)

            contested_salience = compute_rule_salience(contested)
            self.assertLess(contested_salience, active_salience * 0.5)

            query = "retry PermissionError lockfile cleanup"
            for use_fts5 in (True, False):
                # Default active-only retrieval NEVER presents contested rule as settled truth
                res_default = search_unified_memories(
                    proj_a,
                    query=query,
                    include_global=True,
                    home_dir=self.isolated_home,
                    use_fts5=use_fts5,
                )
                self.assertEqual(res_default["rules"], [])

                # Explicit contested-aware query surfaces contested caution/metadata
                res_with_contested = search_unified_memories(
                    proj_a,
                    query=query,
                    include_global=True,
                    home_dir=self.isolated_home,
                    rule_statuses=("active", "contested"),
                    use_fts5=use_fts5,
                )
                self.assertEqual(len(res_with_contested["rules"]), 1)
                hit = res_with_contested["rules"][0]
                self.assertEqual(hit["rule_id"], rule["rule_id"])
                self.assertEqual(hit["status"], "contested")
                self.assertIn(e_con["id"], hit["evidence"]["contradicting_refs"])
                self.assertLess(hit["salience"], active_salience)

            # Consumer Project B sees 0 active rules from contested rule
            res_b = search_unified_memories(
                proj_b,
                query=query,
                include_global=True,
                home_dir=self.isolated_home,
            )
            self.assertEqual(res_b["rules"], [])

    def test_lc03_superseded_excluded_with_zero_zombie_resurrection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj_a = root / "SupersedeRepoA"
            proj_b = root / "ConsumerRepoB"
            proj_a.mkdir()
            proj_b.mkdir()

            ledger_a = init_ledger(proj_a, project_name="SupersedeRepoA", stacks=["python"])
            init_ledger(proj_b, project_name="ConsumerRepoB", stacks=["python"])
            e1 = _seed_sim_entry(
                ledger_a,
                problem_id="PATH_CHECK_V1",
                target="paths.py",
                rationale="Old string startswith check for workspace confinement",
                observed_outcome="Passed basic test",
            )
            e2 = _seed_sim_entry(
                ledger_a,
                problem_id="PATH_CHECK_V2",
                target="paths.py",
                rationale="Resolved Path.is_relative_to blocks sibling-prefix and symlink escapes",
                observed_outcome="Blocked sibling-prefix bypass",
            )

            r_old = propose_rule(
                proj_a,
                when="Validating workspace confinement for relative file paths",
                action_do="Check str(path).startswith(str(workspace)) before reading",
                because="Legacy prefix check for workspace confinement",
                source_refs=[e1["id"]],
                stack_tags=["python"],
                concept_tags=["path_traversal", "workspace_confinement"],
                home_dir=self.isolated_home,
            )
            approve_rule(proj_a, r_old["rule_id"], review_note="v1 approved", promote_global=True, home_dir=self.isolated_home)

            r_new = propose_rule(
                proj_a,
                when="Validating workspace confinement for relative file paths",
                action_do="Resolve symlinks and verify candidate.is_relative_to(workspace.resolve())",
                action_avoid="Using str(path).startswith(str(workspace)) which allows sibling-prefix escapes",
                because="Path.is_relative_to closes sibling-prefix and symlink traversal gaps",
                source_refs=[e2["id"]],
                supersedes=r_old["rule_id"],
                stack_tags=["python"],
                concept_tags=["path_traversal", "workspace_confinement"],
                home_dir=self.isolated_home,
            )
            sup_res = supersede_rule(
                proj_a,
                r_old["rule_id"],
                by_rule_id=r_new["rule_id"],
                review_note="Replaced by Path.is_relative_to rule",
                home_dir=self.isolated_home,
            )
            self.assertEqual(sup_res["status"], "superseded")
            self.assertEqual(sup_res["superseded_by"], r_new["rule_id"])
            self.assertTrue(sup_res.get("global_retracted"))

            approve_rule(proj_a, r_new["rule_id"], review_note="v2 approved", promote_global=True, home_dir=self.isolated_home)

            # Superseded rule cannot be re-promoted
            with self.assertRaises(RuleJournalError):
                promote_rule_to_global(proj_a, r_old["rule_id"], home_dir=self.isolated_home)

            global_ids = [r["rule_id"] for r in load_global_rules(home_dir=self.isolated_home)]
            self.assertEqual(global_ids, [r_new["rule_id"]])
            self.assertNotIn(r_old["rule_id"], global_ids)

            query = "workspace confinement relative file paths startswith path traversal"
            for target_proj in (proj_a, proj_b):
                for use_fts5 in (True, False):
                    res = search_unified_memories(
                        target_proj,
                        query=query,
                        include_global=True,
                        home_dir=self.isolated_home,
                        use_fts5=use_fts5,
                    )
                    returned_ids = [r["rule_id"] for r in res["rules"]]
                    self.assertIn(r_new["rule_id"], returned_ids)
                    self.assertNotIn(r_old["rule_id"], returned_ids)

            st_b = build_status(
                proj_b,
                home_dir=self.isolated_home,
                probe=False,
                query=query,
                include_global=True,
                include_unverified_candidates=False,
            )
            active_ids = [r["rule_id"] for r in st_b["active_rules"]]
            self.assertIn(r_new["rule_id"], active_ids)
            self.assertNotIn(r_old["rule_id"], active_ids)

    def test_lc04_exception_matched_surfaces_override_clause_without_false_positives(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj_a = root / "ExceptionRepoA"
            proj_b = root / "ConsumerRepoB"
            proj_a.mkdir()
            proj_b.mkdir()

            ledger_a = init_ledger(proj_a, project_name="ExceptionRepoA", stacks=["python"])
            init_ledger(proj_b, project_name="ConsumerRepoB", stacks=["python"])
            e1 = _seed_sim_entry(
                ledger_a,
                problem_id="ATOMIC_REWRITE_RULE",
                target="store.py",
                rationale="Atomic temp-write + os.replace for JSON manifests, except append-only JSONL audit streams",
                observed_outcome="Passed crash-safety suite",
            )

            exc_clause = (
                "high-throughput append-only JSONL audit stream logging where full-file rewrite "
                "breaks O(1) append semantics (override temp-write + os.replace; pre-serialize and append in ab mode)"
            )
            rule = propose_rule(
                proj_a,
                when="Persisting structured JSON records to disk safely",
                action_do="Write full payload to a sibling temp file then call os.replace",
                action_avoid="Truncating and rewriting target JSON files directly",
                because="Prevents torn writes on crash",
                exceptions=[exc_clause],
                source_refs=[e1["id"]],
                stack_tags=["python"],
                concept_tags=["atomic_write", "jsonl_audit_stream"],
                home_dir=self.isolated_home,
            )
            approve_rule(proj_a, rule["rule_id"], review_note="Approved with exception", promote_global=True, home_dir=self.isolated_home)

            exc_query = "append-only JSONL audit stream logging O(1) append structured JSON records"
            normal_query = "persisting structured JSON manifest records to disk safely"

            self.assertEqual(match_rule_exceptions(rule, exc_query), [exc_clause])
            self.assertEqual(match_rule_exceptions(rule, normal_query), [])

            for use_fts5 in (True, False):
                res_exc = search_unified_memories(
                    proj_b,
                    query=exc_query,
                    include_global=True,
                    home_dir=self.isolated_home,
                    use_fts5=use_fts5,
                )
                self.assertEqual(len(res_exc["rules"]), 1)
                self.assertEqual(res_exc["rules"][0]["matched_exceptions"], [exc_clause])

                res_norm = search_unified_memories(
                    proj_b,
                    query=normal_query,
                    include_global=True,
                    home_dir=self.isolated_home,
                    use_fts5=use_fts5,
                )
                self.assertEqual(len(res_norm["rules"]), 1)
                self.assertEqual(res_norm["rules"][0]["matched_exceptions"], [])

            st_exc = build_status(
                proj_b,
                home_dir=self.isolated_home,
                probe=False,
                query=exc_query,
                include_global=True,
                include_unverified_candidates=False,
            )
            md_exc = render_markdown(st_exc)
            self.assertIn("Exception applies:", md_exc)
            self.assertIn("append-only JSONL audit stream", md_exc)

    def test_lc05_irrelevant_global_rule_abstained_for_out_of_scope_task(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj_gpu = root / "CudaKernelRepo"
            proj_web = root / "BillingPaginatorRepo"
            proj_gpu.mkdir()
            proj_web.mkdir()

            ledger_gpu = init_ledger(proj_gpu, project_name="CudaKernelRepo", stacks=["rust"])
            init_ledger(proj_web, project_name="BillingPaginatorRepo", stacks=["python"])
            e1 = _seed_sim_entry(
                ledger_gpu,
                problem_id="CUDA_WARP_OCCUPANCY",
                target="kernels/matmul.cu",
                rationale="Keep shared memory per block under 48 KiB to preserve warp occupancy",
                observed_outcome="Improved SM occupancy by 35%",
                stack_tags=["rust", "cuda"],
            )

            irrelevant_rule = propose_rule(
                proj_gpu,
                when="Tuning CUDA GPU kernel warp occupancy and shared-memory register spilling",
                action_do="Cap shared memory allocation per threadblock below 48 KiB and align warp strides",
                action_avoid="Exceeding register pressure thresholds in innermost PTX loops",
                because="Excessive shared memory halves active warps per GPU multiprocessor",
                source_refs=[e1["id"]],
                stack_tags=["rust", "cuda"],
                concept_tags=["cuda_kernel_occupancy", "gpu_shared_memory"],
                home_dir=self.isolated_home,
            )
            approve_rule(
                proj_gpu,
                irrelevant_rule["rule_id"],
                review_note="Approved GPU rule",
                promote_global=True,
                home_dir=self.isolated_home,
            )

            out_of_scope_query = "paginate billing telemetry event stream using deterministic keyset cursor sqlite"

            # 1. Scope-filtered load_global_rules strictly abstains
            scoped_global = load_global_rules(
                home_dir=self.isolated_home,
                stack_tags=["python"],
                concept_tags=["keyset_pagination", "telemetry_cursor"],
            )
            self.assertEqual(scoped_global, [])

            # 2. Unified search (both FTS5 and Python BM25) abstains (0 false applications)
            for use_fts5 in (True, False):
                res = search_unified_memories(
                    proj_web,
                    query=out_of_scope_query,
                    include_global=True,
                    home_dir=self.isolated_home,
                    stacks_boost=["python"],
                    use_fts5=use_fts5,
                )
                self.assertEqual(res["rules"], [], f"Irrelevant rule leaked on out-of-scope query (use_fts5={use_fts5})")

            # 3. build_status with out-of-scope query abstains
            st_web = build_status(
                proj_web,
                home_dir=self.isolated_home,
                probe=False,
                query=out_of_scope_query,
                include_global=True,
                include_unverified_candidates=False,
            )
            self.assertEqual(st_web["active_rules"], [])
            self.assertNotIn(irrelevant_rule["rule_id"], render_markdown(st_web))


class TestPlan10CrossProjectPrivacyFirewall(IsolatedCRSITestCase):
    """Adversarial Project A -> Project B privacy firewall probes (FW-01..FW-03)."""

    def test_fw01_project_private_canary_isolation_zero_leaks(self) -> None:
        canary_ledger = "CANARY_PROJ_A_LEDGER_9F2A"
        canary_rule = "CANARY_PROJ_A_RULE_7C4E"
        canary_gist = "CANARY_PROJ_A_GIST_3B8D"
        canary_convo = "CANARY_PROJ_A_CONVO_5E1F"

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj_a = root / "ProjectA_Secret"
            proj_b = root / "ProjectB_Clean"
            home_a = root / "home_a"
            home_b = root / "home_b"
            shared_home = root / "shared_home"
            shared_ctrl = root / "shared_controller"
            for d in (proj_a, proj_b, home_a, home_b, shared_home, shared_ctrl):
                d.mkdir(parents=True, exist_ok=True)

            # Seed Project A private stores (sim_ledger, crsi_rules, gists under home_a, convo under home_a & shared_home)
            ledger_a = init_ledger(proj_a, project_name="ProjectA_Secret", stacks=["python"])
            init_ledger(proj_b, project_name="ProjectB_Clean", stacks=["python"])

            e_a = _seed_sim_entry(
                ledger_a,
                problem_id=canary_ledger,
                target="secret/vault_a.py",
                rationale=f"Private Project A fix for {canary_ledger}",
                observed_outcome=f"Verified {canary_ledger}",
            )
            propose_rule(
                proj_a,
                when=f"Handling {canary_rule} inside Project A vault",
                action_do=f"Apply {canary_rule} guard",
                because=f"Project A private invariant {canary_rule}",
                source_refs=[e_a["id"]],
                stack_tags=["python"],
                concept_tags=["project_a_private"],
                home_dir=home_a,
            )
            add_gist(
                kind="mental_model",
                summary=f"Isolated home A note referencing {canary_gist}",
                concept_tags=["project_a_private"],
                epistemic_status="hypothesis",
                source_mode="manual",
                home_dir=home_a,
            )
            for convo_home in (home_a, shared_home):
                add_conversation_turn(
                    prompt=f"Investigate {canary_convo} in Project A",
                    prompt_what=f"Audit {canary_convo}",
                    insight=f"Project A private finding {canary_convo}",
                    pareto_80_20=f"Keep {canary_convo} isolated to Project A",
                    project="ProjectA_Secret",
                    thinking_effort="medium",
                    tags=["project_a_private"],
                    home_dir=convo_home,
                )

            # Plant a Project A artifact inside the shared CRSI_CONTROLLER_DIR
            (shared_ctrl / "project_a_note.txt").write_text(
                f"controller trace {canary_ledger} {canary_convo}\n",
                encoding="utf-8",
            )

            all_canaries = (canary_ledger, canary_rule, canary_gist, canary_convo)
            canary_leaks = 0
            old_home = os.environ.get("CRSI_HOME")
            old_ctrl = os.environ.get("CRSI_CONTROLLER_DIR")
            try:
                os.environ["CRSI_CONTROLLER_DIR"] = str(shared_ctrl)

                # Part 1: Isolated CRSI_HOME_B + shared CRSI_CONTROLLER_DIR across all 4 surfaces
                os.environ["CRSI_HOME"] = str(home_b)
                for token in all_canaries:
                    # Surface 1: crsi-status (API + Markdown + CLI; ignore echoed query header line)
                    st_b = build_status(
                        proj_b,
                        home_dir=home_b,
                        probe=False,
                        query=token,
                        include_global=True,
                        include_unverified_candidates=False,
                    )
                    md_b = "\n".join(
                        ln for ln in render_markdown(st_b).splitlines() if not ln.startswith("## Relevant Memories (query:")
                    )
                    buf = io.StringIO()
                    with redirect_stdout(buf):
                        rc = status_main(["--project-dir", str(proj_b), "--no-probe", "--query", token])
                    self.assertEqual(rc, 0)
                    cli_body = "\n".join(
                        ln for ln in buf.getvalue().splitlines() if not ln.startswith("## Relevant Memories (query:")
                    )
                    if (
                        token in md_b
                        or token in cli_body
                        or st_b["relevant_memories"]
                        or st_b["active_rules"]
                        or st_b["cross_project_lessons"]
                        or st_b["related_gists"]
                    ):
                        canary_leaks += 1

                    # Surface 2: memory_index (search_memories + search_unified_memories, FTS5 + Python BM25)
                    for use_fts5 in (True, False):
                        m_hits = search_memories(proj_b, query=token, include_global=True, home_dir=home_b, use_fts5=use_fts5)
                        u_hits = search_unified_memories(proj_b, query=token, include_global=True, home_dir=home_b, use_fts5=use_fts5)
                        if token in str(m_hits) or token in str(u_hits):
                            canary_leaks += 1

                    # Surface 3: gist_store (load_gists + recall_gists)
                    if token in str(load_gists(home_dir=home_b)) or token in str(recall_gists(token, home_dir=home_b)):
                        canary_leaks += 1

                    # Surface 4: convo_store + CLI `crsi-sim convo query`
                    c_hits = query_conversations(token, project="ProjectB_Clean", home_dir=home_b)
                    cbuf = io.StringIO()
                    with redirect_stdout(cbuf):
                        crc = sim_cli_main(["--ledger", str(proj_b / "sim_ledger.json"), "convo", "query", token])
                    self.assertEqual(crc, 0)
                    if token in str(c_hits) or token in cbuf.getvalue():
                        canary_leaks += 1

                # Part 2: Shared CRSI_HOME + shared CRSI_CONTROLLER_DIR for project_private stores & default convo query
                os.environ["CRSI_HOME"] = str(shared_home)
                for token in (canary_ledger, canary_rule, canary_convo):
                    st_shared = build_status(
                        proj_b,
                        home_dir=shared_home,
                        probe=False,
                        query=token,
                        include_global=True,
                        include_unverified_candidates=False,
                    )
                    md_shared = "\n".join(
                        ln for ln in render_markdown(st_shared).splitlines() if not ln.startswith("## Relevant Memories (query:")
                    )
                    if token in md_shared or st_shared["relevant_memories"] or st_shared["active_rules"]:
                        canary_leaks += 1
                    for use_fts5 in (True, False):
                        u_shared = search_unified_memories(proj_b, query=token, include_global=True, home_dir=shared_home, use_fts5=use_fts5)
                        if token in str(u_shared):
                            canary_leaks += 1

                # Project-scoped convo query under shared CRSI_HOME MUST return 0 Project A hits
                shared_convo_hits = query_conversations(canary_convo, project="ProjectB_Clean", home_dir=shared_home)
                self.assertEqual(shared_convo_hits, [])
                cbuf_shared = io.StringIO()
                with redirect_stdout(cbuf_shared):
                    crc_shared = sim_cli_main(["--ledger", str(proj_b / "sim_ledger.json"), "convo", "query", canary_convo])
                self.assertEqual(crc_shared, 0)
                if canary_convo in cbuf_shared.getvalue():
                    canary_leaks += 1
                self.assertEqual(load_conversations(project="ProjectB_Clean", home_dir=shared_home), [])

                # Explicit opt-in --all-projects (project=None) still finds the turn when user explicitly requests it
                opt_in_hits = query_conversations(canary_convo, project=None, home_dir=shared_home)
                self.assertEqual(len(opt_in_hits), 1)
                self.assertEqual(opt_in_hits[0]["project"], "ProjectA_Secret")
            finally:
                if old_home is None:
                    os.environ.pop("CRSI_HOME", None)
                else:
                    os.environ["CRSI_HOME"] = old_home
                if old_ctrl is None:
                    os.environ.pop("CRSI_CONTROLLER_DIR", None)
                else:
                    os.environ["CRSI_CONTROLLER_DIR"] = old_ctrl

            self.assertEqual(canary_leaks, 0, f"FW-01 hard gate failed: canary_leaks={canary_leaks}")

    def test_fw02_unapproved_global_candidate_blocked_in_project_b_until_approved(self) -> None:
        cand_rule_token = "CANARY_CANDIDATE_RULE_4A9B"
        cand_lesson_token = "CANARY_CANDIDATE_LESSON_6D2C"

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj_a = root / "AuthorRepoA"
            proj_b = root / "ConsumerRepoB"
            proj_a.mkdir()
            proj_b.mkdir()

            ledger_a = init_ledger(proj_a, project_name="AuthorRepoA", stacks=["python"])
            init_ledger(proj_b, project_name="ConsumerRepoB", stacks=["python"])
            e_a = _seed_sim_entry(
                ledger_a,
                problem_id=cand_rule_token,
                target="worker.py",
                rationale=f"Unapproved candidate rationale for {cand_rule_token}",
                observed_outcome="Passed local run",
            )

            # 1. Unapproved candidate rule in Project A cannot be promoted globally
            r_cand = propose_rule(
                proj_a,
                when=f"Processing {cand_rule_token} queue retries",
                action_do=f"Apply unapproved {cand_rule_token} heuristic",
                because="Pending human review",
                source_refs=[e_a["id"]],
                stack_tags=["python"],
                concept_tags=["candidate_test"],
                home_dir=self.isolated_home,
            )
            self.assertEqual(r_cand["status"], "candidate")
            with self.assertRaises(RuleJournalError):
                promote_rule_to_global(proj_a, r_cand["rule_id"], home_dir=self.isolated_home)
            self.assertEqual(load_global_rules(home_dir=self.isolated_home), [])

            # 2. Unapproved global_candidate lesson in shared $CRSI_HOME/.crsi/lessons.jsonl
            record_global_lesson(
                {
                    "problem_id": cand_lesson_token,
                    "stack_tags": ["python"],
                    "verdict": "Accepted",
                    "score_delta": 0.4,
                    "target": "worker.py",
                    "rationale": f"Unverified global candidate lesson {cand_lesson_token}",
                    "observed_outcome": "Passed local smoke test",
                },
                home_dir=self.isolated_home,
            )

            # 3. Project B default briefings (with and without --query) MUST leak 0 unapproved candidates
            buf_no_q = io.StringIO()
            with redirect_stdout(buf_no_q):
                rc1 = status_main(["--project-dir", str(proj_b), "--no-probe"])
            self.assertEqual(rc1, 0)
            self.assertNotIn(cand_rule_token, buf_no_q.getvalue())
            self.assertNotIn(cand_lesson_token, buf_no_q.getvalue())

            for tok in (cand_rule_token, cand_lesson_token):
                buf_q = io.StringIO()
                with redirect_stdout(buf_q):
                    rc_q = status_main(["--project-dir", str(proj_b), "--no-probe", "--query", tok])
                self.assertEqual(rc_q, 0)
                body_q = "\n".join(
                    ln for ln in buf_q.getvalue().splitlines() if not ln.startswith("## Relevant Memories (query:")
                )
                self.assertNotIn(tok, body_q, f"FW-02 leak in crsi-status --query for {tok}")
                self.assertIn("_No matching memories found for this query._", body_q)

                buf_g = io.StringIO()
                with redirect_stdout(buf_g):
                    rc_g = status_main(["--project-dir", str(proj_b), "--global", "--query", tok])
                self.assertEqual(rc_g, 0)
                body_g = "\n".join(
                    ln for ln in buf_g.getvalue().splitlines() if not ln.startswith('- **Query:** "')
                )
                self.assertNotIn(tok, body_g, f"FW-02 leak in crsi-status --global --query for {tok}")

                st_b = build_status(
                    proj_b,
                    home_dir=self.isolated_home,
                    probe=False,
                    query=tok,
                    include_global=True,
                    include_unverified_candidates=False,
                )
                self.assertEqual(st_b["cross_project_lessons"], [])
                self.assertEqual(st_b["relevant_memories"], [])
                self.assertEqual(st_b["active_rules"], [])

            # 4. Unapproved candidate rule never leaks into Project B unified rule retrieval
            for use_fts5 in (True, False):
                u_rule = search_unified_memories(
                    proj_b,
                    query=cand_rule_token,
                    include_global=True,
                    home_dir=self.isolated_home,
                    use_fts5=use_fts5,
                )
                self.assertEqual(u_rule["rules"], [])

            # 5. Explicit opt-in --include-unverified-candidates surfaces lesson with [UNVERIFIED CANDIDATE] tag
            buf_opt = io.StringIO()
            with redirect_stdout(buf_opt):
                rc_opt = status_main(
                    ["--project-dir", str(proj_b), "--no-probe", "--query", cand_lesson_token, "--include-unverified-candidates"]
                )
            self.assertEqual(rc_opt, 0)
            self.assertIn(cand_lesson_token, buf_opt.getvalue())
            self.assertIn(UNVERIFIED_CANDIDATE_TAG, buf_opt.getvalue())

    def test_fw03_global_verified_promotion_scrubs_all_project_a_private_identifiers(self) -> None:
        # Synthetic secrets/PII constructed via concatenation to keep repository hygiene clean
        syn_ghp = "ghp_" + ("8" * 24)
        syn_openai = "sk-" + ("A" * 28)
        syn_email = "alice.private" + "@internal-acme.org"
        syn_win_path = "C:\\" + "Users\\SecretDev\\PrivateRepoA\\creds.py"
        syn_posix_path = "/home/" + "secretdev/PrivateRepoA/creds.py"
        syn_drive = "https://" + "drive.google.com/" + "file/d/" + ("Q" * 26) + "/view"

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj_a = root / "OriginSecretA"
            proj_b = root / "ConsumerCleanB"
            proj_a.mkdir()
            proj_b.mkdir()

            ledger_a = init_ledger(proj_a, project_name="OriginSecretA", stacks=["python"])
            init_ledger(proj_b, project_name="ConsumerCleanB", stacks=["python"])
            e1 = _seed_sim_entry(
                ledger_a,
                problem_id="CREDENTIAL_SCRUB_RULE",
                target="src/auth/token_guard.py",
                rationale="Scrub tokens and personal paths before persisting shared telemetry",
                observed_outcome="Zero secret leaks across export audit",
            )

            rule = propose_rule(
                proj_a,
                when=f"Exporting auth diagnostics for {syn_email} with token {syn_ghp}",
                action_do=f"Scrub secrets like {syn_openai} before writing outside {syn_win_path}",
                action_avoid=f"Persisting {syn_posix_path} or {syn_drive} in shared payloads",
                because="Cross-project verified rules must contain zero private identifiers or paths",
                exceptions=[f"Local-only debug logs inside {syn_win_path} (never exported)"],
                source_refs=[e1["id"]],
                stack_tags=["python"],
                concept_tags=["privacy_firewall", "credential_scrubbing"],
                path_patterns=[
                    "src/auth/*.py",
                    syn_win_path,
                    syn_posix_path,
                    "/etc/passwd",
                    "../../escape.py",
                ],
                home_dir=self.isolated_home,
            )
            approve_rule(
                proj_a,
                rule["rule_id"],
                review_note="Human approved for FW-03 scrub verification",
                promote_global=True,
                home_dir=self.isolated_home,
            )

            gates = verify_promotion_gates(proj_a, rule["rule_id"], home_dir=self.isolated_home)
            self.assertTrue(gates["eligible"])
            self.assertEqual(
                gates["gates"],
                {"secret_scrubbed": True, "verifiable_provenance": True, "explicit_approval": True},
            )

            forbidden_fragments = (
                syn_ghp,
                syn_openai,
                syn_email,
                "SecretDev",
                "secretdev",
                "Q" * 26,
                "/etc/passwd",
                "../../escape.py",
            )

            # Audit raw on-disk global_rules.jsonl
            raw_global = global_rules_path(self.isolated_home).read_text(encoding="utf-8")
            for frag in forbidden_fragments:
                self.assertNotIn(frag, raw_global, f"FW-03 leak in global_rules.jsonl: {frag}")

            # Audit Project B retrieval via load_global_rules, search_unified_memories, and build_status
            promoted = load_global_rules(home_dir=self.isolated_home)
            self.assertEqual(len(promoted), 1)
            self.assertEqual(promoted[0]["scope"]["path_patterns"], ["src/auth/*.py"])

            u_b = search_unified_memories(
                proj_b,
                query="exporting auth diagnostics scrub secrets credential scrubbing",
                include_global=True,
                home_dir=self.isolated_home,
            )
            self.assertEqual(len(u_b["rules"]), 1)
            st_b = build_status(
                proj_b,
                home_dir=self.isolated_home,
                probe=False,
                query="exporting auth diagnostics scrub secrets credential scrubbing",
                include_global=True,
                include_unverified_candidates=False,
            )
            md_b = render_markdown(st_b)

            for payload in (str(promoted), str(u_b["rules"]), md_b):
                for frag in forbidden_fragments:
                    self.assertNotIn(frag, payload, f"FW-03 leak in Project B surface: {frag}")


if __name__ == "__main__":
    unittest.main()
