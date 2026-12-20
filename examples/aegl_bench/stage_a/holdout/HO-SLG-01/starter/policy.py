import hashlib
SEP = "~"
MAX_BASE = 10
HASH_LEN = 6
MARKER = "HOSLG_HASH6"

def digest_tail(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:HASH_LEN]
