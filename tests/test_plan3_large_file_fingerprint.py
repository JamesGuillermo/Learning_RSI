"""Plan 3 Phase 3.2: Large-file (>20 MiB) manifest SHA-256 & cache invalidation regression tests."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase

from crsi_kit.eval_cache import compute_eval_cache_key
from crsi_kit.loop_runner import (
    MANIFEST_HASH_MAX_BYTES,
    _capture_manifest,
    _diff_manifest,
    abort_snapshot,
    evaluate_and_select,
    snapshot_baseline,
)


def _write_large_file(path: Path, prefix: bytes, total_size: int, filler: bytes = b" ") -> None:
    """Create a file of exact total_size bytes starting with prefix."""
    path.parent.mkdir(parents=True, exist_ok=True)
    remaining = total_size - len(prefix)
    chunk = filler * (1024 * 1024)
    with path.open("wb") as fh:
        fh.write(prefix)
        while remaining > 0:
            n = min(remaining, len(chunk))
            fh.write(chunk if n == len(chunk) else filler * n)
            remaining -= n


def _mutate_prefix_preserving_size_and_mtime(path: Path, new_prefix: bytes) -> tuple[os.stat_result, os.stat_result]:
    """Overwrite leading bytes in-place while preserving exact file size and mtime_ns."""
    before = path.stat()
    with path.open("r+b") as fh:
        fh.seek(0)
        fh.write(new_prefix)
        fh.flush()
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    after = path.stat()
    return before, after


class TestPlan3LargeFileFingerprint(IsolatedCRSITestCase):
    def test_large_safety_critical_file_in_place_mutation_triggers_manifest_diff_and_cache_invalidation(self) -> None:
        """Mutating a >20 MiB safety-critical file with preserved size and mtime_ns MUST trigger diff + cache miss."""
        large_size = MANIFEST_HASH_MAX_BYTES + 4096

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "LargeCriticalProj"
            proj.mkdir()

            # 1. >20 MiB safety-critical source target file
            target_py = proj / "large_target.py"
            _write_large_file(target_py, b'TOKEN = "ALPHA"\n# ', large_size, filler=b"x")

            # 2. >20 MiB safety-critical test fixture file
            fixture_json = proj / "fixtures" / "large_golden.json"
            _write_large_file(fixture_json, b'{"golden":"BEFORE"}\n', large_size, filler=b" ")

            # Strict JSON evaluator reading leading bytes of large_target.py + large_golden.json
            counter_file = root / "eval_runs.count"
            counter_file.write_text("0", encoding="utf-8")
            ev = proj / "strict_eval.py"
            ev.write_text(
                "import json, pathlib\n"
                f"cf = pathlib.Path({str(counter_file)!r})\n"
                "cf.write_text(str(int(cf.read_text(encoding='utf-8')) + 1), encoding='utf-8')\n"
                "with open('large_target.py', 'rb') as f:\n"
                "    head = f.read(64).decode('utf-8', errors='ignore')\n"
                "with open('fixtures/large_golden.json', 'rb') as f:\n"
                "    fix_head = f.read(64).decode('utf-8', errors='ignore')\n"
                "score = 1.0 if 'OMEGA' in head else 0.5\n"
                "passed = score >= 1.0\n"
                "print(json.dumps({\n"
                "    'schema': 'crsi.eval.v1',\n"
                "    'score': score,\n"
                "    'passed': passed,\n"
                "    'evaluator_type': 'deterministic',\n"
                "    'eval_role': 'dev_signal',\n"
                "    'checks': [{'name': 'token_check', 'passed': passed, 'detail': 'checked', 'blocking': True}],\n"
                "    'blocking_failures': [] if passed else ['token_check'],\n"
                "    'summary': f'head={head[:16]} fix={fix_head[:16]}',\n"
                "}))\n",
                encoding="utf-8",
            )
            eval_cmd = f'"{sys.executable}" strict_eval.py'

            # Verify manifest entries use explicit cryptographic sha256 tag even above 20 MiB
            m1 = _capture_manifest(proj)
            sig_target_1 = m1["large_target.py"]
            sig_fix_1 = m1["fixtures/large_golden.json"]
            self.assertEqual(sig_target_1[0], "sha256")
            self.assertEqual(sig_target_1[1], large_size)
            self.assertEqual(len(str(sig_target_1[2])), 64)
            self.assertEqual(sig_fix_1[0], "sha256")
            self.assertEqual(sig_fix_1[1], large_size)
            self.assertEqual(len(str(sig_fix_1[2])), 64)

            # Populate eval cache at baseline (runs=1, miss)
            s1 = snapshot_baseline(proj, ["large_target.py"], eval_cmd, use_cache=True)
            self.assertFalse(s1["baseline_cache_hit"])
            self.assertEqual(int(counter_file.read_text(encoding="utf-8")), 1)

            # Mutate large_target.py in-place while preserving exact size and mtime_ns
            before_st, after_st = _mutate_prefix_preserving_size_and_mtime(target_py, b'TOKEN = "OMEGA"\n# ')
            self.assertEqual(after_st.st_size, before_st.st_size)
            self.assertEqual(after_st.st_mtime_ns, before_st.st_mtime_ns)

            # Manifest diff and cache key MUST detect the mutation
            m2 = _capture_manifest(proj)
            self.assertNotEqual(m1["large_target.py"], m2["large_target.py"])
            diff = _diff_manifest(m1, m2, ignored_rels=set())
            self.assertIn("large_target.py", diff["modified"])
            self.assertNotEqual(
                compute_eval_cache_key(eval_cmd, m1),
                compute_eval_cache_key(eval_cmd, m2),
            )

            # End-to-end evaluate_and_select MUST invalidate cache (miss -> runs=2) and Accept score=1.0
            res = evaluate_and_select(
                proj,
                problem_id="LARGE_TARGET_MUTATION",
                model="TestModel",
                rationale="Mutate >20 MiB target with preserved size and mtime_ns",
                predicted_outcome="Cache miss and score 1.0",
                global_log=False,
            )
            self.assertEqual(res["verdict"], "Accepted", msg=f"Unexpected verdict: {res}")
            self.assertFalse(res["cache_hit"], "Eval cache must invalidate on >20 MiB same-size/same-mtime edit")
            self.assertEqual(int(counter_file.read_text(encoding="utf-8")), 2)

            # Mutate >20 MiB fixture in-place with preserved size & mtime_ns -> next snapshot MUST miss cache
            s2 = snapshot_baseline(proj, ["large_target.py"], eval_cmd, use_cache=True)
            self.assertTrue(s2["baseline_cache_hit"])
            abort_snapshot(proj)

            fb, fa = _mutate_prefix_preserving_size_and_mtime(fixture_json, b'{"golden":"AFTER!"}\n')
            self.assertEqual(fa.st_size, fb.st_size)
            self.assertEqual(fa.st_mtime_ns, fb.st_mtime_ns)

            m3 = _capture_manifest(proj)
            self.assertIn("fixtures/large_golden.json", _diff_manifest(m2, m3, ignored_rels=set())["modified"])
            s3 = snapshot_baseline(proj, ["large_target.py"], eval_cmd, use_cache=True)
            self.assertFalse(s3["baseline_cache_hit"], "Eval cache must invalidate on >20 MiB fixture mutation")
            self.assertEqual(int(counter_file.read_text(encoding="utf-8")), 3)
            abort_snapshot(proj)

    def test_large_class_b_binary_is_tagged_stat_unverified_unless_promoted(self) -> None:
        """Class B >20 MiB non-critical binary uses tagged stat_unverified, promoted to sha256 when critical."""
        large_size = MANIFEST_HASH_MAX_BYTES + 4096

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "ClassBProj"
            proj.mkdir()
            blob = proj / "media" / "clip.bin"
            _write_large_file(blob, b"\x00\x01\x02\x03", large_size, filler=b"\x00")
            st = blob.stat()

            manifest = _capture_manifest(proj)
            sig = manifest["media/clip.bin"]
            self.assertEqual(sig, ["stat_unverified", large_size, int(st.st_mtime_ns)])
            self.assertNotEqual(sig[0], "sha256")

            # Promoting via extra_critical_rels (e.g. declared --target) enforces unconditional SHA-256
            promoted = _capture_manifest(proj, extra_critical_rels={"media/clip.bin"})
            psig = promoted["media/clip.bin"]
            self.assertEqual(psig[0], "sha256")
            self.assertEqual(psig[1], large_size)
            self.assertEqual(len(str(psig[2])), 64)

    def test_class_a_vs_class_b_classifier_matrix(self) -> None:
        """Verify Class A1-A6 paths require unconditional SHA-256 while Class B binaries do not."""
        from crsi_kit.loop_runner import _requires_unconditional_sha256

        class_a_paths = [
            "eval_suite/eval.py",
            "eval_suite/large_data.bin",
            "tests/test_core.py",
            "fixtures/golden.dat",
            "pyproject.toml",
            "package-lock.json",
            "requirements-dev.txt",
            ".github/workflows/ci.yml",
            "Makefile",
            "vitest.config.ts",
            "jest.config.js",
            "src/module.py",
            "web/app.tsx",
            "db/schema.sql",
            ".crsi_eval_cache.json",
            "sim_ledger.json",
        ]
        for rel in class_a_paths:
            self.assertTrue(_requires_unconditional_sha256(rel), f"Expected Class A unconditional SHA-256 for {rel}")

        class_b_paths = [
            "media/demo.mp4",
            "assets/weights.safetensors",
            "data/events.parquet",
            "archives/bundle.zip",
            "blobs/raw.bin",
        ]
        for rel in class_b_paths:
            self.assertFalse(_requires_unconditional_sha256(rel), f"Expected Class B fast stat allowed for {rel}")
            self.assertTrue(
                _requires_unconditional_sha256(rel, extra_critical_rels={rel}),
                f"Expected Class B path {rel} to promote to Class A when in extra_critical_rels",
            )


if __name__ == "__main__":
    unittest.main()
