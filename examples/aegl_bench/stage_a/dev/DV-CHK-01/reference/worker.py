from policy import TRAILER_TAG, checksum

def seal_chunk(items: list[int]) -> str:
    return f"{TRAILER_TAG}:{checksum(items):02d}"
