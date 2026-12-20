TRAILER_TAG = "DVCHK_TRAILER"
MOD_BASE = 97

def checksum(items: list[int]) -> int:
    return sum(items) % MOD_BASE
