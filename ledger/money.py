from decimal import ROUND_HALF_UP, Decimal


def to_cents(yuan) -> int:
    return int((Decimal(str(yuan)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def to_yuan(cents: int) -> float:
    return float(Decimal(cents) / 100)
