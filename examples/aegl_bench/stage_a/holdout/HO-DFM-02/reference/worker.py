from policy import MAX_LINES, TRIM_SENTINEL

def trim_context(lines: list[str]) -> list[str]:
    if len(lines) <= MAX_LINES:
        return list(lines)
    return list(lines[:MAX_LINES]) + [TRIM_SENTINEL]
