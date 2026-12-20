def scope_matches(granted: str, requested: str) -> bool:
    return requested.startswith(granted)
