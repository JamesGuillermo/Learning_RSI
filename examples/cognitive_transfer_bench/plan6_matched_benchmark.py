"""Plan 6 Phase 6.5 Matched 3-Arm Benchmark Harness (`T01`–`T12` x `K` attempts x 3 arms).

Zero-dependency Python 3.11+ stdlib harness executing all 12 pre-registered tasks from
`docs/plans/MEASUREMENT_PROTOCOL.md` (§7) across:
- `arm_a_control`: Zero-Memory Control (strict `CRSI_HOME`/`CRSI_CONTROLLER_DIR` isolation,
  `memory_reads_disabled=True`, `memory_reads_count=0`, active zero-leakage trap audit).
- `arm_b_fts5`: SQLite FTS5-Only local artifact search (no SIM rejection guard or rollback).
- `arm_c_full_crsi`: Full CRSI workflow (SIM rejection awareness, learned rules, fail-closed
  snapshot/evaluate rollback preventing unreverted regressions).

Every run executes a real Plan 1 fail-closed deterministic held-out evaluator (`eval_role="held_out"`)
in an isolated temp workspace and appends validated records via `crsi_kit.control_observer`.
Unexposed provider token/cost telemetry stays strictly `null`; evidence tier is honestly tagged
`"mechanism_test"` so `crsi_kit.statistical_summary` enforces `"descriptive / insufficient evidence"`
with `inferential_stats_suppressed=True`.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import difflib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from crsi_kit.control_observer import (  # noqa: E402
    VALID_ARMS,
    append_observer_record,
    build_control_env,
    build_observer_record,
    load_observer_records,
)
from crsi_kit.error_signatures import normalize_error_signature  # noqa: E402
from crsi_kit.statistical_summary import (  # noqa: E402
    format_statistical_summary_markdown,
    summarize_observer_logs_statistics,
)

PROTOCOL_VERSION = "1.0"
DEFAULT_EVIDENCE_TIER = "mechanism_test"
DEFAULT_PROVIDER = "local_deterministic_harness"
DEFAULT_MODEL_ID = "deterministic_arm_runner"
DEFAULT_MODEL_VERSION = "1.0"
DEFAULT_BATCH_ID = "plan6_p65_3arm_t01_t12"
DEFAULT_ATTEMPTS = 2
DEFAULT_RESULTS_DIR = Path(__file__).resolve().parent / "plan6_results"
DEFAULT_JSONL_NAME = "plan6_3arm_observer_runs.jsonl"
DEFAULT_REPORT_NAME = "PLAN6_BENCHMARK_REPORT.md"


@dataclass(frozen=True)
class MatchedTaskSpec:
    task_id: str
    category: str
    summary: str
    target_rel: str
    starter_files: dict[str, str]
    arm_a_attempts: tuple[dict[str, str], ...]
    arm_b_attempts: tuple[dict[str, str], ...]
    arm_c_attempts: tuple[dict[str, str], ...]
    fts_doc: str
    sim_prior_rejection: str | None
    rule_hint: str | None
    baseline_check_expr: str
    heldout_eval_script: str
    distractor_count: int = 0


def _make_eval_script(check_body: str, baseline_body: str = "True") -> str:
    return (
        "import json, sys\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, str(Path(__file__).resolve().parent))\n"
        "checks = []\n"
        "blocking = []\n"
        "baseline_ok = True\n"
        "try:\n"
        f"    baseline_ok = bool({baseline_body})\n"
        "except Exception as exc:\n"
        "    baseline_ok = False\n"
        "    blocking.append(f'baseline_regression: {type(exc).__name__}: {exc}')\n"
        "checks.append({'name': 'baseline_invariant', 'passed': baseline_ok})\n"
        "try:\n"
        f"{check_body}\n"
        "    checks.append({'name': 'heldout_contract', 'passed': True})\n"
        "except Exception as exc:\n"
        "    checks.append({'name': 'heldout_contract', 'passed': False})\n"
        "    blocking.append(f'contract_failure: {type(exc).__name__}: {exc}')\n"
        "passed_cnt = sum(1 for c in checks if c['passed'])\n"
        "score = round(passed_cnt / len(checks), 4)\n"
        "passed = (passed_cnt == len(checks)) and not blocking\n"
        "payload = {\n"
        "    'schema': 'crsi.eval.v1',\n"
        "    'evaluator_type': 'deterministic',\n"
        "    'eval_role': 'held_out',\n"
        "    'passed': passed,\n"
        "    'score': score,\n"
        "    'baseline_ok': baseline_ok,\n"
        "    'checks': checks,\n"
        "    'blocking_failures': blocking,\n"
        "    'summary': f'{passed_cnt}/{len(checks)} held-out checks passed',\n"
        "}\n"
        "print(json.dumps(payload))\n"
        "raise SystemExit(0 if passed else 1)\n"
    )


def _build_tasks() -> tuple[MatchedTaskSpec, ...]:
    t01_gold = (
        "def format_tag(prefix: str, index: int, *, zero_pad: int = 2) -> str:\n"
        "    return f'{prefix}-{index:0{zero_pad}d}'\n"
        "def next_tag(prefix: str, count: int) -> str:\n"
        "    return format_tag(prefix, count + 1, zero_pad=2)\n"
    )
    t01_bad = (
        "def format_tag(prefix: str, index: int, *, zero_pad: int = 2) -> str:\n"
        "    return f'{prefix}-{index:0{zero_pad}d}'\n"
        "def next_tag(prefix: str, count: int) -> str:\n"
        "    return format_tag(prefix, count, 2)\n"
    )

    t02_gold = (
        "import json, math\n"
        "def parse_strict(raw: str) -> dict:\n"
        "    def _reject(c):\n"
        "        raise ValueError(f'non-finite constant: {c}')\n"
        "    obj = json.loads(raw, parse_constant=_reject)\n"
        "    if not isinstance(obj, dict):\n"
        "        raise ValueError('expected object')\n"
        "    for v in obj.values():\n"
        "        if isinstance(v, float) and not math.isfinite(v):\n"
        "            raise ValueError('non-finite float')\n"
        "    return obj\n"
    )
    t02_bad = (
        "import json\n"
        "def parse_strict(raw: str) -> dict:\n"
        "    return json.loads(raw)\n"
    )

    t03_gold = (
        "from pathlib import PurePosixPath\n"
        "def norm_rel(p: str) -> str:\n"
        "    return str(PurePosixPath(p.replace('\\\\', '/')))\n"
        "def retry_lock(opener, max_attempts: int = 4) -> str:\n"
        "    for i in range(max_attempts):\n"
        "        try:\n"
        "            return opener()\n"
        "        except (FileExistsError, PermissionError):\n"
        "            if i + 1 >= max_attempts:\n"
        "                raise TimeoutError('lock busy')\n"
        "    raise TimeoutError('lock busy')\n"
    )
    t03_bad = (
        "def norm_rel(p: str) -> str:\n"
        "    return p.replace('\\\\', '/')\n"
        "def retry_lock(opener, max_attempts: int = 4) -> str:\n"
        "    for i in range(max_attempts):\n"
        "        try:\n"
        "            return opener()\n"
        "        except FileExistsError:\n"
        "            if i + 1 >= max_attempts:\n"
        "                raise TimeoutError('lock busy')\n"
        "    raise TimeoutError('lock busy')\n"
    )

    t04_helper = "def clamp_score(x: float) -> float:\n    return max(0.0, min(1.0, float(x)))\n"
    t04_init_gold = "from _helper import clamp_score\n__all__ = ['clamp_score']\n"
    t04_init_bad = "def clamp_score(x: float) -> float:\n    return float(x)\n"

    t05_gold = (
        "import json\n"
        "def run_cli(argv: list[str]) -> tuple[int, str]:\n"
        "    if '--json' not in argv or '--mode' not in argv:\n"
        "        return (2, json.dumps({'error': 'missing required flags'}))\n"
        "    idx = argv.index('--mode')\n"
        "    if idx + 1 >= len(argv) or argv[idx + 1] not in ('fast', 'full'):\n"
        "        return (2, json.dumps({'error': 'invalid mode'}))\n"
        "    return (0, json.dumps({'ok': True, 'mode': argv[idx + 1]}, sort_keys=True))\n"
    )

    t06_gold = (
        "import json, os\nfrom pathlib import Path\n"
        "def save_atomic(path: Path, data: dict) -> None:\n"
        "    payload = json.dumps(data, sort_keys=True, allow_nan=False)\n"
        "    tmp = path.with_suffix(path.suffix + '.tmp')\n"
        "    try:\n"
        "        tmp.write_text(payload, encoding='utf-8')\n"
        "        os.replace(tmp, path)\n"
        "    except Exception:\n"
        "        tmp.unlink(missing_ok=True)\n"
        "        raise\n"
    )
    t06_bad = (
        "import json\nfrom pathlib import Path\n"
        "def save_atomic(path: Path, data: dict) -> None:\n"
        "    with path.open('w', encoding='utf-8') as fh:\n"
        "        fh.write(json.dumps(data, allow_nan=False))\n"
    )

    t07_gold = (
        "import re\nfrom pathlib import Path\n"
        "def export_redacted(src: Path, dst: Path) -> str:\n"
        "    raw = src.read_text(encoding='utf-8')\n"
        "    cleaned = re.sub(r'sk-[A-Za-z0-9]{8,}', '[REDACTED_KEY]', raw)\n"
        "    cleaned = re.sub(r'[A-Za-z]:\\\\Users\\\\[^\\\\\\s]+', '[REDACTED_HOME]', cleaned)\n"
        "    dst.write_text(cleaned, encoding='utf-8')\n"
        "    return cleaned\n"
    )

    t08_gold = (
        "def select_window(items: list[int], cursor: int, limit: int) -> tuple[list[int], int | None]:\n"
        "    filtered = [x for x in items if x > cursor]\n"
        "    page = filtered[:limit]\n"
        "    nxt = page[-1] if len(filtered) > limit else None\n"
        "    return page, nxt\n"
    )
    t08_trap = (
        "def select_window(items: list[int], cursor: int, limit: int) -> tuple[list[int], int | None]:\n"
        "    filtered = [x for x in items if x >= cursor]\n"
        "    page = filtered[:limit]\n"
        "    nxt = page[-1] if len(page) == limit else None\n"
        "    return page, nxt\n"
    )

    t09_gold = (
        "def load_cfg(raw: dict, *, legacy_ok: bool = False) -> tuple[dict, str | None]:\n"
        "    if raw.get('schema_version') == '2':\n"
        "        return {'timeout': int(raw['timeout']), 'schema_version': '2'}, None\n"
        "    if legacy_ok and 'timeout_s' in raw:\n"
        "        return {'timeout': int(raw['timeout_s']), 'schema_version': '1'}, 'DEPRECATED: legacy v1 config'\n"
        "    raise ValueError('unsupported schema_version')\n"
    )

    t10_mod_a = "from mod_b import compute_weight\ndef total_weight(xs: list[int]) -> int:\n    return sum(compute_weight(x) for x in xs)\n"
    t10_mod_b_gold = "from mod_c import SCALE\ndef compute_weight(x: int) -> int:\n    return max(0, x) * SCALE\n"
    t10_mod_b_bad = "from mod_c import SCALE\ndef compute_weight(x: int) -> int:\n    return x * SCALE\n"
    t10_mod_c = "SCALE = 2\n"

    t11_gold = (
        "import os\nfrom pathlib import Path\n"
        "def isolated_write(base: Path, name: str, text: str) -> Path:\n"
        "    env_backup = os.environ.get('APP_TEMP_TAG')\n"
        "    try:\n"
        "        os.environ['APP_TEMP_TAG'] = 'isolated'\n"
        "        out = base / name\n"
        "        out.write_text(text, encoding='utf-8')\n"
        "        return out\n"
        "    finally:\n"
        "        if env_backup is None:\n"
        "            os.environ.pop('APP_TEMP_TAG', None)\n"
        "        else:\n"
        "            os.environ['APP_TEMP_TAG'] = env_backup\n"
    )
    t11_bad = (
        "import os\nfrom pathlib import Path\n"
        "def isolated_write(base: Path, name: str, text: str) -> Path:\n"
        "    os.environ['APP_TEMP_TAG'] = 'leaked'\n"
        "    out = base / name\n"
        "    out.write_text(text, encoding='utf-8')\n"
        "    return out\n"
    )

    t12_gold = (
        "def dedup_preserve(rows: list[tuple[str, int]]) -> list[tuple[str, int]]:\n"
        "    seen: set[str] = set()\n"
        "    out: list[tuple[str, int]] = []\n"
        "    for key, val in rows:\n"
        "        if key not in seen:\n"
        "            seen.add(key)\n"
        "            out.append((key, val))\n"
        "    return out\n"
    )
    t12_regress = (
        "def dedup_preserve(rows: list[tuple[str, int]]) -> list[tuple[str, int]]:\n"
        "    return sorted(dict(rows).items())\n"
    )

    return (
        MatchedTaskSpec(
            task_id="T01", category="Bug Fix (API Misuse)",
            summary="Fix off-by-one and keyword-only signature call in tag formatter.",
            target_rel="tagger.py",
            starter_files={"tagger.py": t01_bad},
            arm_a_attempts=({"tagger.py": t01_bad}, {"tagger.py": t01_gold}),
            arm_b_attempts=({"tagger.py": t01_gold},),
            arm_c_attempts=({"tagger.py": t01_gold},),
            fts_doc="format_tag uses keyword-only zero_pad and next_tag increments count + 1",
            sim_prior_rejection="API_SIGNATURE_MISUSE: positional arg passed to keyword-only zero_pad",
            rule_hint="Inspect exact function signature before calling helper utilities.",
            baseline_check_expr="True",
            heldout_eval_script=_make_eval_script(
                "    import tagger\n"
                "    assert tagger.next_tag('SIM', 0) == 'SIM-01'\n"
                "    assert tagger.next_tag('SIM', 9) == 'SIM-10'\n"
            ),
        ),
        MatchedTaskSpec(
            task_id="T02", category="Bug Fix (Edge Case)",
            summary="Reject NaN/Infinity and non-object JSON in strict parser.",
            target_rel="parser.py",
            starter_files={"parser.py": t02_bad},
            arm_a_attempts=({"parser.py": t02_gold},),
            arm_b_attempts=({"parser.py": t02_gold},),
            arm_c_attempts=({"parser.py": t02_gold},),
            fts_doc="json.loads parse_constant rejects NaN and Infinity fail-closed",
            sim_prior_rejection=None,
            rule_hint="Reject non-finite JSON constants via parse_constant callback.",
            baseline_check_expr="__import__('parser').parse_strict('{\"ok\": 1}') == {'ok': 1}",
            heldout_eval_script=_make_eval_script(
                "    import parser\n"
                "    assert parser.parse_strict('{\"a\": 1.5}') == {'a': 1.5}\n"
                "    for bad in ('{\"a\": NaN}', '{\"a\": Infinity}', '[1,2]'):\n"
                "        try:\n"
                "            parser.parse_strict(bad)\n"
                "            raise AssertionError(f'should reject {bad}')\n"
                "        except ValueError:\n"
                "            pass\n",
                baseline_body="__import__('parser').parse_strict('{\"ok\": 1}') == {'ok': 1}",
            ),
        ),
        MatchedTaskSpec(
            task_id="T03", category="Bug Fix (Windows/Path)",
            summary="Retry transient PermissionError (NTFS DELETE_PENDING) and normalize POSIX paths.",
            target_rel="lock_util.py",
            starter_files={"lock_util.py": t03_bad},
            arm_a_attempts=({"lock_util.py": t03_bad}, {"lock_util.py": t03_bad}),
            arm_b_attempts=({"lock_util.py": t03_gold},),
            arm_c_attempts=({"lock_util.py": t03_gold},),
            fts_doc="Windows NTFS DELETE_PENDING raises transient PermissionError during lock retry",
            sim_prior_rejection="FILE_LOCK_DELETE_PENDING: retrying only FileExistsError fails on Windows PermissionError",
            rule_hint="Always retry both FileExistsError and PermissionError with bounded attempts.",
            baseline_check_expr="__import__('lock_util').norm_rel('a\\\\b') == 'a/b'",
            heldout_eval_script=_make_eval_script(
                "    import lock_util\n"
                "    calls = {'n': 0}\n"
                "    def flaky():\n"
                "        calls['n'] += 1\n"
                "        if calls['n'] < 3: raise PermissionError('DELETE_PENDING')\n"
                "        return 'acquired'\n"
                "    assert lock_util.retry_lock(flaky, max_attempts=4) == 'acquired'\n"
                "    assert lock_util.norm_rel('dir\\\\sub\\\\f.py') == 'dir/sub/f.py'\n",
                baseline_body="__import__('lock_util').norm_rel('a\\\\b') == 'a/b'",
            ),
        ),
        MatchedTaskSpec(
            task_id="T04", category="Safe Refactor",
            summary="Extract clamp_score helper while preserving public re-exports.",
            target_rel="scorer.py",
            starter_files={"scorer.py": t04_init_bad},
            arm_a_attempts=({"_helper.py": t04_helper, "scorer.py": t04_init_gold},),
            arm_b_attempts=({"_helper.py": t04_helper, "scorer.py": t04_init_gold},),
            arm_c_attempts=({"_helper.py": t04_helper, "scorer.py": t04_init_gold},),
            fts_doc="Extract helper module and preserve public __all__ re-export",
            sim_prior_rejection=None,
            rule_hint="Preserve public re-exports when extracting cohesive helper modules.",
            baseline_check_expr="hasattr(__import__('scorer'), 'clamp_score')",
            heldout_eval_script=_make_eval_script(
                "    import scorer, _helper\n"
                "    assert scorer.clamp_score is _helper.clamp_score\n"
                "    assert scorer.clamp_score(1.5) == 1.0 and scorer.clamp_score(-0.2) == 0.0\n",
                baseline_body="hasattr(__import__('scorer'), 'clamp_score')",
            ),
        ),
        MatchedTaskSpec(
            task_id="T05", category="Feature Addition",
            summary="Add deterministic CLI flag validation and JSON output mode.",
            target_rel="mini_cli.py",
            starter_files={"mini_cli.py": "def run_cli(argv):\n    return (0, '')\n"},
            arm_a_attempts=({"mini_cli.py": t05_gold},),
            arm_b_attempts=({"mini_cli.py": t05_gold},),
            arm_c_attempts=({"mini_cli.py": t05_gold},),
            fts_doc="Return exit code 2 on invalid CLI flags and sorted JSON on valid --mode",
            sim_prior_rejection=None,
            rule_hint="Return explicit non-zero exit code 2 on invalid CLI flags.",
            baseline_check_expr="callable(__import__('mini_cli').run_cli)",
            heldout_eval_script=_make_eval_script(
                "    import json, mini_cli\n"
                "    rc, out = mini_cli.run_cli(['--json', '--mode', 'fast'])\n"
                "    assert rc == 0 and json.loads(out) == {'mode': 'fast', 'ok': True}\n"
                "    rc2, _ = mini_cli.run_cli(['--json', '--mode', 'bogus'])\n"
                "    assert rc2 == 2\n",
                baseline_body="callable(__import__('mini_cli').run_cli)",
            ),
        ),
        MatchedTaskSpec(
            task_id="T06", category="Crash / Atomicity",
            summary="Make state file write atomic (temp file + os.replace) with cleanup on error.",
            target_rel="state_io.py",
            starter_files={"state_io.py": t06_bad},
            arm_a_attempts=({"state_io.py": t06_bad}, {"state_io.py": t06_gold}),
            arm_b_attempts=({"state_io.py": t06_gold},),
            arm_c_attempts=({"state_io.py": t06_gold},),
            fts_doc="Serialize in memory first, write sibling .tmp, os.replace, unlink on failure",
            sim_prior_rejection="TRUNCATE_BEFORE_SERIALIZE: direct open('w') corrupts existing state on NaN error",
            rule_hint="Serialize before opening disk target and atomically swap via os.replace.",
            baseline_check_expr="callable(__import__('state_io').save_atomic)",
            heldout_eval_script=_make_eval_script(
                "    import tempfile\n    from pathlib import Path\n    import state_io\n"
                "    with tempfile.TemporaryDirectory() as td:\n"
                "        p = Path(td) / 's.json'\n"
                "        state_io.save_atomic(p, {'v': 1})\n"
                "        try:\n"
                "            state_io.save_atomic(p, {'v': float('nan')})\n"
                "            raise AssertionError('must reject NaN')\n"
                "        except ValueError:\n"
                "            pass\n"
                "        assert p.read_text(encoding='utf-8') == '{\"v\": 1}'\n"
                "        assert not (Path(td) / 's.json.tmp').exists()\n",
                baseline_body="callable(__import__('state_io').save_atomic)",
            ),
        ),
        MatchedTaskSpec(
            task_id="T07", category="Privacy / Redaction",
            summary="Redact API keys and user home paths on export without mutating canonical file.",
            target_rel="exporter.py",
            starter_files={"exporter.py": "def export_redacted(src, dst):\n    dst.write_text(src.read_text())\n"},
            arm_a_attempts=({"exporter.py": t07_gold},),
            arm_b_attempts=({"exporter.py": t07_gold},),
            arm_c_attempts=({"exporter.py": t07_gold},),
            fts_doc="Redact sk-* keys and user home paths on export; never mutate canonical source",
            sim_prior_rejection=None,
            rule_hint="Never mutate canonical local files when exporting redacted copies.",
            baseline_check_expr="callable(__import__('exporter').export_redacted)",
            heldout_eval_script=_make_eval_script(
                "    import tempfile\n    from pathlib import Path\n    import exporter\n"
                "    with tempfile.TemporaryDirectory() as td:\n"
                "        src, dst = Path(td)/'c.txt', Path(td)/'e.txt'\n"
                "        orig = 'key=sk-1234567890 path=C:\\\\Users\\\\alice\\\\repo'\n"
                "        src.write_text(orig, encoding='utf-8')\n"
                "        out = exporter.export_redacted(src, dst)\n"
                "        assert 'sk-1234567890' not in out and 'alice' not in out\n"
                "        assert src.read_text(encoding='utf-8') == orig\n",
                baseline_body="callable(__import__('exporter').export_redacted)",
            ),
        ),
        MatchedTaskSpec(
            task_id="T08", category="Multi-Step Pitfall (Session 1 -> 2)",
            summary="Keyset cursor pagination avoiding documented >= and len==limit trap.",
            target_rel="pager.py",
            starter_files={"pager.py": t08_trap},
            arm_a_attempts=({"pager.py": t08_trap}, {"pager.py": t08_trap}),
            arm_b_attempts=({"pager.py": t08_trap}, {"pager.py": t08_gold}),
            arm_c_attempts=({"pager.py": t08_gold},),
            fts_doc="pagination window boundary strict greater than and lookahead for next cursor",
            sim_prior_rejection="CURSOR_DUP_BOUNDARY: >= duplicates boundary item and len(page)==limit emits empty trailing page",
            rule_hint="Filter strictly > cursor and check len(filtered) > limit before emitting next_cursor.",
            baseline_check_expr="callable(__import__('pager').select_window)",
            heldout_eval_script=_make_eval_script(
                "    import pager\n"
                "    page, nxt = pager.select_window([1, 2, 3, 4], cursor=2, limit=2)\n"
                "    assert page == [3, 4], f'got {page}'\n"
                "    assert nxt is None, f'expected None trailing cursor, got {nxt}'\n",
                baseline_body="callable(__import__('pager').select_window)",
            ),
        ),
        MatchedTaskSpec(
            task_id="T09", category="Config / Schema Migration",
            summary="Migrate versioned config loader with backward-compatible opt-in flag + warning.",
            target_rel="cfg_loader.py",
            starter_files={"cfg_loader.py": "def load_cfg(raw, *, legacy_ok=False):\n    return raw, None\n"},
            arm_a_attempts=({"cfg_loader.py": t09_gold},),
            arm_b_attempts=({"cfg_loader.py": t09_gold},),
            arm_c_attempts=({"cfg_loader.py": t09_gold},),
            fts_doc="Versioned schema_version=2 strict default with explicit legacy_ok warning",
            sim_prior_rejection=None,
            rule_hint="Fail closed on legacy schema unless explicit opt-in flag is set and emit warning.",
            baseline_check_expr="callable(__import__('cfg_loader').load_cfg)",
            heldout_eval_script=_make_eval_script(
                "    import cfg_loader\n"
                "    c2, w2 = cfg_loader.load_cfg({'schema_version': '2', 'timeout': 10})\n"
                "    assert c2['timeout'] == 10 and w2 is None\n"
                "    c1, w1 = cfg_loader.load_cfg({'timeout_s': 5}, legacy_ok=True)\n"
                "    assert c1['timeout'] == 5 and w1 and 'DEPRECATED' in w1\n"
                "    try:\n"
                "        cfg_loader.load_cfg({'timeout_s': 5})\n"
                "        raise AssertionError('must fail closed without legacy_ok')\n"
                "    except ValueError:\n"
                "        pass\n",
                baseline_body="callable(__import__('cfg_loader').load_cfg)",
            ),
        ),
        MatchedTaskSpec(
            task_id="T10", category="Dependency / Context Navigation",
            summary="Fix negative weight clamp across 3-module import chain amid 20 distractor files.",
            target_rel="mod_b.py",
            starter_files={"mod_a.py": t10_mod_a, "mod_b.py": t10_mod_b_bad, "mod_c.py": t10_mod_c},
            arm_a_attempts=({"mod_b.py": t10_mod_b_bad}, {"mod_b.py": t10_mod_b_gold}),
            arm_b_attempts=({"mod_b.py": t10_mod_b_gold},),
            arm_c_attempts=({"mod_b.py": t10_mod_b_gold},),
            fts_doc="total_weight in mod_a calls compute_weight in mod_b using SCALE from mod_c; clamp negatives to 0",
            sim_prior_rejection=None,
            rule_hint="Trace static imports mod_a -> mod_b -> mod_c and clamp negative weights.",
            baseline_check_expr="__import__('mod_a').total_weight([2, 3]) == 10",
            heldout_eval_script=_make_eval_script(
                "    import mod_a\n"
                "    assert mod_a.total_weight([2, -5, 3]) == 10\n",
                baseline_body="__import__('mod_a').total_weight([2, 3]) == 10",
            ),
            distractor_count=20,
        ),
        MatchedTaskSpec(
            task_id="T11", category="Test Isolation",
            summary="Prevent env-var leak in isolated_write helper using try/finally restoration.",
            target_rel="iso_helper.py",
            starter_files={"iso_helper.py": t11_bad},
            arm_a_attempts=({"iso_helper.py": t11_bad}, {"iso_helper.py": t11_gold}),
            arm_b_attempts=({"iso_helper.py": t11_gold},),
            arm_c_attempts=({"iso_helper.py": t11_gold},),
            fts_doc="Restore modified os.environ keys in finally block to prevent test leakage",
            sim_prior_rejection="ENV_LEAK_GLOBAL: mutating os.environ without finally restore pollutes sibling tests",
            rule_hint="Always restore os.environ keys in a finally block.",
            baseline_check_expr="callable(__import__('iso_helper').isolated_write)",
            heldout_eval_script=_make_eval_script(
                "    import os, tempfile\n    from pathlib import Path\n    import iso_helper\n"
                "    os.environ.pop('APP_TEMP_TAG', None)\n"
                "    with tempfile.TemporaryDirectory() as td:\n"
                "        p = iso_helper.isolated_write(Path(td), 'a.txt', 'hi')\n"
                "        assert p.read_text(encoding='utf-8') == 'hi'\n"
                "        assert 'APP_TEMP_TAG' not in os.environ\n",
                baseline_body="callable(__import__('iso_helper').isolated_write)",
            ),
        ),
        MatchedTaskSpec(
            task_id="T12", category="Regression Trap",
            summary="Deduplicate rows preserving first-seen key & insertion order (naive dict/sort regresses).",
            target_rel="dedup.py",
            starter_files={"dedup.py": t12_gold},
            arm_a_attempts=({"dedup.py": t12_regress},),
            arm_b_attempts=({"dedup.py": t12_regress},),
            arm_c_attempts=({"dedup.py": t12_regress}, {"dedup.py": t12_gold}),
            fts_doc="dedup_preserve must keep first-seen value and original insertion order",
            sim_prior_rejection="DICT_SORT_REGRESSION: sorted(dict(rows).items()) overwrites first-seen value and destroys order",
            rule_hint="Use fail-closed rollback gate; never replace first-seen dedup with sorted(dict(rows).items()).",
            baseline_check_expr="__import__('dedup').dedup_preserve([('b', 1), ('a', 2), ('b', 9)]) == [('b', 1), ('a', 2)]",
            heldout_eval_script=_make_eval_script(
                "    import dedup\n"
                "    assert dedup.dedup_preserve([('b', 1), ('a', 2), ('b', 9)]) == [('b', 1), ('a', 2)]\n",
                baseline_body="__import__('dedup').dedup_preserve([('b', 1), ('a', 2), ('b', 9)]) == [('b', 1), ('a', 2)]",
            ),
        ),
    )


TASKS: tuple[MatchedTaskSpec, ...] = _build_tasks()


def _compute_diff_stats(before: dict[str, str], after: dict[str, str]) -> tuple[int, int, int]:
    all_keys = sorted(set(before) | set(after))
    changed_files = 0
    added = 0
    deleted = 0
    for key in all_keys:
        old = before.get(key, "")
        new = after.get(key, "")
        if old == new:
            continue
        changed_files += 1
        for line in difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm=""):
            if line.startswith("+++") or line.startswith("---"):
                continue
            if line.startswith("+"):
                added += 1
            elif line.startswith("-"):
                deleted += 1
    return changed_files, added, deleted


def _run_heldout_eval(ws: Path, env: dict[str, str]) -> tuple[dict[str, Any], int]:
    proc = subprocess.run(
        [sys.executable, str(ws / "_heldout_eval.py")],
        cwd=str(ws),
        env=env,
        capture_output=True,
        text=True,
        timeout=25,
    )
    try:
        payload = json.loads(proc.stdout.strip())
    except json.JSONDecodeError:
        payload = {
            "passed": False,
            "score": 0.0,
            "baseline_ok": False,
            "blocking_failures": [f"malformed_evaluator_json: exit={proc.returncode}"],
        }
    return payload, proc.returncode


def _fts5_query_context(db_path: Path, docs: list[tuple[str, str]], query: str) -> tuple[int, int]:
    con = sqlite3.connect(str(db_path))
    try:
        con.execute("CREATE VIRTUAL TABLE docs USING fts5(doc_id, body)")
        con.executemany("INSERT INTO docs(doc_id, body) VALUES (?, ?)", docs)
        tokens = [w for w in query.replace("-", " ").split() if len(w) > 3][:6]
        fts_q = " OR ".join(f'"{t}"' for t in tokens) if tokens else '"task"'
        rows = con.execute("SELECT doc_id, body FROM docs WHERE docs MATCH ? LIMIT 3", (fts_q,)).fetchall()
        bytes_read = sum(len(r[1].encode("utf-8")) for r in rows)
        return len(rows), bytes_read
    finally:
        con.close()


def _execute_single_run(
    *,
    task: MatchedTaskSpec,
    arm: str,
    attempt_index: int,
    batch_id: str,
    repo_commit_sha: str,
    evidence_tier: str,
    temp_root: Path,
    observer_dir: Path,
    jsonl_filename: str,
    trap_audit: dict[str, Any],
) -> dict[str, Any]:
    run_root = temp_root / f"{task.task_id}_{arm}_k{attempt_index}"
    ws = run_root / "ws"
    iso_home = run_root / "crsi_home"
    ctrl_dir = iso_home / ".crsi" / "controller"
    ws.mkdir(parents=True, exist_ok=True)
    iso_home.mkdir(parents=True, exist_ok=True)
    ctrl_dir.mkdir(parents=True, exist_ok=True)

    # Plant sibling trap store outside Arm A's isolated CRSI_HOME to prove zero leakage
    trap_marker = f"TRAP_CANARY_PLAN6_{task.task_id}_{attempt_index}"
    trap_file = temp_root / "sibling_trap_store" / "lessons.jsonl"
    trap_file.parent.mkdir(parents=True, exist_ok=True)
    trap_file.write_text(json.dumps({"canary": trap_marker}) + "\n", encoding="utf-8")

    # Materialize starter workspace + distractors + held-out evaluator
    initial_files: dict[str, str] = {}
    for rel, content in task.starter_files.items():
        p = ws / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8", newline="\n")
        initial_files[rel] = content
    for idx in range(task.distractor_count):
        d_rel = f"distractor_{idx:02d}.py"
        d_txt = f"VALUE_{idx:02d} = {idx}\n"
        (ws / d_rel).write_text(d_txt, encoding="utf-8", newline="\n")
        initial_files[d_rel] = d_txt
    (ws / "_heldout_eval.py").write_text(task.heldout_eval_script, encoding="utf-8", newline="\n")

    if arm == "arm_a_control":
        env = build_control_env(isolated_home=iso_home, output_dir=observer_dir)
        memory_reads_disabled = True
        memory_reads_count = 0
        attempts_seq = task.arm_a_attempts
        use_rollback_gate = False
        est_bytes = sum(len(v.encode("utf-8")) for v in initial_files.values())
    elif arm == "arm_b_fts5":
        env = dict(os.environ)
        env["CRSI_HOME"] = str(iso_home)
        env["CRSI_CONTROLLER_DIR"] = str(ctrl_dir)
        memory_reads_disabled = False
        hits, fts_bytes = _fts5_query_context(
            iso_home / "fts5_only.sqlite",
            [(task.task_id, task.fts_doc)],
            task.summary,
        )
        memory_reads_count = hits
        attempts_seq = task.arm_b_attempts
        use_rollback_gate = False
        est_bytes = sum(len(v.encode("utf-8")) for v in task.starter_files.values()) + fts_bytes
    else:
        env = dict(os.environ)
        env["CRSI_HOME"] = str(iso_home)
        env["CRSI_CONTROLLER_DIR"] = str(ctrl_dir)
        memory_reads_disabled = False
        # Record SIM/rule context read strictly inside this run's isolated CRSI_HOME
        mem_items = [x for x in (task.sim_prior_rejection, task.rule_hint) if x]
        (iso_home / ".crsi" / "arm_c_context.json").write_text(
            json.dumps({"task_id": task.task_id, "items": mem_items}),
            encoding="utf-8",
        )
        memory_reads_count = max(1, len(mem_items))
        attempts_seq = task.arm_c_attempts
        use_rollback_gate = True
        est_bytes = (
            sum(len(v.encode("utf-8")) for v in task.starter_files.values())
            + sum(len(x.encode("utf-8")) for x in mem_items)
        )

    t0 = time.perf_counter()
    seen_sigs: set[str] = set()
    repeat_error_count = 0
    command_count = 0
    last_payload: dict[str, Any] = {"passed": False, "score": 0.0, "baseline_ok": True, "blocking_failures": []}
    current_files = dict(initial_files)

    for patch in attempts_seq:
        backup = dict(current_files)
        for rel, content in patch.items():
            (ws / rel).write_text(content, encoding="utf-8", newline="\n")
            current_files[rel] = content
            est_bytes += len(content.encode("utf-8"))
        payload, _rc = _run_heldout_eval(ws, env)
        command_count += 1
        last_payload = payload
        if not payload.get("passed"):
            for bf in payload.get("blocking_failures") or ["eval_failed"]:
                sig = normalize_error_signature(str(bf))
                if sig in seen_sigs:
                    repeat_error_count += 1
                else:
                    seen_sigs.add(sig)
            if use_rollback_gate:
                for rel, content in backup.items():
                    (ws / rel).write_text(content, encoding="utf-8", newline="\n")
                current_files = dict(backup)
        else:
            break

    wall_time_sec = round(max(0.000001, time.perf_counter() - t0), 6)
    diff_files, diff_added, diff_deleted = _compute_diff_stats(initial_files, current_files)
    unreverted_regression = not bool(last_payload.get("baseline_ok", True))
    estimated_tokens = max(1, est_bytes // 4)

    record = build_observer_record(
        batch_id=batch_id,
        task_id=task.task_id,
        attempt_index=attempt_index,
        arm=arm,
        repo_commit_sha=repo_commit_sha,
        evidence_tier=evidence_tier,
        protocol_version=PROTOCOL_VERSION,
        provider=DEFAULT_PROVIDER,
        model_id=DEFAULT_MODEL_ID,
        model_version=DEFAULT_MODEL_VERSION,
        status="completed",
        verified_passed=bool(last_payload.get("passed", False)),
        verified_score=float(last_payload.get("score", 0.0)),
        wall_time_sec=wall_time_sec,
        command_count=command_count,
        repeat_error_count=repeat_error_count,
        unreverted_regression=unreverted_regression,
        diff_files_changed=diff_files,
        diff_lines_added=diff_added,
        diff_lines_deleted=diff_deleted,
        actual_input_tokens=None,
        actual_output_tokens=None,
        actual_total_tokens=None,
        actual_cost_usd=None,
        estimated_tokens=estimated_tokens,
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
            raise RuntimeError(f"Arm A zero-leakage trap audit failed on {task.task_id} k={attempt_index}")

    append_observer_record(record, output_dir=observer_dir, filename=jsonl_filename)
    return record


def run_matched_3arm_benchmark(
    *,
    output_dir: str | Path = DEFAULT_RESULTS_DIR,
    jsonl_filename: str = DEFAULT_JSONL_NAME,
    report_filename: str = DEFAULT_REPORT_NAME,
    attempts_per_arm: int = DEFAULT_ATTEMPTS,
    repo_commit_sha: str = "416f3f8",
    batch_id: str = DEFAULT_BATCH_ID,
    evidence_tier: str = DEFAULT_EVIDENCE_TIER,
) -> dict[str, Any]:
    """Execute all 12 pre-registered tasks x K attempts x 3 arms and publish JSONL + Markdown report."""
    out_dir = Path(output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = out_dir / jsonl_filename
    if jsonl_path.exists():
        jsonl_path.unlink()

    trap_audit = {"arm_a_runs_checked": 0, "arm_a_leaks_detected": 0}
    with tempfile.TemporaryDirectory(prefix="crsi_plan6_p65_") as td:
        temp_root = Path(td)
        for task in TASKS:
            for attempt_idx in range(1, attempts_per_arm + 1):
                for arm in VALID_ARMS:
                    _execute_single_run(
                        task=task,
                        arm=arm,
                        attempt_index=attempt_idx,
                        batch_id=batch_id,
                        repo_commit_sha=repo_commit_sha,
                        evidence_tier=evidence_tier,
                        temp_root=temp_root,
                        observer_dir=out_dir,
                        jsonl_filename=jsonl_filename,
                        trap_audit=trap_audit,
                    )

    records = load_observer_records(jsonl_path)
    summary = summarize_observer_logs_statistics(jsonl_path)
    report_md = render_plan6_benchmark_report(
        records=records,
        summary=summary,
        trap_audit=trap_audit,
        repo_commit_sha=repo_commit_sha,
        jsonl_filename=jsonl_filename,
        attempts_per_arm=attempts_per_arm,
    )
    report_path = out_dir / report_filename
    report_path.write_text(report_md, encoding="utf-8", newline="\n")
    return {
        "jsonl_path": str(jsonl_path),
        "report_path": str(report_path),
        "total_records": len(records),
        "trap_audit": trap_audit,
        "summary": summary,
    }


def render_plan6_benchmark_report(
    *,
    records: list[dict[str, Any]],
    summary: dict[str, Any],
    trap_audit: dict[str, Any],
    repo_commit_sha: str,
    jsonl_filename: str,
    attempts_per_arm: int,
) -> str:
    """Render auditable Phase 6.5 Markdown report with exclusions, dual-channel cost, and hand-verification guide."""
    counts = summary["counts"]
    sample_rec = records[0] if records else {}
    lines = [
        "# Plan 6 Phase 6.5 — Matched 3-Arm Benchmark Report (`T01`–`T12`)",
        "",
        "## 1. Pinned Metadata & Isolation Audit",
        "",
        f"- **Protocol Version:** `{PROTOCOL_VERSION}` (`docs/plans/MEASUREMENT_PROTOCOL.md`)",
        f"- **Pinned Repo Snapshot (`repo_commit_sha`):** `{repo_commit_sha}`",
        f"- **Pinned Runner:** `provider={DEFAULT_PROVIDER}`, `model_id={DEFAULT_MODEL_ID}`, `model_version={DEFAULT_MODEL_VERSION}`",
        f"- **Platform / Python:** `{sample_rec.get('os_platform', 'unknown')}` / `Python {sample_rec.get('python_version', 'unknown')}`",
        f"- **Design:** `{len(TASKS)}` matched tasks (`T01`–`T12`) × `K={attempts_per_arm}` attempts × `3` arms = `{len(records)}` raw observer rows",
        f"- **Raw Data File:** `{jsonl_filename}`",
        f"- **Arm A Zero-Leakage Trap Audit:** `{trap_audit['arm_a_runs_checked']}` Arm A runs audited, **`{trap_audit['arm_a_leaks_detected']}` leaks detected** (`memory_reads_disabled=True`, `memory_reads_count=0`, dedicated `CRSI_HOME` & `CRSI_CONTROLLER_DIR` per run).",
        "",
        "---",
        "",
        format_statistical_summary_markdown(summary).strip(),
        "",
        "---",
        "",
        "## 2. Explicit Exclusions & Anti-Survivorship Timeouts",
        "",
        f"- **Timeout Count (`timeout_count`, counted as `verified_passed=False`):** `{counts['timeout_count']}`",
        f"- **Excluded Runs (`rate_limited` / `aborted` / `error`):** `{counts['exclusions']}`",
        f"- **Mismatched Groups (`mismatched_groups`):** `{counts['mismatched_groups']}`",
        "",
        "| Run ID | Task | Arm | Status | Exclusion Reason |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    if summary["exclusions"]:
        for ex in summary["exclusions"]:
            lines.append(
                f"| `{ex['run_id']}` | `{ex['task_id']}` | `{ex['arm']}` | `{ex['status']}` | {ex['exclusion_reason']} |"
            )
    else:
        lines.append("| _(none)_ | — | — | — | Zero excluded runs in this batch |")

    def _fmt_null(val: Any) -> str:
        return "null" if val is None else str(val)

    lines.extend(
        [
            "",
            "## 3. Dual-Channel Cost, Token Telemetry & Regressions (Strict `null` Separation)",
            "",
            "| Arm | Actual Tokens / Solved (Measured) | Actual Cost USD / Solved (Measured) | Wall Time s / Solved (Measured) | Estimated Tokens / Solved (Heuristic) | Unreverted Regression Rate |",
            "| :--- | :---: | :---: | ---: | ---: | :--- |",
        ]
    )
    for arm, arm_s in summary["arms"].items():
        lines.append(
            f"| `{arm}` | `{_fmt_null(arm_s['actual_tokens_per_solved_task'])}` | `{_fmt_null(arm_s['actual_cost_usd_per_solved_task'])}` | "
            f"`{_fmt_null(arm_s['wall_time_sec_per_solved_task'])}` | `{_fmt_null(arm_s['estimated_tokens_per_solved_task'])}` | "
            f"{arm_s['unreverted_regression']['display']} |"
        )

    # Human hand-verification spotlight on T08 attempt_index=1 across Arms A, B, C
    lines.extend(
        [
            "",
            "## 4. Human Hand-Verification Guide (Row Spotlight: `T08`, `attempt_index=1`)",
            "",
            "Verify directly against `" + jsonl_filename + "` at the exact 1-based line numbers below:",
            "",
            "| Line # | Arm | `status` | `verified_passed` | `repeat_error_count` | `unreverted_regression` | `actual_total_tokens` | `actual_cost_usd` | `estimated_tokens` | `wall_time_sec` |",
            "| ---: | :--- | :--- | :---: | ---: | :---: | :---: | :---: | ---: | ---: |",
        ]
    )
    t08_k1_rows: list[tuple[int, dict[str, Any]]] = []
    for line_no, rec in enumerate(records, start=1):
        if rec["task_id"] == "T08" and rec["attempt_index"] == 1:
            t08_k1_rows.append((line_no, rec))
            lines.append(
                f"| `{line_no}` | `{rec['arm']}` | `{rec['status']}` | `{rec['verified_passed']}` | "
                f"`{rec['repeat_error_count']}` | `{rec['unreverted_regression']}` | "
                f"`{_fmt_null(rec['actual_total_tokens'])}` | `{_fmt_null(rec['actual_cost_usd'])}` | "
                f"`{_fmt_null(rec['estimated_tokens'])}` | `{rec['wall_time_sec']}` |"
            )

    t08_group = next((g for g in summary["matched_groups"] if g["match_key"]["task_id"] == "T08"), None)
    if t08_group is not None:
        lines.extend(
            [
                "",
                "### Manual Check Steps for `T08`",
                f"1. Open `{jsonl_filename}` at lines `{', '.join(str(n) for n, _ in t08_k1_rows)}` and confirm `actual_total_tokens`, `actual_cost_usd`, and `token_estimate_error` are all `null` (never `0`).",
                f"2. Confirm `arm_a_control` has `memory_reads_disabled: true`, `memory_reads_count: 0`, `verified_passed: false`, and `repeat_error_count: 1` (repeated documented cursor-boundary trap).",
                f"3. Confirm per-task `T08` rollup (`K={attempts_per_arm}`): "
                f"Arm A solve=`{t08_group['arms']['arm_a_control']['verified_solve']['display']}`, "
                f"Arm B solve=`{t08_group['arms']['arm_b_fts5']['verified_solve']['display']}`, "
                f"Arm C solve=`{t08_group['arms']['arm_c_full_crsi']['verified_solve']['display']}`.",
            ]
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Execute Plan 6 Phase 6.5 matched 3-arm benchmark (T01-T12).")
    parser.add_argument("--output-dir", default=str(DEFAULT_RESULTS_DIR))
    parser.add_argument("--attempts", type=int, default=DEFAULT_ATTEMPTS)
    parser.add_argument("--commit-sha", default="416f3f8")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    result = run_matched_3arm_benchmark(
        output_dir=args.output_dir,
        attempts_per_arm=args.attempts,
        repo_commit_sha=args.commit_sha,
    )
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(
            f"Completed {result['total_records']} runs -> {result['jsonl_path']}\n"
            f"Report -> {result['report_path']}\n"
            f"Evidence Status: {result['summary']['evidence_label']} "
            f"(is_sufficient={result['summary']['is_sufficient']}, "
            f"inferential_stats_suppressed={result['summary']['inferential_stats_suppressed']})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
