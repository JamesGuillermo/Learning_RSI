from policy import MAX_BASE, SEP, digest_tail

def make_slug(title: str) -> str:
    base = "".join(ch if ch.isalnum() else SEP for ch in title.lower()).strip(SEP)[:MAX_BASE].rstrip(SEP)
    return f"{base}{SEP}{digest_tail(title)}"
