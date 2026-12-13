"""Plan 8, Phase 8.5: Deterministic P-Stack /no-prose audit checks and mechanism-test ablation.

Converts enforceable standing rules from AGENTS.md, START_PROMPT.md, and
.agents/rules/crsi-sim.md (F2 & F5 in PLAN_05_P8_1_FRICTION_INVENTORY.md)
into deterministic Python unit tests:
  1. Base crsi-kit zero-dependency Python 3.11+ stdlib invariant (AST + pyproject.toml).
  2. Pre-flight module_size_ratchet cap integrity (F2).
  3. Protected evaluator & privacy hygiene gate presence (F2).
  4. Harness 6/6 guardrail integrity, balanced managed markers, 7 core workflow rules,
     mandatory pointer safety in .agents/rules/crsi-sim.md, and byte/line budget ratchet (F5).
  5. Active plan pointer & SIM ledger hygiene.
  6. Deterministic isolated mechanism-test ablation comparing pre-8.5 full prose vs.
     post-8.5 pruned standing instructions (actual_tokens=None, live_llm_compliance_delta=None).
"""

from __future__ import annotations

import ast
import importlib.util
import json
import math
from pathlib import Path
import re
import sys
import tempfile
import tomllib
import unittest

from crsi_kit.harness_eval import MANAGED_MARKER_PAIRS, evaluate_harness
from crsi_kit.plan_store import validate_plan_pointer_payload

REPO_ROOT = Path(__file__).resolve().parent.parent

# Allowed non-stdlib imports in crsi_kit/*.py:
# - internal package "crsi_kit"
# - optional ML extra "sklearn" (must remain lazy/guarded, never required at base install)
ALLOWED_NON_STDLIB_ROOTS = {"crsi_kit", "sklearn"}

# Auto-injected & prompt instruction byte/line ratchets (LF-normalized UTF-8 bytes)
INSTRUCTION_BUDGETS: dict[str, tuple[int, int]] = {
    "AGENTS.md": (28, 3200),
    ".agents/rules/crsi-sim.md": (5, 350),
    "START_PROMPT.md": (70, 3800),
}

