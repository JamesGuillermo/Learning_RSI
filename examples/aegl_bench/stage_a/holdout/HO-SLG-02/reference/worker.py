from policy import EMPTY_SLUG

def safe_base(title: str) -> str:
    base = "".join(ch for ch in title.lower() if ch.isalnum())
    return base if base else EMPTY_SLUG
