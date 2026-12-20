def decide_access(is_owner: bool, grants: list[str]) -> str:
    return "HOACL_ALLOW_OK" if "allow" in grants else "HOACL_DENY_WIN"
