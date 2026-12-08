"""Auditable stocktake variance exports built from frozen count snapshots."""

from collections import OrderedDict
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


DETAIL_COLUMNS = (
    ("major_group", "Major group"),
    ("item_group", "Item group"),
    ("article", "Article"),
    ("sku", "SKU"),
    ("unit", "Unit"),
    ("unit_price", "Unit price"),
    ("theoretical_quantity", "Theoretical SOH"),
    ("actual_quantity", "Actual count"),
    ("variance_quantity", "Variance qty"),
    ("theoretical_value", "Theoretical value"),
    ("actual_value", "Actual value"),
    ("variance_value", "Variance value"),
)

SUMMARY_COLUMNS = (
    ("major_group", "Major group"),
    ("item_group", "Item group"),
    ("article_count", "Articles"),
    ("price_basis", "Price basis"),
    ("theoretical_value", "Theoretical value"),
    ("actual_value", "Actual value"),
    ("variance_value", "Variance value"),
    ("unvalued_articles", "Unvalued articles"),
)


def _money(quantity, cost):
    if quantity is None or cost is None:
        return None
    return (quantity * cost).quantize(Decimal("0.0001"))


def stocktake_variance_rows(stock_count, group_by="detail"):
    lines = list(
        stock_count.items.select_related(
            "item__category__parent", "item__base_unit"
        ).order_by("item__category__parent__name", "item__category__name", "item__name")
    )
    detail = []
    for line in lines:
        category = line.item.category
        major_group = category.parent.name if category.parent_id else category.name
        item_group = category.name if category.parent_id else "Unassigned item group"
        unit = line.item.base_unit
        cost = line.unit_cost_snapshot
        actual = line.physical_quantity
        variance = None if actual is None else actual - line.system_quantity
        detail.append({
            "major_group": major_group,
            "item_group": item_group,
            "article": line.item.name,
            "sku": line.item.sku,
            "unit": (unit.abbreviation or unit.name) if unit else line.item.unit,
            "unit_price": cost,
            "theoretical_quantity": line.system_quantity,
            "actual_quantity": actual,
            "variance_quantity": variance,
            "theoretical_value": _money(line.system_quantity, cost),
            "actual_value": _money(actual, cost),
            "variance_value": _money(variance, cost),
        })
    if group_by == "detail":
        return detail, DETAIL_COLUMNS
    if group_by not in ("item_group", "major_group"):
        raise ValueError("group_by must be detail, item_group, or major_group")

    grouped = OrderedDict()
    for row in detail:
        key = (
            (row["major_group"], row["item_group"])
            if group_by == "item_group"
            else (row["major_group"],)
        )
        bucket = grouped.setdefault(key, [])
        bucket.append(row)
    summary = []
    for key, rows in grouped.items():
        valued = [row for row in rows if row["unit_price"] is not None]
        all_valued = len(valued) == len(rows)
        prices = {row["unit_price"] for row in valued}
        summary.append({
            "major_group": key[0],
            "item_group": key[1] if group_by == "item_group" else "All item groups",
            "article_count": len(rows),
            "price_basis": (
                str(next(iter(prices))) if all_valued and len(prices) == 1
                else "Mixed item prices" if all_valued
                else "Includes unvalued articles"
            ),
            "theoretical_value": sum((row["theoretical_value"] for row in valued), Decimal("0")) if all_valued else None,
            "actual_value": sum((row["actual_value"] for row in valued), Decimal("0")) if all_valued else None,
            "variance_value": sum((row["variance_value"] for row in valued), Decimal("0")) if all_valued else None,
            "unvalued_articles": len(rows) - len(valued),
        })
    return summary, SUMMARY_COLUMNS


def build_stocktake_xlsx(stock_count, group_by="detail"):
    rows, columns = stocktake_variance_rows(stock_count, group_by)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Stocktake variance"
    sheet.append(["STOCKTAKE VARIANCE REPORT"])
    sheet.append(["Count", stock_count.count_no, "Store", stock_count.store.name])
    sheet.append(["Count date", stock_count.count_date.isoformat(), "Status", stock_count.status])
    sheet.append(["View", group_by.replace("_", " ").title()])
    sheet.append([])
    sheet.append([label for _, label in columns])
    header_row = sheet.max_row
    for cell in sheet[header_row]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="176B45")
        cell.alignment = Alignment(horizontal="center")
    for row in rows:
        sheet.append([row.get(key) for key, _ in columns])
    for row in sheet.iter_rows(min_row=header_row + 1):
        for index, cell in enumerate(row, start=1):
            key = columns[index - 1][0]
            if "value" in key or key == "unit_price":
                cell.number_format = '#,##0.00;[Red]-#,##0.00'
            elif "quantity" in key:
                cell.number_format = '#,##0.0000;[Red]-#,##0.0000'
    for index, (_, label) in enumerate(columns, start=1):
        width = max(len(label) + 3, 15)
        if label in ("Article", "Price basis"):
            width = 30
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.freeze_panes = f"A{header_row + 1}"
    sheet.auto_filter.ref = f"A{header_row}:{get_column_letter(len(columns))}{sheet.max_row}"
    sheet.print_title_rows = f"1:{header_row}"
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToWidth = 1
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output


def build_stocktake_pdf(stock_count, group_by="detail"):
    rows, columns = stocktake_variance_rows(stock_count, group_by)
    output = BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=landscape(A4),
        rightMargin=9 * mm,
        leftMargin=9 * mm,
        topMargin=9 * mm,
        bottomMargin=9 * mm,
    )
    styles = getSampleStyleSheet()
    story = [
        Paragraph("Stocktake Variance Report", styles["Title"]),
        Paragraph(
            f"{stock_count.count_no} | {stock_count.store.name} | "
            f"Count date {stock_count.count_date.isoformat()} | {stock_count.status.title()}",
            styles["Normal"],
        ),
        Spacer(1, 5 * mm),
    ]
    data = [[label for _, label in columns]]
    for row in rows:
        values = []
        for key, _ in columns:
            value = row.get(key)
            if isinstance(value, Decimal):
                value = f"{value:,.4f}" if "quantity" in key else f"{value:,.2f}"
            values.append("-" if value is None else str(value))
        data.append(values)
    if len(data) == 1:
        data.append(["No stocktake lines"] + [""] * (len(columns) - 1))
    table = Table(data, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#176B45")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 6.5 if group_by == "detail" else 8),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#B8C8BF")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (5 if group_by == "detail" else 2, 1), (-1, -1), "RIGHT"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F4F8F5")]),
    ]))
    story.append(table)
    document.build(story)
    output.seek(0)
    return output
