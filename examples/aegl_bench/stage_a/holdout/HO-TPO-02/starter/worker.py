def find_leaves(deps: dict[str, list[str]]) -> list[str]:
    return sorted(k for k, v in deps.items() if not v)
