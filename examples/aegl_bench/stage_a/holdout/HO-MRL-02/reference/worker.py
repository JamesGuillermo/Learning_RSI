from policy import rank_index

def p90(values: list[float]) -> float:
    s = sorted(values)
    return s[rank_index(len(s))]
