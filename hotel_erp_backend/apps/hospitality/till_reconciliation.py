"""Read-only native cash till reconciliation, not a general cash ledger."""
from decimal import Decimal
from django.db.models import Sum


def till_summary(session):
    amounts = session.cash_receipts.aggregate(gross=Sum("gross"), tendered=Sum("tendered"), change=Sum("change"))
    mixed=session.electronic_receipts.aggregate(total=Sum("cash_amount"))["total"] or Decimal("0.00")
    received = (amounts["gross"] or Decimal("0.00"))+mixed
    refunded=session.cash_receipts.filter(reversal__status="paid").aggregate(total=Sum("reversal__amount"))["total"] or Decimal("0.00")
    from .models import POSItemReturn
    refunded+=POSItemReturn.objects.filter(snapshot__receipt__session=session,status="paid").aggregate(total=Sum("snapshot__gross"))["total"] or Decimal("0.00")
    deposits=session.reservation_deposits.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    expected = session.opening_float + received - refunded + deposits
    counted = session.closing_count
    return {
        "session": str(session.pk), "outlet": str(session.outlet_id), "status": session.status,
        "opening_float": format(session.opening_float, ".2f"),
        "cash_sales": format(received, ".2f"),
        "cash_refunds": format(refunded,".2f"),
        "cash_deposits": format(deposits,".2f"),
        "net_cash_sales":format(received-refunded,".2f"),
        "tendered": format((amounts["tendered"] or Decimal("0.00"))+mixed, ".2f"),
        "change_given": format(amounts["change"] or Decimal("0.00"), ".2f"),
        "expected_cash": format(expected, ".2f"),
        "counted_cash": format(counted, ".2f") if counted is not None else None,
        "variance": format(counted - expected, ".2f") if counted is not None else None,
        "receipt_count": session.cash_receipts.count()+session.electronic_receipts.filter(cash_amount__gt=0).count(),
        "mixed_cash":format(mixed,".2f"),
        "note": session.note,
        "notice": "Native cash receipts, full refunds and reservation deposits. Includes only the exact cash portion of mixed receipts; excludes electronic clearing amounts and other external movements.",
    }