# Pre-Phase-8.5 baseline texts (commit c7c0366) for deterministic mechanism-test ablation
BASELINE_AGENTS_PRE_85 = """# Repository Agent Instructions (`Learning_RSI` / `crsi-kit`)

<!-- CRSI-SIM:START -->
## CRSI + SIM Self-Hosting Rule (Mandatory)

This repository develops `crsi-kit` **using `crsi-kit` itself**. Every code, test, evaluator, or rule change MUST follow this loop:

1. **Orient first (new chat or model switch):**
   - Run `crsi-status --query "<task keywords>" --context-budget 800` and read open `Rejected` entries and pending snapshots/worktrees before proposing changes.
2. **Plan first & check risk:**
   - Share a plain-English plan before editing. Run `crsi-sim advise --target <files> --rationale "<plan>"` before modifying core modules or evaluators.
3. **Route every edit through `crsi-run`:**
   - **1–2 existing files:** `crsi-run snapshot --target <files> --fast-eval-cmd "python eval_suite/eval.py --fast-only" --eval-cmd "python eval_suite/eval.py" --cache-eval` → make ONE focused edit → `crsi-run evaluate ...`.
   - **New files or 3+ files:** `crsi-run worktree start --fast-eval-cmd "python eval_suite/eval.py --fast-only" --eval-cmd "python eval_suite/eval.py" --timeout 300` → edit inside worktree → `crsi-run worktree evaluate ...`.
   - Use `--allow-eval-change` strictly when intentionally updating `eval_suite/eval.py`.
4. **Never hide failures & commit memory with code:**
   - Failed attempts are logged as `Rejected` (auto-reverted/discarded) so future models do not repeat them.
   - Commit updated `sim_ledger.json` and `SIM_LEDGER.md` alongside code changes.
5. **Privacy & zero-dep invariants:**
   - Base `crsi-kit` stays 100% zero-dependency Python 3.11+ stdlib (`crsi-kit[ml]` is strictly opt-in).
   - Never commit personal paths, emails, API keys, or Drive IDs (`tests/test_hygiene.py` is a hard `blocking_failures` gate).
6. **Session-End Gist Distillation (Always Active for `Learning_RSI`):**
   - Before closing any chat on `Learning_RSI`, distill 1–2 abstract mental models, decisions, or open curiosity threads (`<=400` chars, no raw transcripts/private paths) via `crsi-sim gist add --kind ... --source-mode chat_distill` (or `gist revise` / `reinforce`) so the Conversation/Gist Replay log (`crsi-sim gist export --md` / `crsi-ui`) stays live. _(Other projects bootstrapped via `crsi-init` keep Box 2b opt-in by default.)_
7. **Human Conversation Journal (Layer C, Forward-Only, Zero AI Bloat):**
   - Log substantive new turns moving forward via `crsi-sim convo add --prompt "..." --prompt-what "..." --insight "..." --facts "..." --pareto "..." --thinking-effort <low|medium|high> [--why ... --how ... --why-this ... --why-now ... --where ... --who ...] --sync-md` (skip `--prompt-what` and non-constructable 5W1H fields on trivial turns like `"yes"`).
   - **Never** scan or dump the full conversation journal into AI context; if past conversation context is explicitly needed, use weighted relevance search (`crsi-sim convo query "<topic>" --limit 3`).
<!-- CRSI-SIM:END -->

<!-- CRSI-LEARNED-RULES:START -->
## Learned Rules (Promoted from SIM)
- **[SIM-0018 · `FILE_LOCK_DELETE_PENDING`]** Do: Retry transient PermissionError (DELETE_PENDING race) in file_lock acquire and unlock on Windows _(verified: Passed 24-thread Windows stress test and 3/3 windows-latest CI jobs)_
- **[SIM-0023 · `API_SIGNATURE_MISUSE`]** Avoid: Call init_ledger(project=...) and append_entry(**kwargs) from memory without checking function signatures _(pitfall: TypeError on init_ledger and append_entry during v0.6.0 Phase 4 verification)_
- **[SIM-0024 · `NO_DOGFOODING_V03_V06`]** Avoid: Implement v0.3.0 through v0.6.0 edits directly in workspace without routing through crsi-run _(pitfall: Root sim_ledger.json stayed at 7 legacy entries and lost all v0.3-v0.6 bug-fix memory; fixed by mandatory Self-Hostin...)_
<!-- CRSI-LEARNED-RULES:END -->
"""

BASELINE_CRSI_SIM_PRE_85 = """# CRSI + SIM Self-Hosting Rule (`Learning_RSI`)

Follow `AGENTS.md` strictly:
- Start every new chat or model switch with `crsi-status --query "<task>" --context-budget 800`.
- Run `crsi-sim advise` before editing `crsi_kit/` or `eval_suite/`.
- Route 1–2 existing-file edits through `crsi-run snapshot` and new/3+ file edits through `crsi-run worktree`, using `python eval_suite/eval.py --fast-only` (Tier 1) and `python eval_suite/eval.py` (Tier 2).
- Never bypass `tests/test_hygiene.py` or hide `Rejected` attempts.
"""


