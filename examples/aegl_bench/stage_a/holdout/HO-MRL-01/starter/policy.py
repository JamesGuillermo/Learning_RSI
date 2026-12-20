import math
TAG = "HOMRL_NAN_POIS"

def is_bad(val: float | None) -> bool:
    return val is None or not math.isfinite(val)
