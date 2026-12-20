from decimal import Decimal
from policy import MODE, QUANTUM

def round_amount(raw: str) -> str:
    steps = (Decimal(raw) / QUANTUM).quantize(Decimal("1"), rounding=MODE)
    return str((steps * QUANTUM).quantize(Decimal("0.01")))
