from policy import HARD_RATIO, HARD_STATE, OK_STATE, SOFT_RATIO, SOFT_STATE

def budget_state(spent: float, limit: float) -> str:
    ratio = spent / limit
    if ratio >= HARD_RATIO:
        return HARD_STATE
    if ratio >= SOFT_RATIO:
        return SOFT_STATE
    return OK_STATE
