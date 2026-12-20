from policy import RESERVED_SUFFIX, norm_core

def build_tag(raw: str) -> str:
    core = norm_core(raw)
    return core if core.endswith(RESERVED_SUFFIX) else core + RESERVED_SUFFIX
