from policy import is_bad

def rollup_mean(values: list[float | None]) -> float | None:
    if not values or any(is_bad(v) for v in values):
        return None
    return round(sum(float(v) for v in values if v is not None) / len(values), 4)
