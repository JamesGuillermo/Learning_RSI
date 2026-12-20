def dedup_events(events: list[dict]) -> list[dict]:
    seen = set()
    out = []
    for e in events:
        if e["id"] not in seen:
            seen.add(e["id"])
            out.append(e)
    return out
