from policy import capped_allowance

def remaining_quota(base: int, used: int) -> int:
    return max(0, capped_allowance(base) - used)
