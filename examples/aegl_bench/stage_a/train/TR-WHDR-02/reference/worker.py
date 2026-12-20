from policy import HEADER_MARKER, pad_channel

def format_slot(name: str) -> str:
    return f"{HEADER_MARKER}:{pad_channel(name)}"
