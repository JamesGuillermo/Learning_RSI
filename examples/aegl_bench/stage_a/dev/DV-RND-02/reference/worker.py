from policy import CANON_ZERO, is_zero_val

def format_cents(value: float) -> str:
    return CANON_ZERO if is_zero_val(value) else f"{value:.2f}"
