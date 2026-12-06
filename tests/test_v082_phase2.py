"""v0.8.2 Phase 2 tests: atomic mutate_global_lessons, --cache-extra-input & cache_eval=false opt-out, and [tool.crsi] auto-defaults."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

try:
    from tests._test_isolation import IsolatedCRSITestCase
except ImportError:
    from _test_isolation import IsolatedCRSITestCase

from crsi_kit.loop_runner import (
    _parse_cache_extra_inputs,
    abort_snapshot,
    evaluate_and_select,
    main as loop_main,
    snapshot_baseline,
)
from crsi_kit.sim_store import (
    global_lessons_path,
    mutate_global_lessons,
    record_global_lesson,
)
from crsi_kit.stack_detector import is_eval_cache_allowed
from crsi_kit.workspace_sync import import_global_lessons


class TestV082Phase2(IsolatedCRSITestCase):
    def test_v082_phase2_atomic_lessons_cache_extra_inputs_opt_out_and_eval_defaults(self) -> None:
        """v0.8.2 Phase 2: atomic mutate_global_lessons, --cache-extra-input invalidation, cache_eval=false, and optional --eval-cmd."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1. Atomic mutate_global_lessons concurrent append + import loses ZERO records and never produces torn JSONL
            fake_home = root / "AtomicHome"
            fake_home.mkdir()
            bundle = root / "bundle.jsonl"
            bundle_rows = [
                {
                    "timestamp": f"2026-12-02T10:00:{i:02d}+00:00",
                    "problem_id": f"ATOM_IMP_{i}",
                    "stack_tags": ["python"],
                    "verdict": "Accepted",
                    "score_delta": 0.1,
                    "target_type": "a.py",
                    "rationale": f"Atomic import {i}",
                    "observed_outcome": "ok",
                    "failure_signatures": [],
                }
                for i in range(5)
            ]
            bundle.write_text("\n".join(json.dumps(r) for r in bundle_rows) + "\n", encoding="utf-8")

            def _worker(i: int) -> None:
                if i % 3 == 0:
                    import_global_lessons(bundle, home_dir=fake_home)
                elif i % 3 == 1:
                    record_global_lesson(
                        {
                            "problem_id": f"ATOM_REC_{i}",
                            "verdict": "Accepted",
                            "stack_tags": ["python"],
                            "target": "a.py",
                            "rationale": f"Atomic record {i}",
                            "observed_outcome": "ok",
                        },
                        home_dir=fake_home,
                    )
                else:
                    mutate_global_lessons(lambda items: (items, len(items)), home_dir=fake_home)

            with ThreadPoolExecutor(max_workers=6) as pool:
                list(pool.map(_worker, range(12)))

            lines = [
                ln for ln in global_lessons_path(fake_home).read_text(encoding="utf-8").splitlines()
                if ln.strip()
            ]
            parsed = [json.loads(ln) for ln in lines]
            pids = {item["problem_id"] for item in parsed}
            for i in range(5):
                self.assertIn(f"ATOM_IMP_{i}", pids)
            for i in range(12):
                if i % 3 == 1:
                    self.assertIn(f"ATOM_REC_{i}", pids)

            # 2. --cache-extra-input parser + cache key invalidation on changed extra input
            self.assertEqual(_parse_cache_extra_inputs(["DB=v1", "REGION = us"]), {"DB": "v1", "REGION": "us"})
            with self.assertRaises(ValueError):
                _parse_cache_extra_inputs(["BAD_FORMAT_NO_EQUALS"])

            c_proj = root / "CacheExtraProj"
            c_proj.mkdir()
            (c_proj / "app.py").write_text("X = 1\n", encoding="utf-8")
            counter = root / "runs_outside.txt"
            ev_script = c_proj / "count_eval.py"
            ev_script.write_text(
                "import json, pathlib\n"
                f"p = pathlib.Path({str(counter)!r})\n"
                "n = int(p.read_text()) + 1 if p.exists() else 1\n"
                "p.write_text(str(n))\n"
                "print(json.dumps({'score': 1.0, 'summary': f'run {n}'}))\n",
                encoding="utf-8",
            )
            ev_cmd = f'"{sys.executable}" count_eval.py'
            st1 = snapshot_baseline(c_proj, ["app.py"], ev_cmd, use_cache=True, cache_extra_inputs={"SCHEMA": "v1"})
            self.assertFalse(st1["baseline_cache_hit"])
            self.assertEqual(int(counter.read_text()), 1)
            # Same extra input -> cache hit!
            res_hit = evaluate_and_select(
                c_proj,
                problem_id="CACHE_EXTRA_HIT",
                model="<your-model>",
                rationale="Same extra input hits cache",
                predicted_outcome="hit",
                use_cache=True,
                cache_extra_inputs={"SCHEMA": "v1"},
                global_log=False,
            )
            self.assertTrue(res_hit["cache_hit"])
            self.assertEqual(int(counter.read_text()), 1)

            # Different extra input -> cache miss!
            st2 = snapshot_baseline(c_proj, ["app.py"], ev_cmd, use_cache=True, cache_extra_inputs={"SCHEMA": "v2"})
            self.assertFalse(st2["baseline_cache_hit"])
            self.assertEqual(int(counter.read_text()), 2)
            abort_snapshot(c_proj)

            # 3. [tool.crsi] cache_eval = false hard opt-out + optional --eval-cmd auto-default on CLI
            opt_proj = root / "OptOutProj"
            opt_proj.mkdir()
            (opt_proj / "app.py").write_text("Y = 1\n", encoding="utf-8")
            (opt_proj / "eval_suite").mkdir()
            (opt_proj / "eval_suite" / "eval.py").write_text(
                "import json; print(json.dumps({'score': 1.0, 'summary': 'ok'}))\n",
                encoding="utf-8",
            )
            py_posix = sys.executable.replace("\\", "/")
            (opt_proj / "pyproject.toml").write_text(
                f'[tool.crsi]\neval_cmd = "\\"{py_posix}\\" eval_suite/eval.py"\n'
                f'fast_eval_cmd = "\\"{py_posix}\\" eval_suite/eval.py"\n'
                "cache_eval = false\n",
                encoding="utf-8",
            )
            self.assertFalse(is_eval_cache_allowed(opt_proj))

            # CLI snapshot WITHOUT --eval-cmd resolves [tool.crsi] eval_cmd and disables cache due to cache_eval=false!
            with redirect_stdout(io.StringIO()):
                rc = loop_main(["--project-dir", str(opt_proj), "snapshot", "--target", "app.py", "--cache-eval"])
            self.assertEqual(rc, 0)
            saved_state = json.loads((opt_proj / ".crsi_state.json").read_text(encoding="utf-8"))
            self.assertIn("eval_suite/eval.py", saved_state["eval_cmd"])
            self.assertIn("eval_suite/eval.py", saved_state["fast_eval_cmd"])
            self.assertFalse(saved_state["use_cache"])
            abort_snapshot(opt_proj)


if __name__ == "__main__":
    unittest.main()
