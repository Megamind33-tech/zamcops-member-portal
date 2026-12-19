import math
from decimal import Decimal

from .models import Category, Tariff


def membership_fee(category: str, renewal: bool = False) -> Tariff:
    kind = Tariff.Kind.MEMBERSHIP_RENEWAL if renewal else Tariff.Kind.MEMBERSHIP_FIRST
    return Tariff.current(kind, category)


def catalogue_fee(song_count: int) -> Decimal:
    """catalogue_fee = ceil(songs / block) × block price. 1–10 → K250, 11–20 → K500…

    Partial blocks round UP. Zero songs cost nothing.
    """
    if song_count <= 0:
        return Decimal("0.00")
    t = Tariff.current(Tariff.Kind.CATALOGUE_BLOCK)
    blocks = math.ceil(song_count / t.block_size)
    return (Decimal(blocks) * t.amount).quantize(Decimal("0.01"))
