"""Contracted daily pricing used by the native accommodation journal controls."""
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError

from .models import BookingMember, StayNightRate


def split_tax(gross, rate):
    net = (gross * 100 / (100 + rate)).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
    return net, gross - net


def contracted_night(agreement, night):
    """Resolve a financial source rate, never fall back for a managed schedule."""
    row = StayNightRate.objects.filter(agreement=agreement, night=night).first()
    if row:
        if (row.net, row.tax) != split_tax(row.gross, row.tax_rate):
            raise ValidationError("Contracted nightly tax evidence is inconsistent.")
        return row.gross, row.tax_rate
    if BookingMember.objects.filter(reservation_id=agreement.reservation_id).exists() or StayNightRate.objects.filter(agreement=agreement).exists():
        raise ValidationError("The confirmed nightly rate schedule does not include this night. Finance must resolve the contract.")
    return agreement.gross, agreement.tax_rate


def contracted_schedule(agreement):
    """Only fixed-rate legacy agreements return an empty schedule."""
    return [{
        "night": row.night.isoformat(), "gross": format(row.gross, ".2f"),
        "net": format(row.net, ".2f"), "tax": format(row.tax, ".2f"),
        "tax_rate": format(row.tax_rate, ".2f"),
    } for row in StayNightRate.objects.filter(agreement=agreement).order_by("night")]
