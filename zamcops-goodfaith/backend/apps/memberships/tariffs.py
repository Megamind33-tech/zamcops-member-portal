"""What members pay. Part of the price comes from private server settings (see SERVICE_FEE_* in config/settings/base.py)."""
import math
from decimal import Decimal

from django.conf import settings

from .models import Category, SongDiscount, Tariff

ZERO = Decimal("0.00")
MAX_YEARS = 5


def membership_fee(category: str, renewal: bool = False) -> Tariff:
    kind = Tariff.Kind.MEMBERSHIP_RENEWAL if renewal else Tariff.Kind.MEMBERSHIP_FIRST
    return Tariff.current(kind, category)


def clean_years(category: str, years) -> int:
    """Publishers may pay for several years at once; everybody else pays for one."""
    try:
        n = int(years or 1)
    except (TypeError, ValueError):
        raise ValueError("Choose how many years to pay for.") from None
    top = MAX_YEARS if category == Category.PUBLISHER else 1
    if not 1 <= n <= top:
        raise ValueError(f"Choose between 1 and {top} years." if top > 1 else "This membership is paid for one year at a time.")
    return n


def membership_price(category: str, renewal: bool = False, years: int = 1) -> Decimal:
    if category != Category.PUBLISHER:
        return membership_fee(category, renewal).amount
    a_year = membership_fee(category, renewal=True).amount + settings.SERVICE_FEE_PUBLISHER_YEAR
    return a_year * years if renewal else membership_fee(category).amount + a_year * (years - 1)


def membership_service_fee(category: str, renewal: bool = False, years: int = 1) -> Decimal:
    if category == Category.PUBLISHER:
        return settings.SERVICE_FEE_PUBLISHER_YEAR * years
    return ZERO if renewal else settings.SERVICE_FEE_MEMBER


def song_blocks(song_count: int) -> int:
    """Songs are charged in blocks of 10. One song is already a full block."""
    return math.ceil(song_count / Tariff.current(Tariff.Kind.CATALOGUE_BLOCK).block_size) if song_count > 0 else 0


def block_price() -> Decimal:
    return Tariff.current(Tariff.Kind.CATALOGUE_BLOCK).amount + settings.SERVICE_FEE_SONG_BLOCK


def song_discount(song_count: int, blocks: int) -> Decimal:
    """What is taken off when this many profile songs are paid for together. It only ever comes off the society's own price."""
    rule = SongDiscount.objects.filter(min_songs__lte=song_count).order_by("-min_songs").first()
    return (Tariff.current(Tariff.Kind.CATALOGUE_BLOCK).amount * blocks * rule.percent / 100).quantize(Decimal("0.01")) if rule and blocks > 0 else ZERO


def catalogue_fee(song_count: int) -> Decimal:
    """Every started block of 10 songs costs one block price."""
    return (song_blocks(song_count) * block_price()).quantize(Decimal("0.01")) if song_count > 0 else ZERO


def catalogue_service_fee(song_count: int) -> Decimal:
    return song_blocks(song_count) * settings.SERVICE_FEE_SONG_BLOCK if song_count > 0 else ZERO
