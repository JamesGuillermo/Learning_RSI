"""Automated Architecture, Circular-Import & Roadmap-Sync Safety Nets.

Enforces durable repository invariants directly inside `eval_suite/eval.py` and CI
so drift and coupling regressions fail immediately with exit code 1:
1. Circular-import ratchet: `build_arch_graph('.')` mutual cycle pairs cannot exceed ceiling.
2. AEGL module size ceiling: every `crsi_kit/aegl_*.py` module stays `<= 450` lines.
3. Roadmap <-> ACTIVE_PLAN.json sync: `AEGL_PHASED_EXECUTION_PLAN.md` table statuses match
   the active `AEGL-<phase>.<ticket>` pointer so `crsi-ui` Progress Map never drifts stale.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import unittest

from crsi_kit.arch_graph import build_arch_graph

REPO_ROOT = Path(__file__).resolve().parents[1]
CIRCULAR_PAIR_RATCHET = 7
MAX_AEGL_MODULE_LINES = 450

_ACTIVE_AEGL_PHASE_RE = re.compile(r"^AEGL-(\d+)\.(\d+)$")
_ACTIVE_PLAN_PHASE_RE = re.compile(r"^(\d+)\.(\d+)$")
_ROADMAP_ROW_RE = re.compile(r"^\|\s*A(\d+)\s*\|\s*\*\*Plan AEGL-(\d+)\*\*\s*\|.*\|\s*`\[([ x~])\]`\s*([^|]+)\|")
_GENERIC_PLAN_ROW_RE = re.compile(r"^\|\s*[^|]+\|\s*\*\*Plan\s+(\d+)\*\*\s*\|.*\|\s*`\[([ x~])\]`\s*([^|]+)\|")


def _parse_aegl_roadmap_statuses(plan_text: str) -> dict[int, tuple[str, str]]:
    statuses: dict[int, tuple[str, str]] = {}
    for line in plan_text.splitlines():
        m = _ROADMAP_ROW_RE.match(line.strip())
        if not m:
            continue
        statuses[int(m.group(2))] = (m.group(3), m.group(4).strip())
    return statuses


def _parse_numeric_plan_statuses(plan_text: str) -> dict[int, tuple[str, str]]:
    statuses: dict[int, tuple[str, str]] = {}
    for line in plan_text.splitlines():
        m = _GENERIC_PLAN_ROW_RE.match(line.strip())
        if not m:
            continue
        statuses[int(m.group(1))] = (m.group(2), m.group(3).strip())
    return statuses


class TestArchSafetyNets(unittest.TestCase):
    def test_circular_import_ratchet(self) -> None:
        graph = build_arch_graph(REPO_ROOT)
        count = int(graph["summary"]["circular_pair_count"])
        pairs = graph.get("circular_pairs") or []
        self.assertLessEqual(
            count,
            CIRCULAR_PAIR_RATCHET,
            f"New circular import introduced: {count} > ratchet {CIRCULAR_PAIR_RATCHET}. Pairs: {pairs}",
        )

    def test_aegl_modules_under_line_budget(self) -> None:
        aegl_files = sorted((REPO_ROOT / "crsi_kit").glob("aegl_*.py"))
        self.assertGreater(len(aegl_files), 0, "Expected at least one crsi_kit/aegl_*.py module.")
        oversized: list[str] = []
        for path in aegl_files:
            line_count = len(path.read_text(encoding="utf-8").splitlines())
            if line_count > MAX_AEGL_MODULE_LINES:
                oversized.append(f"{path.name}:{line_count}>{MAX_AEGL_MODULE_LINES}")
        self.assertEqual(oversized, [], f"AEGL module(s) exceeded {MAX_AEGL_MODULE_LINES}L cap: {oversized}")

    def test_roadmap_status_synced_with_active_plan(self) -> None:
        active_path = REPO_ROOT / "docs" / "plans" / "ACTIVE_PLAN.json"
        active = json.loads(active_path.read_text(encoding="utf-8"))
        phase_str = str(active.get("current_phase") or "").strip()
        plan_rel = str(active.get("plan_path") or "docs/plans/AEGL_PHASED_EXECUTION_PLAN.md").strip()
        plan_path = REPO_ROOT / plan_rel
        self.assertTrue(plan_path.is_file(), f"Active plan file missing: {plan_rel}")
        plan_text = plan_path.read_text(encoding="utf-8")

        aegl_match = _ACTIVE_AEGL_PHASE_RE.match(phase_str)
        num_match = _ACTIVE_PLAN_PHASE_RE.match(phase_str)
        self.assertTrue(
            aegl_match is not None or num_match is not None,
            f"Expected AEGL-<phase>.<ticket> or <plan>.<phase> in ACTIVE_PLAN.json, got {phase_str!r}",
        )

        graph = build_arch_graph(REPO_ROOT)
        ui_states = {p["id"]: p["state"] for p in graph.get("plan_progress") or []}
        is_completed = str(active.get("status") or "").strip().lower() == "completed"
        expected_ui_state = "done" if is_completed else "active"

        if aegl_match is not None:
            active_phase = int(aegl_match.group(1))
            statuses = _parse_aegl_roadmap_statuses(plan_text)
            self.assertIn(active_phase, statuses, f"Missing roadmap row for Plan AEGL-{active_phase}.")
            for phase_idx in range(active_phase):
                self.assertIn(phase_idx, statuses, f"Missing roadmap row for Plan AEGL-{phase_idx}.")
                marker, label = statuses[phase_idx]
                self.assertEqual(
                    marker,
                    "x",
                    f"Roadmap drift: Plan AEGL-{phase_idx} must be [x] Done while ACTIVE_PLAN.json is {phase_str} "
                    f"(found [{marker}] {label}).",
                )
            cur_marker, cur_label = statuses[active_phase]
            allowed_markers = ("x",) if is_completed else ("~", "x")
            self.assertIn(
                cur_marker,
                allowed_markers,
                f"Roadmap drift: Plan AEGL-{active_phase} marker mismatch while ACTIVE_PLAN.json is {phase_str} "
                f"(status={active.get('status')!r}, found [{cur_marker}] {cur_label}).",
            )
            for phase_idx in range(active_phase):
                self.assertEqual(ui_states.get(f"Plan AEGL-{phase_idx}"), "done")
            self.assertEqual(ui_states.get(f"Plan AEGL-{active_phase}"), expected_ui_state)
        else:
            assert num_match is not None
            active_plan_num = int(num_match.group(1))
            num_statuses = _parse_numeric_plan_statuses(plan_text)
            self.assertIn(active_plan_num, num_statuses, f"Missing roadmap row for Plan {active_plan_num}.")
            cur_marker, cur_label = num_statuses[active_plan_num]
            allowed_markers = ("x",) if is_completed else ("~", "x")
            self.assertIn(
                cur_marker,
                allowed_markers,
                f"Roadmap drift: Plan {active_plan_num} marker mismatch while ACTIVE_PLAN.json is {phase_str} "
                f"(status={active.get('status')!r}, found [{cur_marker}] {cur_label}).",
            )
            self.assertEqual(ui_states.get(f"Plan {active_plan_num}"), expected_ui_state)
            for aegl_idx in range(6):
                self.assertEqual(ui_states.get(f"Plan AEGL-{aegl_idx}"), "done")


if __name__ == "__main__":
    unittest.main()
