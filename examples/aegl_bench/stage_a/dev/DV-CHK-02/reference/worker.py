from policy import CHUNK_SIZE, TAIL_PAD

def chunk_items(items: list[str]) -> list[list[str]]:
    out = [list(items[i:i + CHUNK_SIZE]) for i in range(0, len(items), CHUNK_SIZE)]
    if out and len(out[-1]) < CHUNK_SIZE:
        out[-1].extend([TAIL_PAD] * (CHUNK_SIZE - len(out[-1])))
    return out
