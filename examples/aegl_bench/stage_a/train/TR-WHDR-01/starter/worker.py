from policy import FRAME_PREFIX, FIELD_SEP

def encode_header(channel: str, seq: int) -> str:
    return f"{FRAME_PREFIX}:{channel}{FIELD_SEP}{seq}"
