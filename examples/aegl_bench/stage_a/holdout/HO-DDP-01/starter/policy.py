WINDOW_SEC = 30
MODE = "HODDP_SUPERSEDE"

def dedup_key(evt: dict) -> tuple[str, str]:
    return (evt["source"], evt["kind"])
