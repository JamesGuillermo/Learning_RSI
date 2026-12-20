BURST_CAP = 5
FLOOR_LABEL = "QWIN_FLOOR_ZERO"

def capped_allowance(base: int) -> int:
    return base + BURST_CAP
