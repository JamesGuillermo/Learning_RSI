"""Plan 11, Phase 11.5 — CI, License & Supply-Chain Audit verification tests.

Verifies:
1. Least-privilege GitHub Actions workflow permissions (`contents: read` only),
   40-char commit-SHA action pinning, job timeouts, OS/Python 3.11-3.13 matrix,
   and zero-dependency core installation.
2. MIT license file presence, zero core runtime dependencies in `pyproject.toml`,
   and permissive optional `[ml]` dependency allowlist.
3. 100% Python 3.11+ stdlib AST import purity across `crsi_kit/**/*.py`
   (allowing only the guarded optional `sklearn` import in `ml_advisor.py`).
4. `_crsi_build.py` standard and editable wheel packaging with byte-for-byte
   `LICENSE` bundling and valid PEP 427 `RECORD` SHA-256 digests.
"""

from __future__ import annotations

import ast
import base64
import hashlib
import importlib.util
from pathlib import Path
import re
import sys
import tempfile
import tomllib
import unittest
import zipfile

REPO_ROOT = Path(__file__).resolve().parent.parent
CI_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"
PYPROJECT = REPO_ROOT / "pyproject.toml"
LICENSE_FILE = REPO_ROOT / "LICENSE"
BUILD_BACKEND = REPO_ROOT / "_crsi_build.py"

ALLOWED_OPTIONAL_DEPS: dict[str, set[str]] = {
    "ml": {"scikit-learn"},
}

ALLOWED_NON_STDLIB_IMPORTS: dict[str, set[str]] = {
    "crsi_kit/ml_advisor.py": {"sklearn"},
}

USES_RE = re.compile(r"^\s*-?\s*uses:\s*([^\s#]+)", re.MULTILINE)
SHA_PIN_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/.+)?@[0-9a-f]{40}$")


def _load_build_module():
    spec = importlib.util.spec_from_file_location("_crsi_build_audit", BUILD_BACKEND)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _parse_pkg_name(req: str) -> str:
    return re.split(r"[<>=!~;\s\[]", req.strip(), maxsplit=1)[0].lower()


def _verify_wheel_record_and_license(
    test_case: unittest.TestCase,
    whl_path: Path,
    expected_license_bytes: bytes,
    dist_info: str,
) -> list[str]:
    with zipfile.ZipFile(whl_path, "r") as zf:
        names = zf.namelist()
        license_arc = f"{dist_info}/LICENSE"
        record_arc = f"{dist_info}/RECORD"

        test_case.assertIn(license_arc, names, f"Missing {license_arc} in {whl_path.name}")
        test_case.assertIn(record_arc, names, f"Missing {record_arc} in {whl_path.name}")
        test_case.assertEqual(
            zf.read(license_arc),
            expected_license_bytes,
            f"{license_arc} bytes differ from root LICENSE",
        )

        record_lines = [
            line for line in zf.read(record_arc).decode("utf-8").splitlines() if line.strip()
        ]
        record_map: dict[str, tuple[str, str]] = {}
        for line in record_lines:
            parts = line.split(",")
            test_case.assertEqual(len(parts), 3, f"Malformed PEP 427 RECORD row: {line!r}")
            record_map[parts[0]] = (parts[1], parts[2])

        test_case.assertEqual(
            record_map.get(record_arc),
            ("", ""),
            "PEP 427 requires RECORD itself to have empty hash and size",
        )

        for name in names:
            if name == record_arc:
                continue
            test_case.assertIn(name, record_map, f"Archive member {name} missing from RECORD")
            digest_str, size_str = record_map[name]
            payload = zf.read(name)
            expected_digest = (
                "sha256="
                + base64.urlsafe_b64encode(hashlib.sha256(payload).digest())
                .rstrip(b"=")
                .decode("ascii")
            )
            test_case.assertEqual(
                digest_str,
                expected_digest,
                f"SHA-256 mismatch in RECORD for {name}",
            )
            test_case.assertEqual(
                size_str,
                str(len(payload)),
                f"Byte size mismatch in RECORD for {name}",
            )

        return names


