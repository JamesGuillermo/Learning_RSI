from policy import effective_limit

def in_window(tick: int, start_tick: int, end_tick: int) -> bool:
    return start_tick <= tick < effective_limit(end_tick)
