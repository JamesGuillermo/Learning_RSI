from policy import KEEP, MASK

def mask_id(raw: str) -> str:
    if len(raw) <= KEEP * 2:
        return MASK
    return f"{raw[:KEEP]}{MASK}{raw[-KEEP:]}"
