from policy import SCOPE_SEP

def scope_matches(granted: str, requested: str) -> bool:
    return requested == granted or requested.startswith(granted + SCOPE_SEP)
