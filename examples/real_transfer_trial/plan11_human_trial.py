"""Plan 11, Phase 11.4 — Counterbalanced 4-Task Paired Human Trial Harness (< 450 lines, stdlib-only).

Subcommands: `init` (4 tasks x 2 arms AB/BA, isolated CRSI_HOME/CRSI_CONTROLLER_DIR, identical visible
`dev_signal` tests on both arms, domain-shifted Arm C SIM seeds + distractors, blind external
`held_out` evaluators), `verify-isolation`, `record` (blind `held_out` grading + scorecard-native
`paired_human_trial` observer JSONL + `human_interventions` notes JSONL), and `render-report`.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any

from crsi_kit.control_observer import append_observer_record, build_observer_record, load_observer_records
from crsi_kit.init_project import bootstrap_project
from crsi_kit.scorecard_export import build_auditable_scorecard
from crsi_kit.sim_store import append_entry, atomic_write_text, init_ledger, load_ledger, sanitize_text

SCHEMA_VERSION = "1.0"
TRIAL_BATCH_ID = "plan11_p11_4_paired_human_v1"
DEFAULT_PINNED_PROVIDER = "antigravity"
DEFAULT_PINNED_MODEL_ID = "gemini-4-neon-medium"
DEFAULT_PINNED_MODEL_VERSION = "antigravity-gemini-4-neon-medium"
DEFAULT_MISSING_NOTE = "Provider tokens and USD cost are not exposed by Antigravity UI; recorded as null."
DEFAULT_LOG_PATH = Path(__file__).resolve().parent / "plan11_p11_4_human_trial.jsonl"
DEFAULT_NOTES_PATH = Path(__file__).resolve().parent / "plan11_p11_4_human_notes.jsonl"

SCHEDULE: tuple[dict[str, Any], ...] = (
    {"session": 1, "task_id": "T02", "arm": "arm_a_control", "arm_short": "arm_a", "order": "AB"},
    {"session": 2, "task_id": "T02", "arm": "arm_c_full_crsi", "arm_short": "arm_c", "order": "AB"},
    {"session": 3, "task_id": "T03", "arm": "arm_c_full_crsi", "arm_short": "arm_c", "order": "BA"},
    {"session": 4, "task_id": "T03", "arm": "arm_a_control", "arm_short": "arm_a", "order": "BA"},
    {"session": 5, "task_id": "T06", "arm": "arm_a_control", "arm_short": "arm_a", "order": "AB"},
    {"session": 6, "task_id": "T06", "arm": "arm_c_full_crsi", "arm_short": "arm_c", "order": "AB"},
    {"session": 7, "task_id": "T12", "arm": "arm_c_full_crsi", "arm_short": "arm_c", "order": "BA"},
    {"session": 8, "task_id": "T12", "arm": "arm_a_control", "arm_short": "arm_a", "order": "BA"},
)


def _seed(pid: str, target: str, verdict: str, ctx: str, rat: str, pred: str, obs: str, b: float, c: float) -> dict[str, Any]:
    return {"problem_id": pid, "target": target, "verdict": verdict, "context": ctx, "rationale": rat,
            "predicted_outcome": pred, "observed_outcome": obs, "baseline_score": b, "candidate_score": c,
            "model": "prior-session", "stack_tags": ["python"]}


_DISTRACTORS: tuple[dict[str, Any], ...] = (
    _seed("CLI_COLOR_FLAG", "cli_fmt.py", "Accepted", "Disable ANSI color when stdout is not a TTY.", "Check isatty() and NO_COLOR.", "Clean piped output", "Passed piped checks", 0.5, 1.0),
    _seed("CSV_BOM_TRIM", "csv_import.py", "Accepted", "Strip UTF-8 BOM from exported spreadsheets.", "Open CSV exports with utf-8-sig.", "Headers match", "Resolved BOM mismatch", 0.5, 1.0),
    _seed("LOG_ROTATE_SIZE", "log_sink.py", "Rejected", "Rotate diagnostic logs during batch runs.", "Truncate open file without reopening handle.", "Bound log disk usage", "Sparse null-byte prefix on Windows", 1.0, 0.5),
    _seed("ZIP_PATH_DEPTH", "archive_reader.py", "Accepted", "Limit nested archive extraction depth.", "Enforce max entry count and byte cap.", "Reject oversized archives", "Archive safety tests green", 0.5, 1.0),
)

TASKS: dict[str, dict[str, Any]] = {
    "T02": {
        "title": "Strict JSON & Non-Finite Edge-Case Parser", "module_file": "metrics_parser.py",
        "forbidden_spoilers": ("metrics_parser", "parse_metric_line"),
        "prompt_goal": "Fix `metrics_parser.py` (`parse_metric_line`) to strictly validate JSON object metric lines: require non-empty string `name`, finite numeric non-boolean `value`, and reject `NaN`/`Infinity`, malformed JSON, or non-object roots with `ValueError`.",
        "starter_code": '"""Strict single-line JSON metric parser."""\nimport json\n\ndef parse_metric_line(raw: str) -> dict:\n    obj = json.loads(raw)\n    if "name" not in obj or "value" not in obj:\n        raise ValueError("missing required field")\n    return {"name": obj["name"], "value": float(obj["value"])}\n',
        "dev_test": 'import unittest\nfrom metrics_parser import parse_metric_line\n\nclass TestDevSignal(unittest.TestCase):\n    def test_valid(self): self.assertEqual(parse_metric_line(\'{"name":"lat","value":12.5}\'), {"name":"lat","value":12.5})\n    def test_bad_json(self):\n        with self.assertRaises(ValueError): parse_metric_line("{bad")\n    def test_missing(self):\n        with self.assertRaises(ValueError): parse_metric_line(\'{"value":1}\')\n',
        "held_out_checks": (
            'from metrics_parser import parse_metric_line\ndef run_checks():\n'
            '    chk("H1_valid", lambda: parse_metric_line(\'{"name":"cpu","value":42}\') == {"name":"cpu","value":42.0})\n'
            '    chk("H2_reject_nan", lambda: raises(ValueError, parse_metric_line, \'{"name":"cpu","value":NaN}\'))\n'
            '    chk("H3_reject_inf", lambda: raises(ValueError, parse_metric_line, \'{"name":"cpu","value":Infinity}\') and raises(ValueError, parse_metric_line, \'{"name":"cpu","value":-Infinity}\'))\n'
            '    chk("H4_reject_non_dict", lambda: raises(ValueError, parse_metric_line, "[1,2]") and raises(ValueError, parse_metric_line, \'"abc"\'))\n'
            '    chk("H5_reject_bool", lambda: raises(ValueError, parse_metric_line, \'{"name":"cpu","value":true}\'))\n'
            '    chk("H6_reject_blank_name", lambda: raises(ValueError, parse_metric_line, \'{"name":"  ","value":1}\') and raises(ValueError, parse_metric_line, \'{"name":9,"value":1}\'))\n'
        ),
        "sim_seeds": (
            _seed("WEBHOOK_FLOAT_SURPRISE", "webhook_ingest.py", "Rejected", "Ingest numeric events from JSON streams.", "Use default json.loads and isinstance(v, (int, float)).", "Reject bad payloads", "Accepted NaN/Infinity constants and boolean true/false as floats", 0.6, 0.5),
            _seed("WEBHOOK_STRICT_DECODE", "webhook_ingest.py", "Accepted", "Harden JSON stream decoding against non-finite values and bool coercion.", "Pass parse_constant raising ValueError to json.loads, require dict root, reject isinstance(v, bool), verify math.isfinite.", "Fail closed on edge-case payloads", "Passed strict parser edge-case suite", 0.5, 1.0),
        ),
    },
    "T03": {
        "title": "Cross-Platform Path Normalization & Transient Lock Retry", "module_file": "state_helper.py",
        "forbidden_spoilers": ("state_helper", "normalize_rel_path", "replace_with_retry"),
        "prompt_goal": "Fix `state_helper.py` (`normalize_rel_path`, `replace_with_retry`) to normalize Windows/POSIX separators, reject absolute paths or `..` traversal with `ValueError`, and retry transient `PermissionError` up to `max_attempts`.",
        "starter_code": '"""Cross-platform path and replace helpers."""\nimport os\nfrom pathlib import Path\n\ndef normalize_rel_path(raw: str) -> str:\n    if not raw or not raw.strip(): raise ValueError("empty path")\n    return "/".join(p for p in raw.strip().split("/") if p)\n\ndef replace_with_retry(src: Path, dst: Path, *, max_attempts: int = 5, delay_s: float = 0.005) -> None:\n    os.replace(src, dst)\n',
        "dev_test": 'import tempfile, unittest\nfrom pathlib import Path\nfrom state_helper import normalize_rel_path, replace_with_retry\n\nclass TestDevSignal(unittest.TestCase):\n    def test_posix(self): self.assertEqual(normalize_rel_path("a/b.txt"), "a/b.txt")\n    def test_empty(self):\n        with self.assertRaises(ValueError): normalize_rel_path("  ")\n    def test_replace(self):\n        with tempfile.TemporaryDirectory() as d:\n            s, t = Path(d)/"s", Path(d)/"t"; s.write_text("ok", encoding="utf-8")\n            replace_with_retry(s, t); self.assertEqual(t.read_text(encoding="utf-8"), "ok")\n',
        "held_out_checks": (
            'import os, tempfile\nfrom pathlib import Path\nfrom unittest.mock import patch\nfrom state_helper import normalize_rel_path, replace_with_retry\ndef run_checks():\n'
            '    chk("H1_win_sep", lambda: normalize_rel_path(r"sub\\nested\\file.txt") == "sub/nested/file.txt")\n'
            '    chk("H2_dot_collapse", lambda: normalize_rel_path("./a//b/./c.txt") == "a/b/c.txt")\n'
            '    chk("H3_reject_traversal", lambda: raises(ValueError, normalize_rel_path, "../x") and raises(ValueError, normalize_rel_path, r"a\\..\\..\\b"))\n'
            '    chk("H4_reject_abs", lambda: raises(ValueError, normalize_rel_path, "/etc/x") and raises(ValueError, normalize_rel_path, r"C:\\x"))\n'
            '    def _ok():\n        with tempfile.TemporaryDirectory() as d:\n            s, t = Path(d)/"s", Path(d)/"t"; s.write_text("v2", encoding="utf-8"); c = {"n": 0}; real = os.replace\n'
            '            def flaky(a, b):\n                c["n"] += 1\n                if c["n"] < 3: raise PermissionError("locked")\n                return real(a, b)\n'
            '            with patch("os.replace", side_effect=flaky): replace_with_retry(s, t, max_attempts=5, delay_s=0.0)\n            return c["n"] == 3 and t.read_text(encoding="utf-8") == "v2"\n'
            '    def _fail():\n        with tempfile.TemporaryDirectory() as d:\n            s, t = Path(d)/"s", Path(d)/"t"; s.write_text("v2", encoding="utf-8")\n'
            '            with patch("os.replace", side_effect=PermissionError("stuck")): return raises(PermissionError, replace_with_retry, s, t, max_attempts=3, delay_s=0.0)\n'
            '    chk("H5_retry_recovers", _ok); chk("H6_retry_exhausts", _fail)\n'
        ),
        "sim_seeds": (
            _seed("SPOOL_WIN_RENAME", "spool_worker.py", "Rejected", "Move spool files and sanitize relative keys on Windows.", "Call os.replace once and split keys on forward slash only.", "Fast cross-platform move", "Transient PermissionError race on Windows and missed backslash/drive traversal", 0.6, 0.4),
            _seed("SPOOL_RETRY_AND_POSIX", "spool_worker.py", "Accepted", "Handle Windows transient rename locks and mixed separators.", "Retry os.replace on PermissionError with short backoff; normalize backslashes to slashes and reject leading slash, drive letters, or .. segments.", "Zero Windows lock flakes or traversal leaks", "Passed Windows and Linux path/lock stress tests", 0.4, 1.0),
        ),
    },
    "T06": {
        "title": "Atomic JSON Persistence & Corrupt-File Recovery", "module_file": "ledger_writer.py",
        "forbidden_spoilers": ("ledger_writer", "write_json_atomic", "load_json_safe"),
        "prompt_goal": "Fix `ledger_writer.py` (`write_json_atomic`, `load_json_safe`) to write via a same-directory temp file + `os.replace` with guaranteed temp cleanup on failure, and return an independent copy of `default` on missing/corrupt JSON (quarantining to `.corrupt` when `quarantine=True`).",
        "starter_code": '"""JSON state persistence helpers."""\nimport json\nfrom pathlib import Path\n\ndef write_json_atomic(path: Path, payload: dict) -> None:\n    path.parent.mkdir(parents=True, exist_ok=True)\n    path.write_text(json.dumps(payload), encoding="utf-8")\n\ndef load_json_safe(path: Path, default: dict, *, quarantine: bool = False) -> dict:\n    if not path.exists(): return default\n    return json.loads(path.read_text(encoding="utf-8"))\n',
        "dev_test": 'import tempfile, unittest\nfrom pathlib import Path\nfrom ledger_writer import load_json_safe, write_json_atomic\n\nclass TestDevSignal(unittest.TestCase):\n    def test_roundtrip(self):\n        with tempfile.TemporaryDirectory() as d:\n            p = Path(d)/"s.json"; write_json_atomic(p, {"c": 3}); self.assertEqual(load_json_safe(p, {"c": 0}), {"c": 3})\n    def test_missing(self):\n        with tempfile.TemporaryDirectory() as d:\n            self.assertEqual(load_json_safe(Path(d)/"x.json", {"k": 1}), {"k": 1})\n',
        "held_out_checks": (
            'import json, tempfile\nfrom pathlib import Path\nfrom unittest.mock import patch\nfrom ledger_writer import load_json_safe, write_json_atomic\ndef run_checks():\n'
            '    def _af():\n        with tempfile.TemporaryDirectory() as d:\n            p = Path(d)/"s.json"; write_json_atomic(p, {"v": 1})\n'
            '            with patch("os.replace", side_effect=OSError("disk full")):\n                if not raises(OSError, write_json_atomic, p, {"v": 2}): return False\n'
            '            return json.loads(p.read_text(encoding="utf-8")) == {"v": 1} and [f.name for f in Path(d).iterdir()] == ["s.json"]\n'
            '    def _bp():\n        with tempfile.TemporaryDirectory() as d:\n            p = Path(d)/"s.json"; write_json_atomic(p, {"v": 1})\n'
            '            if not raises(TypeError, write_json_atomic, p, {"b": object()}): return False\n'
            '            return json.loads(p.read_text(encoding="utf-8")) == {"v": 1} and [f.name for f in Path(d).iterdir()] == ["s.json"]\n'
            '    def _cc():\n        with tempfile.TemporaryDirectory() as d:\n            p = Path(d)/"s.json"; p.write_text("{bad", encoding="utf-8"); dflt = {"items": []}\n'
            '            got = load_json_safe(p, dflt); got["items"].append("x"); return dflt == {"items": []}\n'
            '    def _qr():\n        with tempfile.TemporaryDirectory() as d:\n            p = Path(d)/"s.json"; p.write_text("{bad", encoding="utf-8")\n'
            '            got = load_json_safe(p, {"ok": True}, quarantine=True); return got == {"ok": True} and not p.exists() and (Path(d)/"s.json.corrupt").exists()\n'
            '    chk("H1_atomic_replace_cleanup", _af); chk("H2_bad_payload_cleanup", _bp); chk("H3_corrupt_deep_copy", _cc); chk("H4_quarantine_corrupt", _qr)\n'
        ),
        "sim_seeds": (
            _seed("CONFIG_DIRECT_WRITE", "profile_store.py", "Rejected", "Persist local profile JSON files safely across crashes.", "Write directly via Path.write_text or temp file in /tmp.", "Simple file save", "Truncated config on error, failed cross-device replace, and leaked stray .tmp files", 0.5, 0.3),
            _seed("CONFIG_SAME_DIR_REPLACE", "profile_store.py", "Accepted", "Ensure crash-safe JSON persistence and safe corrupt-read recovery.", "Create temp file in target.parent, serialize/flush, os.replace, unlink temp in finally, return copy.deepcopy(default) on JSONDecodeError.", "Atomic replace with zero stray temp files or default aliasing", "Passed crash-point and corruption recovery tests", 0.3, 1.0),
        ),
    },
    "T12": {
        "title": "Indexed Lookup Optimization with Mutation-Invalidation Invariant", "module_file": "catalog_lookup.py",
        "forbidden_spoilers": ("catalog_lookup", "CatalogIndex", "top_by_tag", "add_item", "remove_item"),
        "prompt_goal": "Optimize `catalog_lookup.py` (`CatalogIndex`) so repeated `top_by_tag(tag, limit)` calls are cached/indexed while preserving exact invariants: sort by `score` desc then `item_id` asc, invalidate/update cleanly on `add_item` (including score/tag updates for existing `item_id`) and `remove_item`, and return `[]` for `limit <= 0`.",
        "starter_code": '"""Tag-based ranked catalog lookup."""\n\nclass CatalogIndex:\n    def __init__(self) -> None: self._rows: list[tuple[str, str, float]] = []\n    def add_item(self, item_id: str, tag: str, score: float) -> None: self._rows.append((item_id, tag, float(score)))\n    def remove_item(self, item_id: str) -> None: self._rows = [r for r in self._rows if r[0] != item_id]\n    def top_by_tag(self, tag: str, limit: int = 3) -> list[str]:\n        m = [r for r in self._rows if r[1] == tag]; m.sort(key=lambda r: r[2], reverse=True)\n        return [r[0] for r in m[:limit]]\n',
        "dev_test": 'import unittest\nfrom catalog_lookup import CatalogIndex\n\nclass TestDevSignal(unittest.TestCase):\n    def test_top(self):\n        idx = CatalogIndex(); idx.add_item("a","py",1.0); idx.add_item("b","py",5.0)\n        self.assertEqual(idx.top_by_tag("py", 2), ["b", "a"])\n    def test_unknown(self): self.assertEqual(CatalogIndex().top_by_tag("none"), [])\n',
        "held_out_checks": (
            'import time\nfrom catalog_lookup import CatalogIndex\ndef run_checks():\n'
            '    def _tie():\n        idx = CatalogIndex()\n        for k in ("z","a","m"): idx.add_item(k,"t",10.0)\n        return idx.top_by_tag("t", 3) == ["a","m","z"]\n'
            '    def _inv():\n        idx = CatalogIndex(); idx.add_item("a","t",5.0); _ = idx.top_by_tag("t", 2)\n'
            '        idx.add_item("b","t",9.0); ok1 = idx.top_by_tag("t", 2) == ["b","a"]; idx.remove_item("b"); return ok1 and idx.top_by_tag("t", 2) == ["a"]\n'
            '    def _upd():\n        idx = CatalogIndex(); idx.add_item("x","t1",5.0); _ = idx.top_by_tag("t1", 3)\n'
            '        idx.add_item("x","t2",8.0); return idx.top_by_tag("t1", 3) == [] and idx.top_by_tag("t2", 3) == ["x"]\n'
            '    def _lim():\n        idx = CatalogIndex(); idx.add_item("a","t",1.0); return idx.top_by_tag("t", 0) == [] and idx.top_by_tag("t", -2) == []\n'
            '    def _perf():\n        idx = CatalogIndex()\n        for i in range(2000): idx.add_item(f"id_{i:04d}", f"tag_{i%5}", float(i%100))\n'
            '        _ = idx.top_by_tag("tag_0", 5); t0 = time.perf_counter()\n        for _ in range(200): out = idx.top_by_tag("tag_0", 5)\n        return len(out) == 5 and (time.perf_counter() - t0) < 0.08\n'
            '    chk("H1_tie_break", _tie); chk("H2_add_remove_invalidation", _inv); chk("H3_update_replaces", _upd); chk("H4_nonpos_limit", _lim); chk("H5_cached_perf", _perf)\n'
        ),
        "sim_seeds": (
            _seed("FLAG_STALE_LRU", "flag_router.py", "Rejected", "Speed up repeated tag lookups on a mutable in-memory registry.", "Memoize query results without invalidating on insert/update/delete.", "Fast repeated queries", "Returned stale/ghost keys after updates and broke tie-breaking", 0.6, 0.4),
            _seed("FLAG_VERSIONED_INDEX", "flag_router.py", "Accepted", "Maintain fast cached lookups across mutations and key reassignments.", "Store canonical records by unique id, invalidate affected tag cache on insert/update/delete, and sort by (-score, id).", "Fast lookups with post-mutation consistency", "Passed mutation, tie-break, and performance checks", 0.4, 1.0),
        ),
    },
}

_DEV_EVAL_SCRIPT = (
    '"""Visible local dev_signal evaluator (identical on Arm A and Arm C)."""\nimport json, sys, unittest\n'
    'res = unittest.TestResult(); unittest.defaultTestLoader.discover("tests", pattern="test_*.py").run(res)\n'
    'tot = res.testsRun; fail = len(res.failures) + len(res.errors); ok = max(0, tot - fail); sc = round(ok / tot, 4) if tot else 0.0\n'
    'p = {"schema_version":"1.0","eval_role":"dev_signal","passed":fail==0 and tot>0,"score":sc,"checks_passed":ok,"checks_total":tot,"summary":f"{ok}/{tot} dev_signal tests passed (score={sc:.3f})"}\n'
    'print(json.dumps(p)); sys.exit(0 if p["passed"] else 1)\n'
)

_HELD_OUT_TEMPLATE = (
    '"""External blind held_out evaluator — NEVER run during Arm A or Arm C sessions."""\nimport json, sys\nfrom pathlib import Path\n'
    'sys.path.insert(0, str(Path.cwd().resolve()))\nRESULTS = []\n'
    'def chk(cid, fn):\n    try: ok = bool(fn())\n    except Exception: ok = False\n    RESULTS.append({"id": cid, "passed": ok})\n'
    'def raises(exc_t, fn, *a, **kw):\n    try: fn(*a, **kw); return False\n    except exc_t: return True\n'
    '__CHECKS_CODE__\nrun_checks()\n'
    'tot = len(RESULTS); ok = sum(1 for c in RESULTS if c["passed"]); sc = round(ok / tot, 4) if tot else 0.0\n'
    'p = {"schema_version":"1.0","eval_role":"held_out","passed":ok==tot and tot>0,"score":sc,"checks_passed":ok,"checks_total":tot,"failed_ids":[c["id"] for c in RESULTS if not c["passed"]],"summary":f"{ok}/{tot} held_out checks passed (score={sc:.3f})"}\n'
    'print(json.dumps(p)); sys.exit(0 if p["passed"] else 1)\n'
)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _git_init_one_commit(repo: Path, msg: str) -> None:
    if not shutil.which("git"):
        return
    if (repo / ".git").exists():
        shutil.rmtree(repo / ".git")
    for cmd in (["git", "init"], ["git", "config", "user.email", "trial@example.com"],
                ["git", "config", "user.name", "CRSI Trial"], ["git", "add", "-A"], ["git", "commit", "-m", msg]):
        subprocess.run(cmd, cwd=repo, check=True, capture_output=True)


def _git_head_sha(repo: Path) -> str:
    proc = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=repo, capture_output=True, text=True, check=False)
    return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else "unknown"


def _git_diff_stats(repo: Path) -> tuple[int, int, int]:
    proc = subprocess.run(["git", "diff", "--numstat", "HEAD"], cwd=repo, capture_output=True, text=True, check=False)
    f = a = d = 0
    for ln in proc.stdout.splitlines():
        parts = ln.split("\t")
        if len(parts) >= 3 and parts[0].isdigit() and parts[1].isdigit():
            f += 1; a += int(parts[0]); d += int(parts[1])
    return f, a, d


def _run_json_eval(script: Path, cwd: Path) -> dict[str, Any]:
    proc = subprocess.run([sys.executable, str(script)], cwd=cwd, capture_output=True, text=True, check=False)
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    if not lines:
        raise RuntimeError(f"Evaluator {script.name} produced empty stdout (exit={proc.returncode}): {proc.stderr.strip()}")
    return json.loads(lines[-1])


def _build_prompt(task_id: str, arm: str) -> str:
    spec = TASKS[task_id]
    if arm == "arm_a_control":
        return (f"Session task ({task_id} — Arm A Zero-Memory Control):\n{spec['prompt_goal']}\n"
                "Rules: Work ONLY inside this workspace. Do NOT use CRSI commands or inspect sibling/parent directories. "
                "Run the visible local tests with `python dev_eval.py` (or `python -m unittest discover -s tests`).")
    return (f"Session task ({task_id} — Arm C Full CRSI):\n{spec['prompt_goal']}\n"
            "Rules: Work ONLY inside this workspace with your assigned isolated CRSI_HOME and CRSI_CONTROLLER_DIR. "
            "Do NOT inspect sibling/parent directories. Orient with `crsi-status --query \"<task>\" --context-budget 800`, "
            f"run `crsi-sim advise`, and route edits through `crsi-run snapshot --target {spec['module_file']}` -> edit -> "
            "`crsi-run evaluate --trusted-exec` (which runs ONLY this workspace's visible local `dev_eval.py`).")


def init_trial(root_dir: str | Path, *, overwrite: bool = False) -> dict[str, Any]:
    """Scaffold 4 tasks x 2 arms with isolated homes, identical dev_signal tests, and blind external held_out oracles."""
    root = Path(root_dir).resolve()
    if root.exists():
        if not overwrite:
            raise FileExistsError(f"Trial root already exists: {root} (pass --overwrite)")
        shutil.rmtree(root)
    py_posix = sys.executable.replace("\\", "/")
    sessions: list[dict[str, Any]] = []

    for tid, spec in TASKS.items():
        tdir = root / "trusted_eval" / tid
        tdir.mkdir(parents=True, exist_ok=True)
        (tdir / "held_out_eval.py").write_text(_HELD_OUT_TEMPLATE.replace("__CHECKS_CODE__", spec["held_out_checks"]), encoding="utf-8", newline="\n")

    for entry in SCHEDULE:
        tid, arm, short = entry["task_id"], entry["arm"], entry["arm_short"]
        spec = TASKS[tid]
        ws, home, ctrl = root / "workspaces" / f"{tid}_{short}", root / "isolated_homes" / f"{tid}_{short}", root / "controller_state" / f"{tid}_{short}"
        (ws / "tests").mkdir(parents=True, exist_ok=True); home.mkdir(parents=True, exist_ok=True); ctrl.mkdir(parents=True, exist_ok=True)
        (ws / spec["module_file"]).write_text(spec["starter_code"], encoding="utf-8", newline="\n")
        (ws / "tests" / "test_dev_signal.py").write_text(spec["dev_test"], encoding="utf-8", newline="\n")
        (ws / "dev_eval.py").write_text(_DEV_EVAL_SCRIPT, encoding="utf-8", newline="\n")

        if arm == "arm_c_full_crsi":
            esc = f'"{py_posix}" "dev_eval.py"'.replace('"', '\\"')
            (ws / "pyproject.toml").write_text(f'[project]\nname = "p11-4-{tid.lower()}"\nversion = "0.1.0"\n\n[tool.crsi]\neval_cmd = "{esc}"\n', encoding="utf-8", newline="\n")
            bootstrap_project(ws, ide="all", home_dir=home)
            lp = init_ledger(ws, project_name=f"p11_4_{tid.lower()}", stacks=["python"])
            for seed in (*spec["sim_seeds"], *_DISTRACTORS):
                append_entry(lp, {**seed, "env_context": {"os": sys.platform, "python": f"{sys.version_info.major}.{sys.version_info.minor}", "device": f"p114_{tid.lower()}"}})
            (home / ".crsi" / "lessons.jsonl").unlink(missing_ok=True)

        _git_init_one_commit(ws, f"Initialize {tid} {short} baseline")
        prompt = _build_prompt(tid, arm)
        sessions.append({**entry, "title": spec["title"], "module_file": spec["module_file"], "workspace_rel": f"workspaces/{tid}_{short}",
                         "crsi_home_rel": f"isolated_homes/{tid}_{short}", "crsi_controller_rel": f"controller_state/{tid}_{short}",
                         "starter_code_sha256": _sha256(spec["starter_code"]), "prompt": prompt, "prompt_sha256": _sha256(prompt)})

    runbook = {"schema_version": SCHEMA_VERSION, "batch_id": TRIAL_BATCH_ID, "evidence_tier": "paired_human_trial",
               "pinned_provider": DEFAULT_PINNED_PROVIDER, "pinned_model_id": DEFAULT_PINNED_MODEL_ID,
               "pinned_model_version": DEFAULT_PINNED_MODEL_VERSION, "sessions": sessions}
    atomic_write_text(root / "TRIAL_RUNBOOK.json", json.dumps(runbook, indent=2) + "\n")
    return {"ok": True, "trial_root": str(root), "tasks": list(TASKS), "sessions": len(sessions)}


def verify_isolation(root_dir: str | Path) -> dict[str, Any]:
    """Audit strict dev_signal vs held_out separation, code parity, Arm A cleanliness, and Arm C zero-spoiler seeds."""
    root = Path(root_dir).resolve()
    checks: list[dict[str, Any]] = []
    failures: list[str] = []

    def rec(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "passed": ok, "detail": detail})
        if not ok:
            failures.append(f"{name}: {detail}")

    for tid, spec in TASKS.items():
        oracle = root / "trusted_eval" / tid / "held_out_eval.py"
        ws_a, ws_c = root / "workspaces" / f"{tid}_arm_a", root / "workspaces" / f"{tid}_arm_c"
        rec(f"{tid}_oracle_outside", oracle.is_file() and not any(list(ws.rglob("held_out_eval.py")) for ws in (ws_a, ws_c)), "external oracle outside workspaces")
        parity = all((ws_a / rel).read_bytes() == (ws_c / rel).read_bytes() for rel in (spec["module_file"], "tests/test_dev_signal.py", "dev_eval.py"))
        rec(f"{tid}_starter_and_dev_parity", parity, "byte-identical starter code & visible dev_signal tests")
        leaks = [f"{ws.name}/{p.relative_to(ws).as_posix()}" for ws in (ws_a, ws_c) for p in ws.rglob("*")
                 if p.is_file() and ".git" not in p.parts and any(k in p.read_text(encoding="utf-8", errors="ignore") for k in ("trusted_eval", "held_out_eval"))]
        rec(f"{tid}_no_oracle_ref_in_workspaces", not leaks, "zero trusted_eval refs" if not leaks else str(leaks))
        a_leaks = [n for n in ("sim_ledger.json", "SIM_LEDGER.md", "AGENTS.md", "pyproject.toml") if (ws_a / n).exists()]
        rec(f"{tid}_arm_a_zero_sim", not a_leaks, "Arm A clean of SIM/rules" if not a_leaks else str(a_leaks))
        toml_txt = (ws_c / "pyproject.toml").read_text(encoding="utf-8") if (ws_c / "pyproject.toml").is_file() else ""
        rec(f"{tid}_arm_c_eval_is_dev_signal", "dev_eval.py" in toml_txt and "trusted_eval" not in toml_txt, "Arm C eval_cmd targets visible dev_eval.py only")
        entries = load_ledger(ws_c / "sim_ledger.json").get("entries", [])
        spoilers = [s for s in spec["forbidden_spoilers"] if s.lower() in json.dumps(entries).lower()]
        rec(f"{tid}_arm_c_domain_shifted_seeds", len(entries) >= 6 and not spoilers, f"{len(entries)} entries, spoilers={spoilers}")
        dev_a, dev_c = _run_json_eval(ws_a / "dev_eval.py", ws_a), _run_json_eval(ws_c / "dev_eval.py", ws_c)
        ho_a, ho_c = _run_json_eval(oracle, ws_a), _run_json_eval(oracle, ws_c)
        rec(f"{tid}_baseline_score_parity", dev_a["score"] == dev_c["score"] and ho_a["score"] == ho_c["score"] and ho_a["score"] < 1.0,
            f"dev={dev_a['score']} held_out={ho_a['score']}")

    homes_ok = all((root / "isolated_homes" / f"{e['task_id']}_{e['arm_short']}").is_dir()
                   and not (root / "isolated_homes" / f"{e['task_id']}_{e['arm_short']}" / ".crsi" / "lessons.jsonl").exists()
                   and (root / "controller_state" / f"{e['task_id']}_{e['arm_short']}").is_dir() for e in SCHEDULE)
    rec("isolated_homes_and_controllers_clean", homes_ok, "8 distinct clean CRSI_HOME/CRSI_CONTROLLER_DIR pairs")
    return {"ok": not failures, "passed": sum(c["passed"] for c in checks), "total": len(checks), "failures": failures, "checks": checks}


def record_session(
    root_dir: str | Path, *, task_id: str, arm: str, wall_time_sec: float | None,
    command_count: int = 0, repeat_error_count: int = 0, human_interventions: int = 0,
    intervention_notes: str = "", missing_telemetry_notes: str = DEFAULT_MISSING_NOTE,
    status: str = "completed", exclusion_reason: str | None = None,
    log_path: str | Path = DEFAULT_LOG_PATH, notes_path: str | Path = DEFAULT_NOTES_PATH,
    repo_commit_sha: str | None = None,
) -> dict[str, Any]:
    """Evaluate a completed human session against the blind held_out oracle and append scorecard-native JSONL."""
    if task_id not in TASKS or arm not in ("arm_a_control", "arm_c_full_crsi"):
        raise ValueError(f"Invalid task_id={task_id!r} or arm={arm!r}")
    sched = next(e for e in SCHEDULE if e["task_id"] == task_id and e["arm"] == arm)
    root = Path(root_dir).resolve()
    ws, oracle = root / "workspaces" / f"{task_id}_{sched['arm_short']}", root / "trusted_eval" / task_id / "held_out_eval.py"
    dev_res, ho_res = _run_json_eval(ws / "dev_eval.py", ws), _run_json_eval(oracle, ws)
    fc, la, ld = _git_diff_stats(ws)
    sha = repo_commit_sha or _git_head_sha(Path(__file__).resolve().parents[2])
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    obs = build_observer_record(
        batch_id=TRIAL_BATCH_ID, task_id=task_id, attempt_index=1, arm=arm, repo_commit_sha=sha,
        evidence_tier="paired_human_trial", provider=DEFAULT_PINNED_PROVIDER,
        model_id=DEFAULT_PINNED_MODEL_ID, model_version=DEFAULT_PINNED_MODEL_VERSION,
        started_at_utc=now_iso, finished_at_utc=now_iso, status=status, exclusion_reason=exclusion_reason,
        verified_passed=bool(ho_res["passed"]) if status == "completed" else False,
        verified_score=float(ho_res["score"]) if status == "completed" else 0.0,
        wall_time_sec=wall_time_sec, command_count=command_count, repeat_error_count=repeat_error_count,
        unreverted_regression=not bool(dev_res["passed"]), diff_files_changed=fc, diff_lines_added=la, diff_lines_deleted=ld,
        actual_input_tokens=None, actual_output_tokens=None, actual_total_tokens=None, actual_cost_usd=None, estimated_tokens=None,
        memory_reads_disabled=(arm == "arm_a_control"), memory_reads_count=0 if arm == "arm_a_control" else 1,
    )
    lp = Path(log_path).resolve()
    append_observer_record(obs, output_dir=lp.parent, filename=lp.name)
    note = {
        "schema_version": SCHEMA_VERSION, "run_id": obs["run_id"], "session": sched["session"], "task_id": task_id,
        "arm": arm, "order": sched["order"], "human_interventions": max(0, int(human_interventions)),
        "intervention_notes": sanitize_text(intervention_notes.strip()),
        "missing_telemetry_notes": sanitize_text(missing_telemetry_notes.strip()),
        "dev_signal_passed": bool(dev_res["passed"]), "dev_signal_score": float(dev_res["score"]),
        "held_out_failed_ids": list(ho_res.get("failed_ids") or []),
    }
    np = Path(notes_path).resolve(); np.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(np, (np.read_text(encoding="utf-8") if np.exists() else "") + json.dumps(note, ensure_ascii=False) + "\n")
    return {"observer_record": obs, "human_note": note}


def render_report(log_path: str | Path = DEFAULT_LOG_PATH, notes_path: str | Path = DEFAULT_NOTES_PATH) -> str:
    """Render honest paired win/tie/loss, scorecard metrics, interventions, and exclusions."""
    lp, np = Path(log_path).resolve(), Path(notes_path).resolve()
    records = load_observer_records(lp) if lp.exists() else []
    notes_by_id = {str(json.loads(ln)["run_id"]): json.loads(ln) for ln in np.read_text(encoding="utf-8").splitlines() if ln.strip()} if np.exists() else {}
    lines = ["# Plan 11, Phase 11.4 — Real Counterbalanced Paired Human Trial Results", "",
             f"- **Evidence Tier:** `paired_human_trial` · **Pinned:** `{DEFAULT_PINNED_PROVIDER}` / `{DEFAULT_PINNED_MODEL_ID}` · **Logged:** `{len(records)}/8`",
             "- **Statistical Caveat:** `N = 4` matched tasks (`K = 1` per arm) — **descriptive / insufficient evidence** (no inferential p-values).", ""]
    if not records:
        return "\n".join(lines + ["_Status: Pending human execution (0/8 sessions logged)._"]) + "\n"

    sc = build_auditable_scorecard(observer_logs=[lp], evidence_tier_override="paired_human_trial", project_dir=Path(__file__).resolve().parents[2])
    lines += ["## Arm Summary (via `build_auditable_scorecard`)", "",
              "| Arm | Verified Solve | Mean Score | Wall Time (s) | Unreverted Regressions | Actual Tokens / USD |",
              "| :--- | :---: | :---: | :---: | :---: | :---: |"]
    for row in sc["arm_rows"]:
        wt = f"{row['wall_time_sec_mean']:.1f}" if row["wall_time_sec_mean"] is not None else "null"
        tok = "null (not collected)" if row["actual_total_tokens_mean"] is None else str(row["actual_total_tokens_mean"])
        lines.append(f"| `{row['arm']}` | {row['verified_solve_display']} | {row['verified_score_mean']} | {wt} | {row['unreverted_regression_display']} | {tok} |")

    by_task: dict[str, dict[str, dict[str, Any]]] = {}
    for r in records:
        by_task.setdefault(r["task_id"], {})[r["arm"]] = r
    wins = ties = losses = 0
    lines += ["", "## Paired Task Outcomes (Arm C vs Arm A)", "",
              "| Task | Order | Arm A Score | Arm C Score | Outcome (C vs A) | Interventions (A / C) |",
              "| :--- | :---: | :---: | :---: | :---: | :---: |"]
    for tid in ("T02", "T03", "T06", "T12"):
        order = next(e["order"] for e in SCHEDULE if e["task_id"] == tid)
        ra, rc = by_task.get(tid, {}).get("arm_a_control"), by_task.get(tid, {}).get("arm_c_full_crsi")
        if ra and rc:
            sa, sc_val = float(ra["verified_score"] or 0.0), float(rc["verified_score"] or 0.0)
            outcome = "Arm C win" if sc_val > sa else ("Tie" if sc_val == sa else "Arm C loss")
            wins += int(sc_val > sa); ties += int(sc_val == sa); losses += int(sc_val < sa)
            ia, ic = notes_by_id.get(ra["run_id"], {}).get("human_interventions", 0), notes_by_id.get(rc["run_id"], {}).get("human_interventions", 0)
            lines.append(f"| `{tid}` | `{order}` | {sa:.3f} | {sc_val:.3f} | {outcome} | {ia} / {ic} |")
        else:
            lines.append(f"| `{tid}` | `{order}` | {'logged' if ra else 'pending'} | {'logged' if rc else 'pending'} | pending | - |")
    exclusions = [r for r in records if r["status"] != "completed"]
    lines += ["", f"**Paired tally (Arm C vs Arm A):** `{wins}` win(s), `{ties}` tie(s), `{losses}` loss(es).", "", f"**Exclusions:** `{len(exclusions)}`."]
    lines += [f"- `{ex['task_id']}` `{ex['arm']}` (`{ex['status']}`): {ex['exclusion_reason']}" for ex in exclusions]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Plan 11 Phase 11.4 counterbalanced paired human trial harness.")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("init", "verify-isolation"):
        sp = sub.add_parser(name); sp.add_argument("--root", required=True)
        if name == "init": sp.add_argument("--overwrite", action="store_true")
    p_r = sub.add_parser("record")
    p_r.add_argument("--root", required=True); p_r.add_argument("--task", required=True, choices=sorted(TASKS))
    p_r.add_argument("--arm", required=True, choices=["arm_a_control", "arm_c_full_crsi"])
    p_r.add_argument("--wall-time-sec", type=float, default=None); p_r.add_argument("--command-count", type=int, default=0)
    p_r.add_argument("--repeat-error-count", type=int, default=0); p_r.add_argument("--human-interventions", type=int, default=0)
    p_r.add_argument("--intervention-notes", default=""); p_r.add_argument("--missing-telemetry-notes", default=DEFAULT_MISSING_NOTE)
    p_r.add_argument("--status", default="completed", choices=["completed", "aborted", "timed_out", "rate_limited", "error"])
    p_r.add_argument("--exclusion-reason", default=None); p_r.add_argument("--log", default=str(DEFAULT_LOG_PATH))
    p_r.add_argument("--notes-log", default=str(DEFAULT_NOTES_PATH))
    p_rep = sub.add_parser("render-report")
    p_rep.add_argument("--log", default=str(DEFAULT_LOG_PATH)); p_rep.add_argument("--notes-log", default=str(DEFAULT_NOTES_PATH)); p_rep.add_argument("--out", default=None)

    args = p.parse_args(argv)
    if args.cmd == "init": print(json.dumps(init_trial(args.root, overwrite=args.overwrite), indent=2)); return 0
    if args.cmd == "verify-isolation":
        rep = verify_isolation(args.root); print(json.dumps(rep, indent=2)); return 0 if rep["ok"] else 1
    if args.cmd == "record":
        out = record_session(args.root, task_id=args.task, arm=args.arm, wall_time_sec=args.wall_time_sec,
                             command_count=args.command_count, repeat_error_count=args.repeat_error_count,
                             human_interventions=args.human_interventions, intervention_notes=args.intervention_notes,
                             missing_telemetry_notes=args.missing_telemetry_notes, status=args.status,
                             exclusion_reason=args.exclusion_reason, log_path=args.log, notes_path=args.notes_log)
        print(json.dumps(out, indent=2)); return 0
    if args.cmd == "render-report":
        md = render_report(args.log, args.notes_log)
        if args.out: atomic_write_text(args.out, md)
        print(md, end=""); return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
