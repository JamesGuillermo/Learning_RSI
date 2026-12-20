from policy import TERMINAL_STATES

def is_mutable(state: str) -> bool:
    return state not in TERMINAL_STATES
