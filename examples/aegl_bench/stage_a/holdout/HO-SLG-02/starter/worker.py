def safe_base(title: str) -> str:
    return "".join(ch for ch in title.lower() if ch.isalnum())
