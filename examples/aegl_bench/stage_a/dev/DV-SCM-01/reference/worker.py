def opt_int(val: object) -> int | None:
    if val is None:
        return None
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError("DVSCM_BOOL_NO")
    return val
