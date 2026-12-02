"""v0.8.3 Phase 2 tests: trial recorder P2 hardening & real multi-process global lessons stress."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from crsi_kit.sim_store import global_lessons_path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_record_trial_module():
    mod_path = REPO_ROOT / "examples" / "real_transfer_trial" / "record_trial.py"
    spec = importlib.util.spec_from_file_location("_test_v083_record_trial", mod_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class V083P2HardeningTests(unittest.TestCase):
    def test_record_trial_rejects_bool_and_float_for_integer_fields(self) -> None:
        mod = _load_record_trial_module()
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "trial_runs.jsonl"
            base = dict(
                arm="B",
                model="ModelX",
                sim_used=True,
                tasks_solved=2,
                tasks_total=3,
                attempts=2,
                input_tokens=100,
                output_tokens=50,
                validation_seconds=1.5,
                repeat_rejections=0,
                regressions=0,
                estimated_cost_usd=0.02,
            )
            # Bool rejected on every integer and float numeric field
            for bad_field in (
                "tasks_solved",
                "tasks_total",
                "attempts",
                "input_tokens",
                "output_tokens",
                "repeat_rejections",
                "regressions",
                "validation_seconds",
                "estimated_cost_usd",
            ):
                payload = dict(base)
                payload[bad_field] = True
                with self.assertRaises(ValueError, msg=f"{bad_field}=True should raise ValueError"):
                    mod.record_trial_run(log, **payload)

            # Float rejected on every integer field
            for int_field in (
                "tasks_solved",
                "tasks_total",
                "attempts",
                "input_tokens",
                "output_tokens",
                "repeat_rejections",
                "regressions",
            ):
                payload = dict(base)
                payload[int_field] = 1.5
                with self.assertRaises(ValueError, msg=f"{int_field}=1.5 should raise ValueError"):
                    mod.record_trial_run(log, **payload)

            # Valid baseline still succeeds cleanly
            rec = mod.record_trial_run(log, **base)
            self.assertEqual(rec["tasks_solved"], 2)
            self.assertEqual(rec["total_tokens"], 150)

    def test_record_trial_malformed_jsonl_reported_without_crashing(self) -> None:
        mod = _load_record_trial_module()
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "trial_runs.jsonl"
            mod.record_trial_run(
                log,
                arm="C",
                model="ModelY",
                sim_used=True,
                tasks_solved=3,
                tasks_total=3,
                attempts=3,
                input_tokens=300,
                output_tokens=120,
                validation_seconds=4.2,
            )
            # Inject a truncated line and a non-dict JSON line
            with log.open("a", encoding="utf-8") as fh:
                fh.write("{truncated_json\n")
                fh.write("[1, 2, 3]\n")
            mod.record_trial_run(
                log,
                arm="B",
                model="ModelY",
                sim_used=False,
                tasks_solved=1,
                tasks_total=3,
                attempts=4,
            )

            rep = mod.summarize_trial_runs(log)
            self.assertEqual(rep["total_runs"], 2)
            self.assertEqual(rep["malformed_count"], 2)
            self.assertEqual([m["line"] for m in rep["malformed_lines"]], [2, 3])
            self.assertIn("Warning: skipped 2 malformed JSONL line(s)", rep["markdown_table"])
            self.assertEqual(rep["arms"]["C"]["tasks_solved"], 3)
            self.assertEqual(rep["arms"]["B"]["tasks_solved"], 1)

            with self.assertRaises(ValueError):
                mod.summarize_trial_runs(log, strict=True)
            with self.assertRaises(ValueError):
                mod.load_trial_runs(log, strict=True)

    def test_record_trial_multiprocess_concurrent_writes(self) -> None:
        mod = _load_record_trial_module()
        script_path = REPO_ROOT / "examples" / "real_transfer_trial" / "record_trial.py"
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "concurrent_trials.jsonl"
            worker_code = (
                "import importlib.util, sys\n"
                f"spec = importlib.util.spec_from_file_location('rt', {str(script_path)!r})\n"
                "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n"
                "wid = int(sys.argv[1])\n"
                "for i in range(5):\n"
                f"    m.record_trial_run({str(log)!r}, arm='C', model=f'M{{wid}}', sim_used=True, "
                "tasks_solved=1, tasks_total=1, attempts=1, notes=f'w{wid}-i{i}')\n"
            )
            procs = [
                subprocess.Popen(
                    [sys.executable, "-c", worker_code, str(wid)],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                for wid in range(4)
            ]
            for proc in procs:
                out, err = proc.communicate(timeout=60)
                self.assertEqual(proc.returncode, 0, msg=f"worker failed: {err}\n{out}")

            records, malformed = mod.load_trial_runs_with_diagnostics(log)
            self.assertEqual(malformed, [])
            self.assertEqual(len(records), 20)
            notes = {r["notes"] for r in records}
            self.assertEqual(len(notes), 20)

    def test_global_lessons_true_multiprocess_concurrency(self) -> None:
        """Spawn 6 real OS Python subprocesses concurrently mutating ~/.crsi/lessons.jsonl."""
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            fake_home.mkdir()
            bundle_a = Path(tmp) / "bundle_a.jsonl"
            bundle_b = Path(tmp) / "bundle_b.jsonl"
            for bpath, prefix in ((bundle_a, "IMP_A"), (bundle_b, "IMP_B")):
                lines = [
                    json.dumps(
                        {
                            "problem_id": f"{prefix}_{idx}",
                            "verdict": "Accepted",
                            "stack_tags": ["python"],
                            "rationale": f"Imported lesson {prefix}_{idx}",
                            "observed_outcome": "Passed",
                        }
                    )
                    for idx in range(4)
                ]
                bpath.write_text("\n".join(lines) + "\n", encoding="utf-8")

            rec_worker = (
                "import sys\n"
                f"sys.path.insert(0, {str(REPO_ROOT)!r})\n"
                "from crsi_kit.sim_store import record_global_lesson\n"
                "wid = int(sys.argv[1])\n"
                "for i in range(5):\n"
                "    res = record_global_lesson({\n"
                "        'problem_id': f'MP_REC_{wid}_{i}',\n"
                "        'verdict': 'Accepted',\n"
                "        'stack_tags': ['python'],\n"
                "        'rationale': f'Multiprocess worker {wid} lesson {i}',\n"
                "        'observed_outcome': 'Passed',\n"
                f"    }}, home_dir={str(fake_home)!r})\n"
                "    assert res is not None, f'failed lesson {wid}-{i}'\n"
            )
            imp_worker = (
                "import sys\n"
                f"sys.path.insert(0, {str(REPO_ROOT)!r})\n"
                "from crsi_kit.workspace_sync import import_global_lessons\n"
                f"res = import_global_lessons(sys.argv[1], home_dir={str(fake_home)!r})\n"
                "assert res['total'] >= 4\n"
            )

            procs = [
                subprocess.Popen(
                    [sys.executable, "-c", rec_worker, str(wid)],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                for wid in range(4)
            ]
            procs.append(
                subprocess.Popen(
                    [sys.executable, "-c", imp_worker, str(bundle_a)],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
            )
            procs.append(
                subprocess.Popen(
                    [sys.executable, "-c", imp_worker, str(bundle_b)],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
            )

            for proc in procs:
                out, err = proc.communicate(timeout=60)
                self.assertEqual(proc.returncode, 0, msg=f"worker failed: {err}\n{out}")

            lessons_file = global_lessons_path(fake_home)
            self.assertTrue(lessons_file.is_file())
            raw_lines = [ln for ln in lessons_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
            parsed = [json.loads(ln) for ln in raw_lines]
            ids = {item["problem_id"] for item in parsed}
            expected_ids = {f"MP_REC_{w}_{i}" for w in range(4) for i in range(5)}
            expected_ids |= {f"IMP_A_{i}" for i in range(4)}
            expected_ids |= {f"IMP_B_{i}" for i in range(4)}
            self.assertEqual(ids, expected_ids, f"lost lessons: {expected_ids - ids}")
            self.assertEqual(len(parsed), 28)


if __name__ == "__main__":
    unittest.main()
