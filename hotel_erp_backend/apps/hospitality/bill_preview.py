"""Read-only POS bill snapshots. Never post money, stock, or tax invoices."""
from decimal import Decimal

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.hospitality.settlement_preflight import bill_fingerprint
from apps.hospitality.extra_charges import extra_snapshot, extra_amount
from apps.hospitality.pos_documents import document_info

SETTLEMENT_METHODS = (
    ("cash", "Cash"),
    ("credit_sale", "Credit sale"),
    ("electronic", "Electronic"),
    ("room_charge", "Charge to room"),
    ("event_charge", "Charge to event"),
    ("house_use", "House use"),
    ("meal_plan", "Meal plan"),
    ("complimentary", "Complimentary"),
)


def build_bill_preview(check, lines, *, cashier_session_open=False):
    """Compute a provisional total from immutable line-price snapshots.

    The preview is not a receipt, tax invoice, payment authorization, or
    final amount due. Settlement requires a new locked validation and posting.
    """
    if check.status != "open":
        raise ValidationError({"status": "Only open checks have a provisional bill."})
    active = [line for line in lines if not line["voided_at"]]
    total = sum((line["line_total"] for line in active), Decimal("0.00")) + extra_amount(check)
    return {
        **document_info(check),
        "check": str(check.pk),
        "reference": check.reference,
        "outlet": check.outlet.name,
        "table": check.table_reference or "Walk-in",
        "room_service": bool(getattr(check,"reservation_id",None)),
        "room_service_delivered_at": str(getattr(check,"room_service_delivered_at",None) or ""),
        "as_of": timezone.now().isoformat(),
        "status": "provisional",
        "currency": "UGX",
        "active_line_count": len(active),
        "bill_fingerprint": bill_fingerprint(check, active),
        "draft_total": format(total, ".2f"),
        "extra_charge": extra_snapshot(check),
        "extra_charge_total": format(extra_amount(check),".2f"),
        "discount_total": format(sum((line.get("discount_amount",Decimal("0")) for line in active),Decimal("0")),".2f"),
        "cashier_session_open": cashier_session_open,
        "lines": [
            {
                "item": line["item_name_snapshot"],
                "quantity": str(line["quantity"]),
                "discount": format(line.get("discount_amount",Decimal("0")),".2f"),
                "unit_price": format(line["unit_price_snapshot"], ".2f"),
                "line_total": format(line["line_total"], ".2f"),
            }
            for line in active
        ],
        "settlement_enabled": False,
        "methods": [
            {"code": code, "label": label, "enabled": False}
            for code, label in SETTLEMENT_METHODS
        ],
        "notice": "Provisional order bill only. No payment, tax invoice, discount, "
                  "stock movement or accounting entry has been posted.",
    }
