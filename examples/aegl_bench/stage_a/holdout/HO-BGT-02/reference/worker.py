from policy import CARRY_RATE, MAX_CARRY

def carryover(unused: float) -> float:
    if unused <= 0:
        return 0.0
    return min(MAX_CARRY, round(unused * CARRY_RATE, 2))
