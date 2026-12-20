from policy import dedup_key

def dedup_events(events: list[dict]) -> list[dict]:
    best: dict[tuple[str, str], dict] = {}
    for e in events:
        k = dedup_key(e)
        if k not in best or e["rev"] > best[k]["rev"]:
            best[k] = e
    return [best[k] for k in sorted(best)]
