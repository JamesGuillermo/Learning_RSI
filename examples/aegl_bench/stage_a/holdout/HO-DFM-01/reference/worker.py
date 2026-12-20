from policy import CLOSE_MARK, OPEN_MARK

def hunk_header(start_idx: int, count: int) -> str:
    return f"{OPEN_MARK}{start_idx + 1}+{count}{CLOSE_MARK}"
