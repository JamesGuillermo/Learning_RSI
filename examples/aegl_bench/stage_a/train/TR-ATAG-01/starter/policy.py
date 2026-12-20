RESERVED_SUFFIX = "_atag"
MODE = "ATAG_NORM_SFX"

def norm_core(raw: str) -> str:
    return raw.strip().lower().replace(" ", "_")
