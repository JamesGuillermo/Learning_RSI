"""Deterministic labeled dependency benchmark fixtures for Plan 7 Phase 7.1.

100% Python 3.11+ stdlib, zero external dependencies.
Materializes 4 compact, self-contained synthetic Python repositories into any
caller-supplied directory with canonical LF line endings and deterministic
SHA-256 tree digests, paired with `plan7_dependency_manifest.json` ground-truth
necessary-file labels for Plan 7.2-7.4 recall and irrelevant-file evaluation.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

MANIFEST_SCHEMA = "crsi.plan7_dep_benchmark_manifest.v1"
MANIFEST_VERSION = "1.0"
DEFAULT_MANIFEST_PATH = Path(__file__).resolve().with_name("plan7_dependency_manifest.json")

ALLOWED_NECESSARY_ROLES: frozenset[str] = frozenset({
    "direct_target",
    "static_import",
    "static_caller",
    "direct_test",
    "config",
    "dynamic_dependency",
})

ALLOWED_CATEGORIES: tuple[str, ...] = (
    "direct_target",
    "static_import",
    "static_caller",
    "direct_test",
    "config",
    "dynamic_dependency",
    "package_init",
    "distractor",
    "excluded_quarantined",
)

# Canonical fixture repository definitions: repo_id -> {posix_rel_path: utf8_content}
FIXTURE_REPOS: dict[str, dict[str, str]] = {
    "repo_01_static_layered": {
        "pyproject.toml": (
            '[project]\n'
            'name = "billing-app"\n'
            'version = "0.1.0"\n'
            'requires-python = ">=3.11"\n'
            '\n'
            '[tool.billing]\n'
            'default_currency = "USD"\n'
            'tax_config = "config/tax_rates.json"\n'
        ),
        "config/tax_rates.json": (
            '{\n'
            '  "default_rate": 0.08,\n'
            '  "regions": {\n'
            '    "US": 0.08,\n'
            '    "EU": 0.20\n'
            '  }\n'
            '}\n'
        ),
        "billing_app/__init__.py": (
            '"""Billing application package."""\n'
            '\n'
            'from billing_app.invoice import compute_total\n'
            'from billing_app.money import Money\n'
            '\n'
            '__all__ = ["Money", "compute_total"]\n'
        ),
        "billing_app/money.py": (
            '"""Currency-aware monetary value object."""\n'
            '\n'
            'from dataclasses import dataclass\n'
            '\n'
            '\n'
            '@dataclass(frozen=True)\n'
            'class Money:\n'
            '    cents: int\n'
            '    currency: str = "USD"\n'
            '\n'
            '    def add(self, other: "Money") -> "Money":\n'
            '        if self.currency != other.currency:\n'
            '            raise ValueError(f"Currency mismatch: {self.currency} != {other.currency}")\n'
            '        return Money(cents=self.cents + other.cents, currency=self.currency)\n'
        ),
        "billing_app/tax.py": (
            '"""Tax rate loader backed by config/tax_rates.json."""\n'
            '\n'
            'import json\n'
            'from pathlib import Path\n'
            '\n'
            '_DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "config" / "tax_rates.json"\n'
            '\n'
            '\n'
            'def load_tax_rate(region: str = "US", config_path: Path | None = None) -> float:\n'
            '    path = config_path or _DEFAULT_CONFIG\n'
            '    data = json.loads(path.read_text(encoding="utf-8"))\n'
            '    regions = data.get("regions", {})\n'
            '    return float(regions.get(region, data.get("default_rate", 0.0)))\n'
        ),
        "billing_app/invoice.py": (
            '"""Invoice total calculator combining Money values and regional tax rates."""\n'
            '\n'
            'from pathlib import Path\n'
            'from billing_app.money import Money\n'
            'from billing_app.tax import load_tax_rate\n'
            '\n'
            '\n'
            'def compute_total(\n'
            '    items: list[Money],\n'
            '    region: str = "US",\n'
            '    config_path: Path | None = None,\n'
            ') -> Money:\n'
            '    if not items:\n'
            '        return Money(cents=0, currency="USD")\n'
            '    subtotal = items[0]\n'
            '    for item in items[1:]:\n'
            '        subtotal = subtotal.add(item)\n'
            '    rate = load_tax_rate(region=region, config_path=config_path)\n'
            '    tax_cents = round(subtotal.cents * rate)\n'
            '    return Money(cents=subtotal.cents + tax_cents, currency=subtotal.currency)\n'
        ),
        "billing_app/cli.py": (
            '"""Command-line entry point calling billing_app.invoice."""\n'
            '\n'
            'from billing_app.invoice import compute_total\n'
            'from billing_app.money import Money\n'
            '\n'
            '\n'
            'def format_invoice_summary(cents_list: list[int], region: str = "US") -> str:\n'
            '    total = compute_total([Money(cents=c) for c in cents_list], region=region)\n'
            '    return f"{total.currency} {total.cents / 100:.2f}"\n'
        ),
        "billing_app/legacy_export.py": (
            '"""Unused legacy CSV export helper (distractor)."""\n'
            '\n'
            'def export_rows(rows: list[list[str]]) -> str:\n'
            '    return "\\n".join(",".join(r) for r in rows)\n'
        ),
        "billing_app/formatting.py": (
            '"""Standalone text formatting helpers (distractor)."""\n'
            '\n'
            'def pad_label(label: str, width: int = 12) -> str:\n'
            '    return label.ljust(width)\n'
        ),
        "docs/changelog.md": (
            '# Changelog\n\n- 0.1.0: Initial synthetic billing fixture.\n'
        ),
        "scripts/seed_demo.py": (
            '"""Demo data seeder script (distractor)."""\n'
            '\n'
            'SAMPLE_AMOUNTS = [1000, 2500, 499]\n'
        ),
        "tests/test_invoice.py": (
            '"""Direct unit tests for billing_app.invoice and billing_app.money."""\n'
            '\n'
            'import unittest\n'
            'from billing_app.invoice import compute_total\n'
            'from billing_app.money import Money\n'
            '\n'
            '\n'
            'class TestInvoice(unittest.TestCase):\n'
            '    def test_compute_total_us_tax(self) -> None:\n'
            '        total = compute_total([Money(1000), Money(500)], region="US")\n'
            '        self.assertEqual(total, Money(1620, "USD"))\n'
            '\n'
            '    def test_money_currency_mismatch(self) -> None:\n'
            '        with self.assertRaises(ValueError):\n'
            '            Money(100, "USD").add(Money(100, "EUR"))\n'
        ),
        "tests/test_cli.py": (
            '"""CLI formatting unit tests."""\n'
            '\n'
            'import unittest\n'
            'from billing_app.cli import format_invoice_summary\n'
            '\n'
            '\n'
            'class TestCli(unittest.TestCase):\n'
            '    def test_format_invoice_summary(self) -> None:\n'
            '        self.assertEqual(format_invoice_summary([1000], region="US"), "USD 10.80")\n'
        ),
        "vendor/third_party_stub.py": (
            '"""Vendored third-party stub (excluded from normal ranking)."""\n'
            '\n'
            'VENDOR_MARKER = True\n'
        ),
        "experiments/latent_bridge/quarantined_stub.py": (
            '"""Frozen/quarantined experiment stub (must be excluded)."""\n'
            '\n'
            'QUARANTINED_MARKER = True\n'
        ),
    },
    "repo_02_config_and_symbols": {
        "scheduler.toml": (
            '[window]\n'
            'start_hour = 9\n'
            'end_hour = 17\n'
        ),
        "config/holidays.json": (
            '{\n'
            '  "holidays": ["2026-01-01", "2026-12-25"]\n'
            '}\n'
        ),
        "scheduler/__init__.py": (
            '"""Scheduler package re-exporting core symbols."""\n'
            '\n'
            'from .engine import next_run_slot\n'
            'from .rules import is_business_day\n'
            '\n'
            '__all__ = ["is_business_day", "next_run_slot"]\n'
        ),
        "scheduler/clock.py": (
            '"""Deterministic date parsing and stepping helpers."""\n'
            '\n'
            'from datetime import date, timedelta\n'
            '\n'
            '\n'
            'def parse_iso_date(raw: str) -> date:\n'
            '    return date.fromisoformat(raw)\n'
            '\n'
            '\n'
            'def next_day(day: date) -> date:\n'
            '    return day + timedelta(days=1)\n'
        ),
        "scheduler/rules.py": (
            '"""Business-day rules backed by config/holidays.json."""\n'
            '\n'
            'import json\n'
            'from datetime import date\n'
            'from pathlib import Path\n'
            '\n'
            '_HOLIDAYS_PATH = Path(__file__).resolve().parents[1] / "config" / "holidays.json"\n'
            '\n'
            '\n'
            'def load_holidays(path: Path | None = None) -> set[str]:\n'
            '    data = json.loads((path or _HOLIDAYS_PATH).read_text(encoding="utf-8"))\n'
            '    return set(data.get("holidays", []))\n'
            '\n'
            '\n'
            'def is_business_day(day: date, holidays: set[str] | None = None) -> bool:\n'
            '    hols = holidays if holidays is not None else load_holidays()\n'
            '    return day.weekday() < 5 and day.isoformat() not in hols\n'
        ),
        "scheduler/engine.py": (
            '"""Scheduling engine using relative imports and scheduler.toml."""\n'
            '\n'
            'import tomllib\n'
            'from pathlib import Path\n'
            'from .clock import next_day, parse_iso_date\n'
            'from .rules import is_business_day\n'
            '\n'
            '_CONFIG_PATH = Path(__file__).resolve().parents[1] / "scheduler.toml"\n'
            '\n'
            '\n'
            'def load_window(path: Path | None = None) -> tuple[int, int]:\n'
            '    data = tomllib.loads((path or _CONFIG_PATH).read_text(encoding="utf-8"))\n'
            '    win = data["window"]\n'
            '    return int(win["start_hour"]), int(win["end_hour"])\n'
            '\n'
            '\n'
            'def next_run_slot(day_str: str, hour: int) -> tuple[str, int]:\n'
            '    start_h, end_h = load_window()\n'
            '    cur = parse_iso_date(day_str)\n'
            '    if hour >= end_h:\n'
            '        cur = next_day(cur)\n'
            '        hour = start_h\n'
            '    elif hour < start_h:\n'
            '        hour = start_h\n'
            '    while not is_business_day(cur):\n'
            '        cur = next_day(cur)\n'
            '        hour = start_h\n'
            '    return cur.isoformat(), hour\n'
        ),
        "scheduler/old_rules_backup.py": (
            '"""Deprecated backup rules module (lexical distractor)."""\n'
            '\n'
            'def legacy_is_business_day(_day: str) -> bool:\n'
            '    return True\n'
        ),
        "scheduler/metrics_noop.py": (
            '"""No-op metrics stub (distractor)."""\n'
            '\n'
            'def record_slot(_slot: str) -> None:\n'
            '    return None\n'
        ),
        "docs/architecture.md": (
            '# Scheduler Architecture\n\nSynthetic fixture documentation.\n'
        ),
        "tests/test_engine.py": (
            '"""Direct unit tests for scheduler.engine."""\n'
            '\n'
            'import unittest\n'
            'from scheduler.engine import next_run_slot\n'
            '\n'
            '\n'
            'class TestEngine(unittest.TestCase):\n'
            '    def test_skips_holiday_and_clamps_window(self) -> None:\n'
            '        self.assertEqual(next_run_slot("2026-01-01", 10), ("2026-01-02", 9))\n'
            '        self.assertEqual(next_run_slot("2026-01-02", 18), ("2026-01-05", 9))\n'
        ),
    },
    "repo_03_dynamic_plugins": {
        "config/plugins.json": (
            '{\n'
            '  "enabled": ["normalize", "redact"]\n'
            '}\n'
        ),
        "pipeline/__init__.py": '"""Dynamic plugin pipeline package."""\n',
        "pipeline/registry.py": (
            '"""Dynamic plugin loader using importlib.import_module."""\n'
            '\n'
            'import importlib\n'
            'from typing import Callable\n'
            '\n'
            'Processor = Callable[[str], str]\n'
            '\n'
            '\n'
            'def load_plugin(name: str) -> Processor:\n'
            '    mod = importlib.import_module(f"pipeline.plugins.{name}")\n'
            '    return getattr(mod, "process")\n'
        ),
        "pipeline/runner.py": (
            '"""Pipeline runner executing config-selected dynamic plugins."""\n'
            '\n'
            'import json\n'
            'from pathlib import Path\n'
            'from pipeline.registry import load_plugin\n'
            '\n'
            '_PLUGINS_CONFIG = Path(__file__).resolve().parents[1] / "config" / "plugins.json"\n'
            '\n'
            '\n'
            'def run_pipeline(text: str, config_path: Path | None = None) -> str:\n'
            '    cfg = json.loads((config_path or _PLUGINS_CONFIG).read_text(encoding="utf-8"))\n'
            '    out = text\n'
            '    for name in cfg.get("enabled", []):\n'
            '        out = load_plugin(str(name))(out)\n'
            '    return out\n'
        ),
        "pipeline/plugins/__init__.py": '"""Plugin namespace package."""\n',
        "pipeline/plugins/normalize.py": (
            '"""Dynamic plugin: trims and collapses whitespace (loaded via importlib)."""\n'
            '\n'
            'def process(text: str) -> str:\n'
            '    return " ".join(text.strip().split())\n'
        ),
        "pipeline/plugins/redact.py": (
            '"""Dynamic plugin: redacts bracketed tags (loaded via importlib)."""\n'
            '\n'
            'def process(text: str) -> str:\n'
            '    return text.replace("[SENSITIVE]", "[REDACTED]")\n'
        ),
        "pipeline/plugins/unused_experimental.py": (
            '"""Disabled experimental plugin (distractor)."""\n'
            '\n'
            'def process(text: str) -> str:\n'
            '    return text.upper()\n'
        ),
        "pipeline/reporting.py": (
            '"""Unrelated reporting helper (distractor)."""\n'
            '\n'
            'def summarize_lengths(items: list[str]) -> int:\n'
            '    return sum(len(x) for x in items)\n'
        ),
        "docs/plugin_guide.md": (
            '# Plugin Guide\n\nPlugins are resolved dynamically from config/plugins.json.\n'
        ),
        "tests/test_runner.py": (
            '"""Direct unit tests for pipeline.runner dynamic plugin dispatch."""\n'
            '\n'
            'import unittest\n'
            'from pipeline.runner import run_pipeline\n'
            '\n'
            '\n'
            'class TestRunner(unittest.TestCase):\n'
            '    def test_run_pipeline_applies_dynamic_plugins(self) -> None:\n'
            '        self.assertEqual(run_pipeline("  hello   [SENSITIVE]  "), "hello [REDACTED]")\n'
        ),
    },
    "repo_04_dynamic_hooks_and_cycle": {
        "config/hooks.ini": (
            '[hooks]\n'
            'enabled = audit_hook\n'
        ),
        "taskhub/__init__.py": '"""TaskHub package with static cycle and pkgutil hooks."""\n',
        "taskhub/core.py": (
            '"""Core state machine with a static circular import to taskhub.state."""\n'
            '\n'
            'from taskhub import state\n'
            '\n'
            '\n'
            'class CoreEngine:\n'
            '    def __init__(self) -> None:\n'
            '        self.status = state.INITIAL_STATE\n'
            '\n'
            '    def apply(self, action: str) -> str:\n'
            '        self.status = state.next_state(self.status, action)\n'
            '        return self.status\n'
        ),
        "taskhub/state.py": (
            '"""State transition table referencing taskhub.core (static cycle)."""\n'
            '\n'
            'from taskhub import core\n'
            '\n'
            'INITIAL_STATE = "idle"\n'
            '_TRANSITIONS = {("idle", "start"): "running", ("running", "stop"): "done"}\n'
            '\n'
            '\n'
            'def next_state(current: str, action: str) -> str:\n'
            '    return _TRANSITIONS.get((current, action), current)\n'
            '\n'
            '\n'
            'def engine_type_name() -> str:\n'
            '    return core.CoreEngine.__name__\n'
        ),
        "taskhub/hooks.py": (
            '"""Dynamic hook dispatcher using pkgutil.iter_modules and getattr."""\n'
            '\n'
            'import configparser\n'
            'import importlib\n'
            'import pkgutil\n'
            'from pathlib import Path\n'
            '\n'
            '_HOOKS_INI = Path(__file__).resolve().parents[1] / "config" / "hooks.ini"\n'
            '\n'
            '\n'
            'def _enabled_hook_names(ini_path: Path | None = None) -> set[str]:\n'
            '    parser = configparser.ConfigParser()\n'
            '    parser.read(ini_path or _HOOKS_INI, encoding="utf-8")\n'
            '    raw = parser.get("hooks", "enabled", fallback="")\n'
            '    return {part.strip() for part in raw.split(",") if part.strip()}\n'
            '\n'
            '\n'
            'def dispatch_hooks(event: str, ini_path: Path | None = None) -> list[str]:\n'
            '    enabled = _enabled_hook_names(ini_path)\n'
            '    ext_pkg = importlib.import_module("taskhub.ext")\n'
            '    results: list[str] = []\n'
            '    for modinfo in sorted(pkgutil.iter_modules(ext_pkg.__path__), key=lambda m: m.name):\n'
            '        if modinfo.name not in enabled:\n'
            '            continue\n'
            '        mod = importlib.import_module(f"taskhub.ext.{modinfo.name}")\n'
            '        fn = getattr(mod, "on_event")\n'
            '        results.append(str(fn(event)))\n'
            '    return results\n'
        ),
        "taskhub/ext/__init__.py": '"""Extension hooks package."""\n',
        "taskhub/ext/audit_hook.py": (
            '"""Dynamic extension hook discovered via pkgutil (not statically imported)."""\n'
            '\n'
            'def on_event(event: str) -> str:\n'
            '    return f"audit:{event}"\n'
        ),
        "taskhub/ext/noop_hook.py": (
            '"""Disabled extension hook (distractor)."""\n'
            '\n'
            'def on_event(event: str) -> str:\n'
            '    return f"noop:{event}"\n'
        ),
        "taskhub/notes.py": (
            '"""Unrelated notes utility (distractor)."""\n'
            '\n'
            'def format_note(msg: str) -> str:\n'
            '    return f"NOTE: {msg}"\n'
        ),
        "tests/test_core.py": (
            '"""Direct unit tests for taskhub.core and taskhub.state."""\n'
            '\n'
            'import unittest\n'
            'from taskhub.core import CoreEngine\n'
            'from taskhub.state import engine_type_name\n'
            '\n'
            '\n'
            'class TestCore(unittest.TestCase):\n'
            '    def test_state_transitions(self) -> None:\n'
            '        eng = CoreEngine()\n'
            '        self.assertEqual(eng.apply("start"), "running")\n'
            '        self.assertEqual(eng.apply("stop"), "done")\n'
            '        self.assertEqual(engine_type_name(), "CoreEngine")\n'
        ),
        "tests/test_hooks.py": (
            '"""Direct unit tests for taskhub.hooks dynamic discovery."""\n'
            '\n'
            'import unittest\n'
            'from taskhub.hooks import dispatch_hooks\n'
            '\n'
            '\n'
            'class TestHooks(unittest.TestCase):\n'
            '    def test_dispatch_hooks_loads_enabled_audit_hook(self) -> None:\n'
            '        self.assertEqual(dispatch_hooks("created"), ["audit:created"])\n'
        ),
        "node_modules/fake_dep/index.js": 'module.exports = { ignored: true };\n',
        "non_coder_pack/guide.md": '# Quarantined Guide\n',
        "workflows/sync.py": '"""Quarantined workflow stub."""\nWORKFLOW_STUB = True\n',
    },
}


def compute_repo_tree_sha256(repo_dir: str | Path) -> str:
    """Compute a deterministic SHA-256 digest over all relative POSIX paths and file bytes."""
    root = Path(repo_dir).resolve()
    digest = hashlib.sha256()
    rel_files = sorted(
        (p.relative_to(root).as_posix(), p)
        for p in root.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    )
    for rel_posix, path in rel_files:
        data = path.read_bytes()
        digest.update(rel_posix.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(hashlib.sha256(data).hexdigest().encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def materialize_fixture_repo(repo_id: str, dest_dir: str | Path) -> Path:
    """Materialize a single named fixture repository into dest_dir with canonical LF endings."""
    if repo_id not in FIXTURE_REPOS:
        raise KeyError(f"Unknown Plan 7 fixture repo_id: {repo_id!r}")
    root = Path(dest_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    files = FIXTURE_REPOS[repo_id]
    for rel_posix in sorted(files.keys()):
        target = root / Path(rel_posix)
        target.parent.mkdir(parents=True, exist_ok=True)
        normalized = files[rel_posix].replace("\r\n", "\n")
        with target.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(normalized)
    return root


def materialize_all_fixture_repos(dest_root: str | Path) -> dict[str, Path]:
    """Materialize every fixture repository under dest_root/<repo_id>."""
    base = Path(dest_root).resolve()
    base.mkdir(parents=True, exist_ok=True)
    return {
        repo_id: materialize_fixture_repo(repo_id, base / repo_id)
        for repo_id in sorted(FIXTURE_REPOS.keys())
    }


def load_dependency_manifest(path: str | Path | None = None) -> dict[str, Any]:
    """Load the ground-truth Plan 7 dependency benchmark manifest JSON."""
    manifest_path = Path(path) if path is not None else DEFAULT_MANIFEST_PATH
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Manifest root must be a JSON object")
    return data


def validate_dependency_manifest(manifest: dict[str, Any]) -> list[str]:
    """Validate manifest schema, repo coverage, disjoint label sets, and null telemetry rules.

    Returns a list of human-readable error strings (empty list means valid).
    """
    errors: list[str] = []
    if manifest.get("schema") != MANIFEST_SCHEMA:
        errors.append(f"Invalid schema: expected {MANIFEST_SCHEMA!r}, got {manifest.get('schema')!r}")
    if manifest.get("schema_version") != MANIFEST_VERSION:
        errors.append(
            f"Invalid schema_version: expected {MANIFEST_VERSION!r}, got {manifest.get('schema_version')!r}"
        )

    repos = manifest.get("repos")
    if not isinstance(repos, list) or not repos:
        errors.append("Manifest 'repos' must be a non-empty list")
        return errors

    repo_files_map: dict[str, set[str]] = {}
    for repo in repos:
        if not isinstance(repo, dict):
            errors.append("Each repo entry must be an object")
            continue
        rid = str(repo.get("repo_id") or "")
        if not rid or rid not in FIXTURE_REPOS:
            errors.append(f"Repo entry references unknown repo_id: {rid!r}")
            continue
        files = repo.get("files")
        if not isinstance(files, list) or sorted(files) != sorted(FIXTURE_REPOS[rid].keys()):
            errors.append(f"Repo {rid!r} file list does not match FIXTURE_REPOS definition")
        else:
            repo_files_map[rid] = set(files)
        sha = repo.get("expected_tree_sha256")
        if not isinstance(sha, str) or len(sha) != 64:
            errors.append(f"Repo {rid!r} missing valid 64-hex expected_tree_sha256")

    cases = manifest.get("cases")
    if not isinstance(cases, list) or not cases:
        errors.append("Manifest 'cases' must be a non-empty list")
        return errors

    seen_case_ids: set[str] = set()
    covered_roles: set[str] = set()
    for case in cases:
        if not isinstance(case, dict):
            errors.append("Each case entry must be an object")
            continue
        cid = str(case.get("case_id") or "")
        if not cid or cid in seen_case_ids:
            errors.append(f"Duplicate or missing case_id: {cid!r}")
            continue
        seen_case_ids.add(cid)

        rid = str(case.get("repo_id") or "")
        if rid not in repo_files_map:
            errors.append(f"Case {cid}: unknown repo_id {rid!r}")
            continue
        valid_files = repo_files_map[rid]

        necessary = list(case.get("necessary_files") or [])
        optional = list(case.get("optional_context_files") or [])
        distractors = list(case.get("distractor_files") or [])
        quarantined = list(case.get("excluded_quarantined_files") or [])
        dynamic_deps = list(case.get("dynamic_dependency_files") or [])
        targets = list(case.get("target_files") or [])
        roles_map = case.get("necessary_file_roles") or {}

        if not necessary or not targets:
            errors.append(f"Case {cid}: necessary_files and target_files must be non-empty")
        if not set(targets).issubset(set(necessary)):
            errors.append(f"Case {cid}: target_files must be a subset of necessary_files")
        if not set(dynamic_deps).issubset(set(necessary)):
            errors.append(f"Case {cid}: dynamic_dependency_files must be a subset of necessary_files")

        for bucket_name, bucket in (
            ("necessary_files", necessary),
            ("optional_context_files", optional),
            ("distractor_files", distractors),
            ("excluded_quarantined_files", quarantined),
        ):
            unknown = set(bucket) - valid_files
            if unknown:
                errors.append(f"Case {cid}: {bucket_name} contains unknown files {sorted(unknown)}")

        buckets = [
            ("necessary_files", set(necessary)),
            ("optional_context_files", set(optional)),
            ("distractor_files", set(distractors)),
            ("excluded_quarantined_files", set(quarantined)),
        ]
        for i in range(len(buckets)):
            for j in range(i + 1, len(buckets)):
                overlap = buckets[i][1] & buckets[j][1]
                if overlap:
                    errors.append(
                        f"Case {cid}: overlap between {buckets[i][0]} and {buckets[j][0]}: {sorted(overlap)}"
                    )

        if not isinstance(roles_map, dict) or set(roles_map.keys()) != set(necessary):
            errors.append(f"Case {cid}: necessary_file_roles keys must match necessary_files exactly")
        else:
            for fpath, role in roles_map.items():
                if role not in ALLOWED_NECESSARY_ROLES:
                    errors.append(f"Case {cid}: invalid role {role!r} for {fpath!r}")
                else:
                    covered_roles.add(role)

        has_dyn = case.get("has_dynamic_risk")
        if not isinstance(has_dyn, bool):
            errors.append(f"Case {cid}: has_dynamic_risk must be a boolean")
        elif has_dyn != bool(dynamic_deps):
            errors.append(f"Case {cid}: has_dynamic_risk must match non-empty dynamic_dependency_files")
        if has_dyn and not case.get("dynamic_risk_mechanisms"):
            errors.append(f"Case {cid}: dynamic_risk_mechanisms required when has_dynamic_risk is True")

        if case.get("measured_recall") is not None or case.get("measured_irrelevant_rate") is not None:
            errors.append(f"Case {cid}: unmeasured recall/irrelevant_rate fields must remain null")

    missing_roles = ALLOWED_NECESSARY_ROLES - covered_roles
    if missing_roles:
        errors.append(f"Manifest does not cover all required necessary roles: {sorted(missing_roles)}")
    return errors
