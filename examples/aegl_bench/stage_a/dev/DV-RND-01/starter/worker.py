from decimal import Decimal

def round_amount(raw: str) -> str:
    return str(round(Decimal(raw), 2))
