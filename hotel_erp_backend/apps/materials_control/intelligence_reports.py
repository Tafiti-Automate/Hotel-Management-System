"""Read-only report adapters for the AXIS Cost Control Intelligence catalogue."""
from datetime import timedelta
from uuid import UUID

from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework.exceptions import ValidationError

from apps.departments.models import Branch
from apps.materials_control.consumption_intelligence import build_consumption_intelligence, build_loss_exceptions
from apps.materials_control.menu_intelligence import build_menu_intelligence
from apps.materials_control.supplier_intelligence import build_supplier_intelligence


def _uuid(request, name):
    raw = request.query_params.get(name)
    if not raw:
        return None
    try:
        return UUID(raw)
    except (ValueError, TypeError):
        raise ValidationError({name: "Choose a valid record."})


def _date(request, name, default):
    value = request.query_params.get(name)
    if not value:
        return default
    try:
        result = parse_date(value)
    except ValueError:
        result = None
    if not result:
        raise ValidationError({name: "Enter a valid date in YYYY-MM-DD format."})
    return result


def report_scope(request, is_admin):
    today = timezone.localdate()
    end = _date(request, "date_to", today)
    start = _date(request, "date_from", end - timedelta(days=29))
    if start > end or (end - start).days > 365 or end > today:
        raise ValidationError({"date_from": "Choose an ordered, non-future range up to 366 days."})
    requested = _uuid(request, "branch")
    if is_admin:
        qs = Branch.objects.all()
        branches = list(qs.filter(pk=requested).values_list("pk", flat=True) if requested else qs.values_list("pk", flat=True))
    else:
        employee = getattr(request.user, "employee_profile", None)
        allowed = employee.branch_id if employee and employee.is_active else None
        branches = [allowed] if allowed and (not requested or requested == allowed) else []
    return {"branch_ids": branches, "start_date": start, "end_date": end}


def columns(*spec):
    # A count for one base unit, a price, or percentage is not additive across
    # unrelated articles or currencies; avoid misleading generic totals.
    return [{"key": key, "label": label, "kind": "text"} for key, label in spec]


def intelligence_report(request, report_kind, is_admin):
    scope = report_scope(request, is_admin)
    start, end = scope["start_date"], scope["end_date"]
    window = f"{start:%d %b %Y} to {end:%d %b %Y}"
    if report_kind == "consumptionVariance":
        report = build_consumption_intelligence(**scope, store_id=_uuid(request, "store"), item_id=_uuid(request, "item"))
        return ("Actual vs Theoretical Consumption", f"Closing physical counts: {window}",
            columns(("branch","Property"), ("store","Store / outlet"), ("article","Article"), ("sku","SKU"), ("unit","Base UOM"),
                    ("opening_date","Opening count date"), ("opening_reference","Opening count"), ("opening_physical","Opening physical"),
                    ("closing_date","Closing count date"), ("closing_reference","Closing count"), ("closing_physical","Closing physical"),
                    ("theoretical_pos","Theoretical POS usage"), ("recorded_waste","Recorded waste"), ("other_net_movement","Other net stock in"),
                    ("actual_consumption","Actual usage estimate"), ("unexplained_variance","Unexplained variance"),
                    ("variance_percent","Variance / POS %"), ("observed_shortage","Observed count shortage"),
                    ("variance_value","Count loss value"), ("currency","Currency"), ("evidence_status","Evidence"), ("exception","Action")),
            report["rows"], report["notice"])
    if report_kind == "stockLossExceptions":
        report = build_loss_exceptions(**scope, store_id=_uuid(request, "store"), item_id=_uuid(request, "item"))
        return ("Stock Loss & Waste Exceptions", window,
            columns(("date","Date"), ("branch","Property"), ("store","Store / outlet"), ("article","Article"),
                    ("sku","SKU"), ("unit","Base UOM"), ("exception","Exception"), ("quantity","Quantity"),
                    ("value","Historical value"), ("currency","Currency"), ("reference","Source reference"),
                    ("status","Review status"), ("reason","Reason")),
            report["rows"], report["notice"])
    if report_kind in {"supplierDeliveryPerformance", "supplierOrderPriceTrend"}:
        report = build_supplier_intelligence(**scope)
        only = _uuid(request, "supplier")
        note = " ".join(report["notes"])
        if report_kind == "supplierDeliveryPerformance":
            return ("Supplier Delivery Performance", f"Issued LPO cohort: {window}",
                columns(("branch_name","Property"), ("supplier_name","Supplier"), ("currency","Currency"), ("issued_orders","Issued LPOs"),
                        ("ordered_lines","Ordered lines"), ("due_lines","Due lines"), ("on_time_lines","On-time lines"),
                        ("late_or_overdue_lines","Late / overdue"), ("no_due_date_lines","Missing due date"), ("not_yet_due_lines","Not yet due"),
                        ("delivery_on_time_pct","On-time %"), ("ordered_value","Ordered value"), ("physically_received_value","Physical received value"),
                        ("posted_value","Posted accepted value"), ("unposted_value","Awaiting posting value"), ("rejected_value","Rejected value"),
                        ("open_value","Outstanding value"), ("posted_fill_pct","Accepted fill %"), ("missing_evidence_receipts","Missing receipt evidence"),
                        ("missing_line_costs","Missing cost evidence")),
                [r for r in report["suppliers"] if not only or r["supplier_id"] == str(only)], note)
        return ("Supplier Ordered Price Trends", f"Latest issued LPO changes: {window}",
            columns(("branch_name","Property"), ("supplier_name","Supplier"), ("item_name","Article"), ("base_unit","Base UOM"),
                    ("currency","Currency"), ("previous_order_number","Prior LPO"), ("previous_date","Prior release date"),
                    ("previous_unit_price","Prior base unit price"), ("latest_order_number","Latest LPO"),
                    ("latest_date","Latest release date"), ("latest_unit_price","Latest base unit price"),
                    ("change_value","Price change"), ("change_pct","Price change %")),
            [r for r in report["price_changes"] if not only or r["supplier_id"] == str(only)], note)
    if report_kind == "menuCostIntelligence":
        report = build_menu_intelligence(**scope)
        summary = report["summary"]
        coverage = (f" Missing net: {summary['missing_net_transactions']}; missing cost: {summary['unpriced_transactions']}; "
                    f"skipped settlements: {summary['skipped_receipts']}; non-reconciling receipts: {summary['non_reconciling_receipts']}.")
        return ("Menu Cost & Profitability", f"Recorded POS sales: {window}",
            columns(("branch","Property"), ("outlet","Outlet"), ("menu_item","Menu item"), ("source","Source"), ("currency","Currency"),
                    ("quantity","Sold portions"), ("returned_quantity","Returned portions"), ("net_quantity","Net portions"), ("net_sales","Net sales"), ("cogs","Frozen COGS"),
                    ("gross_profit","Gross contribution"), ("food_cost_percent","Food cost %"), ("margin_percent","Margin %"),
                    ("target_food_cost_percent","Current target %"), ("variance_pp","Variance pp"),
                    ("valuation_status","Evidence status"), ("unpriced_transactions","Missing cost transactions"),
                    ("missing_net_transactions","Missing net transactions"), ("internal_quantity","Internal portions"), ("internal_cogs","Internal COGS"),
                    ("classification","Menu classification"), ("recommended_action","Suggested action")),
            [{**row, "currency": row.get("currency") or "Not recorded"} for row in report["rows"]], report["notice"] + coverage)
    raise ValidationError({"report_kind": "Unknown Cost Control intelligence report."})
