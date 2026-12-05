"""Per-account cloud profile management stored outside Git repositories (~/.crsi/profiles.json)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from crsi_kit.sim_store import resolve_home_dir

PROFILES_REL_PATH = Path(".crsi") / "profiles.json"


def profiles_path(home_dir: str | Path | None = None) -> Path:
    base = resolve_home_dir(home_dir)
    return base / PROFILES_REL_PATH


def load_profiles(home_dir: str | Path | None = None) -> dict[str, Any]:
    path = profiles_path(home_dir)
    if not path.exists():
        return {"active_profile": None, "profiles": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    data.setdefault("active_profile", None)
    data.setdefault("profiles", {})
    return data


def _write_profiles(data: dict[str, Any], home_dir: str | Path | None = None) -> Path:
    path = profiles_path(home_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def save_profile(
    name: str,
    account: str = "",
    drive_folder_id: str = "",
    sim_master_ledger_id: str = "",
    sim_playbook_id: str = "",
    set_active: bool = True,
    home_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Create or update a named cloud profile under ~/.crsi/profiles.json."""
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Profile name cannot be empty.")

    data = load_profiles(home_dir)
    existing = data["profiles"].get(clean_name, {})
    profile = {
        "name": clean_name,
        "account": account or existing.get("account", ""),
        "drive_folder_id": drive_folder_id or existing.get("drive_folder_id", ""),
        "sim_master_ledger_id": sim_master_ledger_id or existing.get("sim_master_ledger_id", ""),
        "sim_playbook_id": sim_playbook_id or existing.get("sim_playbook_id", ""),
    }
    data["profiles"][clean_name] = profile
    if set_active or not data.get("active_profile"):
        data["active_profile"] = clean_name
    _write_profiles(data, home_dir)
    return profile


def use_profile(name: str, home_dir: str | Path | None = None) -> dict[str, Any]:
    """Switch the active cloud profile."""
    data = load_profiles(home_dir)
    if name not in data["profiles"]:
        raise KeyError(f"Profile '{name}' does not exist.")
    data["active_profile"] = name
    _write_profiles(data, home_dir)
    return data["profiles"][name]


def get_active_profile(
    name: str | None = None,
    home_dir: str | Path | None = None,
) -> dict[str, Any] | None:
    """Return the requested or active profile, or None if unconfigured."""
    data = load_profiles(home_dir)
    target = name or data.get("active_profile")
    if not target:
        return None
    return data["profiles"].get(target)


def list_profiles(home_dir: str | Path | None = None) -> dict[str, Any]:
    return load_profiles(home_dir)


def import_from_cloud_config(
    config_path: str | Path,
    profile_name: str = "personal",
    set_active: bool = True,
    home_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Import a legacy crsi_cloud_config.json into ~/.crsi/profiles.json."""
    cfg = json.loads(Path(config_path).read_text(encoding="utf-8"))
    return save_profile(
        name=profile_name,
        account=str(cfg.get("account", "")),
        drive_folder_id=str(cfg.get("drive_folder_id", "")),
        sim_master_ledger_id=str(cfg.get("sim_master_ledger_id", "")),
        sim_playbook_id=str(cfg.get("sim_playbook_id", "")),
        set_active=set_active,
        home_dir=home_dir,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage per-account CRSI cloud profiles.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_add = sub.add_parser("add", help="Add or update a cloud profile")
    p_add.add_argument("name")
    p_add.add_argument("--account", default="")
    p_add.add_argument("--folder-id", default="")
    p_add.add_argument("--sheet-id", default="")
    p_add.add_argument("--doc-id", default="")

    p_use = sub.add_parser("use", help="Switch active profile")
    p_use.add_argument("name")

    p_imp = sub.add_parser("import", help="Import from crsi_cloud_config.json")
    p_imp.add_argument("config_path")
    p_imp.add_argument("--name", default="personal")

    sub.add_parser("list", help="List all profiles")
    args = parser.parse_args(argv)

    if args.command == "add":
        prof = save_profile(
            args.name,
            account=args.account,
            drive_folder_id=args.folder_id,
            sim_master_ledger_id=args.sheet_id,
            sim_playbook_id=args.doc_id,
        )
        print(json.dumps(prof, indent=2))
        return 0
    if args.command == "use":
        print(json.dumps(use_profile(args.name), indent=2))
        return 0
    if args.command == "import":
        print(json.dumps(import_from_cloud_config(args.config_path, profile_name=args.name), indent=2))
        return 0
    if args.command == "list":
        print(json.dumps(list_profiles(), indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