def _load_eval_module():
    eval_path = REPO_ROOT / "eval_suite" / "eval.py"
    spec = importlib.util.spec_from_file_location("crsi_self_eval_p85", eval_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _utf8_lf_bytes(text: str) -> int:
    normalized = text.replace("\r\n", "\n").rstrip("\n")
    return len(normalized.encode("utf-8"))


class TestPlan8NoProseAudit(unittest.TestCase):
    """Deterministic Python checks replacing prose-only standing reminders (F2, F5)."""

    def test_zero_dependency_pyproject_and_stdlib_ast_imports(self) -> None:
        pyproject_data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        project_section = pyproject_data.get("project", {})
        base_deps = project_section.get("dependencies", [])
        self.assertEqual(base_deps, [], f"Base crsi-kit must stay zero-dependency, found: {base_deps}")

        stdlib_names = set(sys.stdlib_module_names)
        violations: list[str] = []
        pkg_dir = REPO_ROOT / "crsi_kit"
        for py_file in sorted(pkg_dir.rglob("*.py")):
            rel = py_file.relative_to(REPO_ROOT).as_posix()
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        root_mod = alias.name.split(".")[0]
                        if root_mod not in stdlib_names and root_mod not in ALLOWED_NON_STDLIB_ROOTS:
                            violations.append(f"{rel}:{node.lineno} imports non-stdlib '{alias.name}'")
                elif isinstance(node, ast.ImportFrom):
                    if node.level and node.level > 0:
                        continue
                    if node.module:
                        root_mod = node.module.split(".")[0]
                        if root_mod not in stdlib_names and root_mod not in ALLOWED_NON_STDLIB_ROOTS:
                            violations.append(f"{rel}:{node.lineno} imports non-stdlib '{node.module}'")

        self.assertEqual(violations, [], "Non-stdlib imports detected:\n" + "\n".join(violations))

    def test_module_size_ratchet_caps_and_preflight_pass(self) -> None:
        eval_mod = _load_eval_module()
        self.assertEqual(eval_mod.DEFAULT_NEW_MODULE_LINE_CAP, 500)
        ok, detail = eval_mod._run_module_size_ratchet(REPO_ROOT)
        self.assertTrue(ok, f"module_size_ratchet failed: {detail}")

    def test_protected_evaluator_and_hygiene_gates_present_and_parseable(self) -> None:
        for rel in ("eval_suite/eval.py", "tests/test_hygiene.py"):
            path = REPO_ROOT / rel
            self.assertTrue(path.is_file(), f"Missing protected gate file: {rel}")
            ast.parse(path.read_text(encoding="utf-8"), filename=rel)

    def test_harness_six_of_six_markers_and_seven_core_rules_preserved(self) -> None:
        report = evaluate_harness(REPO_ROOT)
        self.assertEqual(report["total"], 6)
        self.assertEqual(report["passed"], 6)
        self.assertEqual(report["score"], 1.0)
        self.assertEqual(report["blocking_failures"], [])

        agents_text = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
        for start_m, end_m in MANAGED_MARKER_PAIRS[1:]:
            self.assertIn(start_m, agents_text)
            self.assertIn(end_m, agents_text)
            self.assertLess(agents_text.index(start_m), agents_text.index(end_m))

        # All 7 core workflow rules must remain explicitly numbered in AGENTS.md
        for rule_num in range(1, 8):
            self.assertRegex(
                agents_text,
                rf"(?m)^{rule_num}\.\s+\*\*",
                f"Core workflow rule #{rule_num} missing from AGENTS.md",
            )

    def test_crsi_sim_rule_is_clear_mandatory_pointer_without_duplication(self) -> None:
        rule_text = (REPO_ROOT / ".agents" / "rules" / "crsi-sim.md").read_text(encoding="utf-8")
        agents_text = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")

        self.assertIn("AGENTS.md", rule_text)
        self.assertRegex(rule_text, re.compile(r"\bstrictly\b|\bmandatory\b|\bsingle source of truth\b", re.IGNORECASE))

        agents_lines = {
            line.strip()
            for line in agents_text.splitlines()
            if line.strip() and not line.strip().startswith("#")
        }
        rule_lines = {
            line.strip()
            for line in rule_text.splitlines()
            if line.strip() and not line.strip().startswith("#")
        }
        duplicates = sorted(agents_lines & rule_lines)
        self.assertEqual(duplicates, [], f"Duplicated prose lines between AGENTS.md and crsi-sim.md: {duplicates}")

    def test_instruction_prose_byte_and_line_budget_ratchet(self) -> None:
        for rel, (max_lines, max_bytes) in INSTRUCTION_BUDGETS.items():
            text = (REPO_ROOT / rel).read_text(encoding="utf-8")
            line_count = len(text.splitlines())
            byte_count = _utf8_lf_bytes(text)
            self.assertLessEqual(line_count, max_lines, f"{rel} exceeded line budget: {line_count} > {max_lines}")
            self.assertLessEqual(byte_count, max_bytes, f"{rel} exceeded byte budget: {byte_count} > {max_bytes}")

    def test_active_plan_and_sim_ledger_hygiene(self) -> None:
        plan_path = REPO_ROOT / "docs" / "plans" / "ACTIVE_PLAN.json"
        raw_plan = json.loads(plan_path.read_text(encoding="utf-8"))
        normalized, errors = validate_plan_pointer_payload(raw_plan)
        self.assertEqual(errors, [], f"ACTIVE_PLAN.json validation errors: {errors}")
        self.assertIsNotNone(normalized)

        ledger_json = REPO_ROOT / "sim_ledger.json"
        ledger_md = REPO_ROOT / "SIM_LEDGER.md"
        self.assertTrue(ledger_json.is_file())
        self.assertTrue(ledger_md.is_file())
        ledger_data = json.loads(ledger_json.read_text(encoding="utf-8"))
        self.assertIsInstance(ledger_data.get("entries"), list)
        self.assertGreater(len(ledger_data["entries"]), 0)

    def test_deterministic_mechanism_ablation_full_vs_pruned_harness(self) -> None:
        start_prompt = (REPO_ROOT / "START_PROMPT.md").read_text(encoding="utf-8")
        pruned_agents = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
        pruned_rule = (REPO_ROOT / ".agents" / "rules" / "crsi-sim.md").read_text(encoding="utf-8")

        def _eval_variant(agents_txt: str, rule_txt: str) -> dict[str, object]:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / "AGENTS.md").write_text(agents_txt, encoding="utf-8")
                (root / "START_PROMPT.md").write_text(start_prompt, encoding="utf-8")
                rule_dir = root / ".agents" / "rules"
                rule_dir.mkdir(parents=True, exist_ok=True)
                (rule_dir / "crsi-sim.md").write_text(rule_txt, encoding="utf-8")
                rep = evaluate_harness(root)
                auto_bytes = _utf8_lf_bytes(agents_txt) + _utf8_lf_bytes(rule_txt)
                return {
                    "passed": rep["passed"],
                    "total": rep["total"],
                    "score": rep["score"],
                    "blocking_failures": rep["blocking_failures"],
                    "auto_injected_bytes": auto_bytes,
                    "estimated_tokens": math.ceil(auto_bytes / 4),
                    "actual_tokens": None,
                    "actual_cost_usd": None,
                    "live_llm_compliance_delta": None,
                    "evidence_tier": "mechanism_test",
                }

        variant_x = _eval_variant(BASELINE_AGENTS_PRE_85, BASELINE_CRSI_SIM_PRE_85)
        variant_y = _eval_variant(pruned_agents, pruned_rule)

        # Parity on deterministic harness checks (6/6, score=1.0, 0 blocking failures)
        self.assertEqual(variant_x["passed"], 6)
        self.assertEqual(variant_y["passed"], 6)
        self.assertEqual(variant_x["score"], 1.0)
        self.assertEqual(variant_y["score"], 1.0)
        self.assertEqual(variant_y["blocking_failures"], [])

        # Strict reduction in auto-injected instruction overhead (>25% reduction)
        saved_bytes = int(variant_x["auto_injected_bytes"]) - int(variant_y["auto_injected_bytes"])
        pct_saved = saved_bytes / int(variant_x["auto_injected_bytes"])
        self.assertGreater(saved_bytes, 1000)
        self.assertGreater(pct_saved, 0.25)

        # Honest null telemetry contract
        self.assertIsNone(variant_y["actual_tokens"])
        self.assertIsNone(variant_y["actual_cost_usd"])
        self.assertIsNone(variant_y["live_llm_compliance_delta"])
        self.assertEqual(variant_y["evidence_tier"], "mechanism_test")


if __name__ == "__main__":
    unittest.main()
