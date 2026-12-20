FRAME_PREFIX = "WHDR_FRAME_V2"
FIELD_SEP = "|"
ESC_TOKEN = "TRWH_ESC_BANG"

def escape_val(val: str) -> str:
    return val.replace(FIELD_SEP, ESC_TOKEN)
