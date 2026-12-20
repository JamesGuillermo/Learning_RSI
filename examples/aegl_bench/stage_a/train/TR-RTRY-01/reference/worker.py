from policy import BACKOFF_TABLE, TERMINAL_SENTINEL

def next_delay(attempt: int) -> int:
    if attempt < 0 or attempt >= len(BACKOFF_TABLE):
        return TERMINAL_SENTINEL
    return BACKOFF_TABLE[attempt]
