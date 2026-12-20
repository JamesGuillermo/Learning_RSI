import math
QUANTILE = 0.90
TAG = "HOMRL_NEAR_RNK"

def rank_index(n: int) -> int:
    return max(0, math.ceil(QUANTILE * n) - 1)
