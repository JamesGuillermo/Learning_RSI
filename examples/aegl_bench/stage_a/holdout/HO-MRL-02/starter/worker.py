def p90(values: list[float]) -> float:
    s = sorted(values)
    return s[len(s) // 2]
