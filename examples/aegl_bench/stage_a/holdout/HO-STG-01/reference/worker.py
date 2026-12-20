from policy import ALLOWED, BAD_MOVE, NEED_REASON

def check_transition(src: str, dst: str, reason: str) -> str:
    if not reason.strip():
        return NEED_REASON
    return "OK" if dst in ALLOWED.get(src, set()) else BAD_MOVE
