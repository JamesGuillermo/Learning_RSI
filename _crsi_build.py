"""Zero-dependency PEP 517/660 build backend for crsi-kit (stdlib only)."""

from __future__ import annotations

import base64
import hashlib
from pathlib import Path
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parent


def _load_project() -> dict:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return data["project"]


def _dist_info_name(proj: dict) -> str:
    norm = proj["name"].replace("-", "_")
    return f"{norm}-{proj['version']}.dist-info"


def _wheel_name(proj: dict) -> str:
    norm = proj["name"].replace("-", "_")
    return f"{norm}-{proj['version']}-py3-none-any.whl"


def _metadata_text(proj: dict) -> str:
    lines = [
        "Metadata-Version: 2.1",
        f"Name: {proj['name']}",
        f"Version: {proj['version']}",
        f"Summary: {proj.get('description', '')}",
        f"Requires-Python: {proj.get('requires-python', '>=3.11')}",
        "License: MIT",
    ]
    for dep in proj.get("dependencies", []):
        lines.append(f"Requires-Dist: {dep}")
    for extra, deps in (proj.get("optional-dependencies") or {}).items():
        lines.append(f"Provides-Extra: {extra}")
        for dep in deps:
            lines.append(f'Requires-Dist: {dep}; extra == "{extra}"')
    lines.append("")
    return "\n".join(lines)


def _entry_points_text(proj: dict) -> str:
    scripts = proj.get("scripts", {})
    if not scripts:
        return ""
    lines = ["[console_scripts]"]
    for cmd, target in scripts.items():
        lines.append(f"{cmd} = {target}")
    lines.append("")
    return "\n".join(lines)


def _write_wheel(wheel_directory: str, editable: bool) -> str:
    proj = _load_project()
    whl_name = _wheel_name(proj)
    dist_info = _dist_info_name(proj)
    whl_path = Path(wheel_directory) / whl_name

    records: list[tuple[str, str, int]] = []

    def add_bytes(zf: zipfile.ZipFile, arcname: str, payload: bytes) -> None:
        zf.writestr(arcname, payload)
        digest = base64.urlsafe_b64encode(hashlib.sha256(payload).digest()).rstrip(b"=").decode("ascii")
        records.append((arcname, f"sha256={digest}", len(payload)))

    with zipfile.ZipFile(whl_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        if editable:
            add_bytes(zf, "crsi_kit.pth", (str(ROOT) + "\n").encode("utf-8"))
        else:
            pkg_dir = ROOT / "crsi_kit"
            for asset_file in sorted(pkg_dir.rglob("*")):
                if not asset_file.is_file() or "__pycache__" in asset_file.parts:
                    continue
                if asset_file.suffix.lower() not in (".py", ".html", ".css", ".js"):
                    continue
                arcname = asset_file.relative_to(ROOT).as_posix()
                add_bytes(zf, arcname, asset_file.read_bytes())

        add_bytes(zf, f"{dist_info}/METADATA", _metadata_text(proj).encode("utf-8"))
        license_path = ROOT / "LICENSE"
        if not license_path.is_file():
            raise FileNotFoundError(f"Missing required LICENSE file at {license_path}")
        add_bytes(zf, f"{dist_info}/LICENSE", license_path.read_bytes())
        add_bytes(
            zf,
            f"{dist_info}/WHEEL",
            b"Wheel-Version: 1.0\nGenerator: _crsi_build\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        )
        ep = _entry_points_text(proj)
        if ep:
            add_bytes(zf, f"{dist_info}/entry_points.txt", ep.encode("utf-8"))

        record_lines = [f"{name},{h},{size}" for name, h, size in records]
        record_lines.append(f"{dist_info}/RECORD,,")
        zf.writestr(f"{dist_info}/RECORD", ("\n".join(record_lines) + "\n").encode("utf-8"))

    return whl_name


def build_wheel(wheel_directory: str, config_settings=None, metadata_directory=None) -> str:
    return _write_wheel(wheel_directory, editable=False)


def build_editable(wheel_directory: str, config_settings=None, metadata_directory=None) -> str:
    return _write_wheel(wheel_directory, editable=True)
