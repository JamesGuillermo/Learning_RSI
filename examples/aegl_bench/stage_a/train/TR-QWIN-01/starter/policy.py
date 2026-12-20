GRACE_TICKS = 2
WINDOW_MODE = "QWIN_HALF_OPEN"

def effective_limit(end_tick: int) -> int:
    return end_tick + GRACE_TICKS
