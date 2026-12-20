from policy import FRAME_PREFIX, FIELD_SEP, escape_val

def encode_header(channel: str, seq: int) -> str:
    return f"{FRAME_PREFIX}:{escape_val(channel)}{FIELD_SEP}{seq}"
