def chunk_items(items: list[str]) -> list[list[str]]:
    return [items[i:i + 2] for i in range(0, len(items), 2)]
