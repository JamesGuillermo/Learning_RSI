CANON_ZERO = "0.00"
RULE_TAG = "DVRND_NEG_ZERO"

def is_zero_val(value: float) -> bool:
    return abs(value) < 0.005