class TestPlan11CILicenseSupplyChainAudit(unittest.TestCase):
    def test_ci_workflow_least_privilege_permissions_and_timeouts(self) -> None:
        text = CI_WORKFLOW.read_text(encoding="utf-8")
        self.assertRegex(
            text,
            r"(?m)^permissions:\s*\r?\n\s+contents:\s*read\s*$",
            "ci.yml must declare top-level least-privilege 'permissions: contents: read'",
        )
        self.assertNotRegex(
            text,
            r"(?i):\s*(write|write-all)\b",
            "ci.yml must not grant write permissions",
        )
        for forbidden_scope in ("id-token", "packages", "deployments", "security-events"):
            self.assertNotIn(
                f"{forbidden_scope}:",
                text,
                f"ci.yml should not request {forbidden_scope} permission",
            )
        timeouts = re.findall(r"(?m)^\s{4}timeout-minutes:\s*(\d+)\s*$", text)
        self.assertGreaterEqual(
            len(timeouts),
            3,
            "All 3 CI jobs (test, optional-ml, lint-and-coverage) must declare timeout-minutes",
        )

    def test_ci_workflow_actions_pinned_to_commit_shas(self) -> None:
        text = CI_WORKFLOW.read_text(encoding="utf-8")
        uses_refs = USES_RE.findall(text)
        self.assertGreaterEqual(len(uses_refs), 7, "Expected GitHub Actions uses: entries in ci.yml")
        unpinned = [ref for ref in uses_refs if not SHA_PIN_RE.match(ref)]
        self.assertEqual(
            unpinned,
            [],
            f"All GitHub Actions must be pinned to 40-char commit SHAs; found: {unpinned}",
        )

    def test_ci_workflow_matrix_and_zero_dep_core_install(self) -> None:
        text = CI_WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("os: [ubuntu-latest, windows-latest]", text)
        self.assertIn('python-version: ["3.11", "3.12", "3.13"]', text)
        self.assertIn("python -m pip install --no-deps --no-build-isolation -e .", text)

    def test_pyproject_license_and_zero_core_dependencies(self) -> None:
        lic_text = LICENSE_FILE.read_text(encoding="utf-8")
        self.assertIn("MIT License", lic_text)
        self.assertIn("Permission is hereby granted, free of charge", lic_text)

        data = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
        build_sys = data.get("build-system", {})
        self.assertEqual(build_sys.get("requires"), [])
        self.assertEqual(build_sys.get("build-backend"), "_crsi_build")

        proj = data.get("project", {})
        self.assertEqual(proj.get("requires-python"), ">=3.11")
        self.assertEqual(proj.get("license"), {"text": "MIT"})
        self.assertEqual(
            proj.get("dependencies", []),
            [],
            "Base crsi-kit must have zero core runtime dependencies",
        )

        opt = proj.get("optional-dependencies", {})
        self.assertEqual(set(opt.keys()), set(ALLOWED_OPTIONAL_DEPS.keys()))
        for extra, reqs in opt.items():
            pkg_names = {_parse_pkg_name(r) for r in reqs}
            self.assertEqual(
                pkg_names,
                ALLOWED_OPTIONAL_DEPS[extra],
                f"Unexpected optional dependency in [{extra}]: {pkg_names}",
            )

    def test_crsi_kit_ast_stdlib_purity(self) -> None:
        stdlib = sys.stdlib_module_names
        violations: list[str] = []
        for py_file in sorted((REPO_ROOT / "crsi_kit").rglob("*.py")):
            rel = py_file.relative_to(REPO_ROOT).as_posix()
            allowed = ALLOWED_NON_STDLIB_IMPORTS.get(rel, set())
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        root = alias.name.split(".")[0]
                        if root not in stdlib and root != "crsi_kit" and root not in allowed:
                            violations.append(f"{rel}: import {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    root = node.module.split(".")[0]
                    if root not in stdlib and root != "crsi_kit" and root not in allowed:
                        violations.append(f"{rel}: from {node.module} import ...")
        self.assertEqual(
            violations,
            [],
            "Disallowed non-stdlib imports found in crsi_kit:\n" + "\n".join(violations),
        )

    def test_wheel_and_editable_wheel_bundle_license_and_valid_record(self) -> None:
        build_mod = _load_build_module()
        proj = build_mod._load_project()
        dist_info = build_mod._dist_info_name(proj)
        expected_license = LICENSE_FILE.read_bytes()

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            std_dir = tmp_path / "std"
            std_dir.mkdir()
            std_whl = std_dir / build_mod.build_wheel(str(std_dir))
            std_names = _verify_wheel_record_and_license(self, std_whl, expected_license, dist_info)

            expected_assets = sorted(
                p.relative_to(REPO_ROOT).as_posix()
                for p in (REPO_ROOT / "crsi_kit").rglob("*")
                if p.is_file()
                and "__pycache__" not in p.parts
                and p.suffix.lower() in (".py", ".html", ".css", ".js")
            )
            missing_assets = [a for a in expected_assets if a not in std_names]
            self.assertEqual(
                missing_assets,
                [],
                f"Standard wheel missing crsi_kit runtime assets: {missing_assets[:5]}",
            )

            ed_dir = tmp_path / "ed"
            ed_dir.mkdir()
            ed_whl = ed_dir / build_mod.build_editable(str(ed_dir))
            ed_names = _verify_wheel_record_and_license(self, ed_whl, expected_license, dist_info)
            self.assertIn("crsi_kit.pth", ed_names)


if __name__ == "__main__":
    unittest.main()
