"""Read-only native cash till reconciliation, not a general cash ledger."""
from decimal import Decimal
from django.db.models import Sum


def till_summary(session):
    amounts = session.cash_receipts.aggregate(gross=Sum("gross"), tendered=Sum("tendered"), change=Sum("change"))
    received = amounts["gross"] or Decimal("0.00")
    expected = session.opening_float + received
    counted = session.closing_count
    return {
        "session": str(session.pk), "outlet": str(session.outlet_id), "status": session.status,
        "opening_float": format(session.opening_float, ".2f"),
        "cash_sales": format(received, ".2f"),
        "tendered": format(amounts["tendered"] or Decimal("0.00"), ".2f"),
        "change_given": format(amounts["change"] or Decimal("0.00"), ".2f"),
        "expected_cash": format(expected, ".2f"),
        "counted_cash": format(counted, ".2f") if counted is not None else None,
        "variance": format(counted - expected, ".2f") if counted is not None else None,
        "receipt_count": session.cash_receipts.count(),
        "note": session.note,
        "notice": "Native cash only. Excludes cash drops, refunds, electronic payments and other external movements.",
    }
