"""AEGL Ticket 1.2 tests: 2-Stage Hybrid Benchmark, Zero-Leakage Guard & Discriminability.

Verifies:
1. Real frozen examples/aegl_bench/manifest.json validates with 0 errors and 0 leaks.
2. All 36 Stage A tasks pass INV-01 discriminability (starter fails, reference passes).
3. Stage B skeleton remains audit-only (payloads_imported=False, tasks=[]).
4. Synthetic poisoned manifests (task_id, convention_family, answer_token, file hash,
   missing license/provenance, tampered split_hashes) fail nonzero (INV-02 / INV-09).
5. Trivial starter-passing oracle fails INV-01 discriminability.
6. Non-stdlib import triggers INV-09 audit error.
7. Live crsi_kit.aegl_feed integration surfaces the frozen manifest & 0 leaks badge.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import shutil
import tempfile
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase

from crsi_kit.aegl_benchmark import (
    audit_leakage,
    audit_stdlib_imports,
    compute_split_hashes,
    compute_task_bundle_sha256,
    load_manifest,
    main as bench_main,
    validate_manifest,
    verify_suite_discriminability,
    verify_task_discriminability,
)
from crsi_kit.aegl_feed import build_aegl_feed

REPO_ROOT = Path(__file__).resolve().parent.parent
BENCH_ROOT = REPO_ROOT / "examples" / "aegl_bench"
STAGE_A_MANIFEST = BENCH_ROOT / "manifest.json"
STAGE_B_SKELETON = BENCH_ROOT / "stage_b_manifest_skeleton.json"


def _copy_mini_bench(dest: Path) -> dict:
    """Copy real Stage A bench into temp dir for safe mutation/poisoning tests."""
    shutil.copytree(BENCH_ROOT, dest, ignore=shutil.ignore_patterns("__pycache__"))
    return load_manifest(dest / "manifest.json")


def _write_manifest(dest: Path, manifest: dict) -> Path:
    mp = dest / "manifest.json"
    mp.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return mp


class TestAeglBenchmark(IsolatedCRSITestCase):
    def test_real_stage_a_manifest_valid_and_zero_leaks(self) -> None:
        res = validate_manifest(STAGE_A_MANIFEST)
        self.assertTrue(res["valid"], msg=f"Unexpected validation errors: {res['errors']}")
        self.assertEqual(res["errors"], [])
        self.assertEqual(res["split_counts"], {"train": 8, "dev": 12, "holdout": 16})
        self.assertEqual(res["leak_audit"]["status"], "passed")
        self.assertEqual(res["leak_audit"]["leaks_detected"], 0)
        self.assertEqual(bench_main(["validate", str(STAGE_A_MANIFEST)]), 0)
        self.assertEqual(bench_main(["audit-leakage", str(STAGE_A_MANIFEST)]), 0)

    def test_legacy_suites_honestly_labeled(self) -> None:
        manifest = load_manifest(STAGE_A_MANIFEST)
        legacy = manifest.get("legacy_suites", {})
        self.assertEqual(legacy.get("examples/sim_ab_benchmark"), "mechanism_test")
        self.assertIn(legacy.get("examples/cognitive_transfer_bench"), {"mechanism_test", "retrieval_diagnostic"})

    def test_stage_b_skeleton_valid_and_blocks_import(self) -> None:
        res = validate_manifest(STAGE_B_SKELETON)
        self.assertTrue(res["valid"], msg=f"Stage B skeleton errors: {res['errors']}")
        skel = load_manifest(STAGE_B_SKELETON)
        self.assertIs(skel["payloads_imported"], False)
        self.assertEqual(skel["tasks"], [])

        with tempfile.TemporaryDirectory() as tmp:
            bad = copy.deepcopy(skel)
            bad["payloads_imported"] = True
            mp = Path(tmp) / "stage_b_bad.json"
            mp.write_text(json.dumps(bad, indent=2) + "\n", encoding="utf-8")
            bad_res = validate_manifest(mp)
            self.assertFalse(bad_res["valid"])
            self.assertEqual(bench_main(["validate", str(mp)]), 1)

    def test_stage_a_inv01_all_tasks_discriminative(self) -> None:
        res = verify_suite_discriminability(STAGE_A_MANIFEST, timeout=20)
        self.assertEqual(res["total_tasks"], 36)
        self.assertEqual(
            res["discriminative_count"],
            36,
            msg=f"Non-discriminative tasks: {res['excluded_tasks']}",
        )
        self.assertTrue(res["passed"])

    def test_poisoned_holdout_id_in_dev_fails_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "bench"
            m = _copy_mini_bench(root)
            holdout_id = next(t["task_id"] for t in m["tasks"] if t["split"] == "holdout")
            for t in m["tasks"]:
                if t["split"] == "dev":
                    t["description"] = f"References {holdout_id} accidentally."
                    break
            m["split_hashes"] = compute_split_hashes(m["tasks"])
            mp = _write_manifest(root, m)
            leak = audit_leakage(m, root)
            self.assertGreater(leak["leaks_detected"], 0)
            self.assertEqual(bench_main(["audit-leakage", str(mp)]), 1)
            self.assertEqual(bench_main(["validate", str(mp)]), 1)

    def test_poisoned_holdout_answer_token_in_train_file_fails_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "bench"
            m = _copy_mini_bench(root)
            ho_tok = next(t["answer_tokens"][0] for t in m["tasks"] if t["split"] == "holdout")
            tr_task = next(t for t in m["tasks"] if t["split"] == "train")
            wp = root / tr_task["starter_dir"] / "worker.py"
            wp.write_text(wp.read_text(encoding="utf-8") + f"\n# leaked: {ho_tok}\n", encoding="utf-8")
            tr_task["sha256"] = compute_task_bundle_sha256(root, tr_task)
            m["split_hashes"] = compute_split_hashes(m["tasks"])
            mp = _write_manifest(root, m)
            leak = audit_leakage(m, root)
            self.assertTrue(any(lk["dimension"] == "answer_token_text_scan" for lk in leak["leaks"]))
            self.assertEqual(bench_main(["audit-leakage", str(mp)]), 1)

    def test_poisoned_convention_family_overlap_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "bench"
            m = _copy_mini_bench(root)
            ho_fam = next(t["convention_family"] for t in m["tasks"] if t["split"] == "holdout")
            for t in m["tasks"]:
                if t["split"] == "train":
                    t["convention_family"] = ho_fam
                    break
            mp = _write_manifest(root, m)
            leak = audit_leakage(m, root)
            self.assertTrue(any(lk["dimension"] == "convention_family" for lk in leak["leaks"]))
            self.assertEqual(bench_main(["validate", str(mp)]), 1)

    def test_poisoned_duplicate_file_hash_cross_split_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "bench"
            m = _copy_mini_bench(root)
            ho_task = next(t for t in m["tasks"] if t["split"] == "holdout")
            tr_task = next(t for t in m["tasks"] if t["split"] == "train")
            shutil.copy2(root / ho_task["starter_dir"] / "policy.py", root / tr_task["starter_dir"] / "policy.py")
            tr_task["sha256"] = compute_task_bundle_sha256(root, tr_task)
            m["split_hashes"] = compute_split_hashes(m["tasks"])
            mp = _write_manifest(root, m)
            leak = audit_leakage(m, root)
            self.assertTrue(any(lk["dimension"] == "file_sha256" for lk in leak["leaks"]))
            self.assertEqual(bench_main(["audit-leakage", str(mp)]), 1)

    def test_missing_license_or_provenance_fails_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "bench"
            m = _copy_mini_bench(root)
            m["tasks"][0]["license"] = ""
            m["tasks"][1]["oracle_provenance"] = ""
            mp = _write_manifest(root, m)
            res = validate_manifest(mp)
            self.assertFalse(res["valid"])
            self.assertTrue(any("license" in e for e in res["errors"]))
            self.assertTrue(any("oracle_provenance" in e for e in res["errors"]))
            self.assertEqual(bench_main(["validate", str(mp)]), 1)

    def test_tampered_split_hash_fails_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "bench"
            m = _copy_mini_bench(root)
            m["split_hashes"]["holdout"] = "f" * 64
            mp = _write_manifest(root, m)
            res = validate_manifest(mp)
            self.assertFalse(res["valid"])
            self.assertTrue(any("split_hashes" in e for e in res["errors"]))
            self.assertEqual(bench_main(["validate", str(mp)]), 1)

    def test_non_stdlib_import_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_py = Path(tmp) / "bad_task.py"
            bad_py.write_text("import nonexistent_third_party_pkg\n", encoding="utf-8")
            errs = audit_stdlib_imports([bad_py])
            self.assertEqual(len(errs), 1)
            self.assertIn("nonexistent_third_party_pkg", errs[0])

    def test_trivial_oracle_fails_discriminability(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "bench"
            m = _copy_mini_bench(root)
            task = m["tasks"][0]
            (root / task["test_path"]).write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n",
                encoding="utf-8",
            )
            res = verify_task_discriminability(task, root, timeout=15)
            self.assertFalse(res["starter_failed"])
            self.assertFalse(res["discriminative"])
            self.assertEqual(res["exclusion_code"], "EXCL_ORACLE_FLAKY")

    def test_live_aegl_feed_surfaces_frozen_manifest_and_zero_leaks(self) -> None:
        feed = build_aegl_feed(REPO_ROOT)
        self.assertEqual(feed["state"], "ok", msg=f"Feed errors: {feed['errors']}")
        self.assertFalse(feed["fail_closed"])
        bench = feed["benchmark"]
        self.assertTrue(bench["present"])
        self.assertEqual(bench["manifest_id"], "aegl_stage_a_v1")
        self.assertEqual(bench["manifest_version"], "1.0.0")
        self.assertEqual(bench["split_counts"], {"train": 8, "dev": 12, "holdout": 16})
        self.assertEqual(bench["leak_audit"], {"leaks_detected": 0, "status": "passed"})
        self.assertEqual(set(bench["split_hashes"].keys()), {"train", "dev", "holdout"})


if __name__ == "__main__":
    unittest.main()
