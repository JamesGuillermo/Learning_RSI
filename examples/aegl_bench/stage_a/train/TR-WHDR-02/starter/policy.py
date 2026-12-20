MIN_WIDTH = 6
PAD_CHAR = "."
HEADER_MARKER = "TRWH_PAD_DOT"

def pad_channel(name: str) -> str:
    return name.ljust(MIN_WIDTH, PAD_CHAR)
