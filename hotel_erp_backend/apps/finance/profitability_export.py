"""Export the implemented client profitability report as a read-only evidence snapshot.
No external workbook, macros, cached guesses or fabricated formulas are copied.
"""
from decimal import Decimal
from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.dimensions import ColumnDimension

NAVY="142E52"
BLUE="284B75"
PALE="E8EFF7"
INK="172B45"
MUTED="52677F"
NUM='#,##0.00;(#,##0.00);0.00'
PCT='0.00%;(0.00%);0.00%'
PERIODS=("mtd_actual","mtd_budget","mtd_ly_actual","ytd_actual","ytd_budget","ytd_ly_actual")
COLUMNS=((1,2),(3,4),(5,6),(8,9),(10,11),(12,13))

def text_cell(cell,value):
    cell.value=str(value)
    # Force literal text even for a property name or evidence beginning with '='.
    cell.data_type="s"

def numeric(cell,value,percentage=False,integer=False):
    if value is None:
        return
    number=Decimal(str(value))
    if percentage:
        number/=100
    # Excel preserves at most 15 significant digits; retain larger values as text.
    if len(number.normalize().as_tuple().digits)>15:
        text_cell(cell,str(value)+("%" if percentage else ""))
    else:
        cell.value=number
        cell.number_format=PCT if percentage else '#,##0' if integer else NUM
    cell.alignment=Alignment(horizontal="right",vertical="center")

def workbook_bytes(report,property_name,start,end):
    wb=Workbook()
    ws=wb.active
    ws.title="Format"
    ws.sheet_view.showGridLines=False
    ws.freeze_panes="A8"
    for row,label in [(1,property_name),(2,"PROFITABILITY STATEMENT"),(3,f"CURRENT PERIOD: {start.isoformat()} — {end.isoformat()}"),(4,"UGX unless otherwise indicated · Internal posted-evidence snapshot · See Notes")]:
        ws.merge_cells(start_row=row,start_column=1,end_row=row,end_column=13)
        cell=ws.cell(row,1)
        text_cell(cell,label)
        cell.font=Font(name="Arial",size=15 if row==1 else 12 if row==2 else 10,bold=row<=2,color="FFFFFF" if row<=2 else MUTED)
        cell.alignment=Alignment(horizontal="center",vertical="center",wrap_text=True)
        if row<=2:
            for col in range(1,14):ws.cell(row,col).fill=PatternFill("solid",fgColor=NAVY)
        ws.row_dimensions[row].height=25 if row<=2 else 21
    for start_col,end_col,label in ((1,6,"MONTH TO DATE"),(8,13,"YEAR TO DATE")):
        ws.merge_cells(start_row=5,start_column=start_col,end_row=5,end_column=end_col)
        text_cell(ws.cell(5,start_col),label)
    ws.merge_cells("G5:G7");text_cell(ws["G5"],"DESCRIPTION")
    for cols in COLUMNS:
        text_cell(ws.cell(6,cols[0]),("ACTUAL","BUDGET","LY ACTUAL")[COLUMNS.index(cols)%3])
        text_cell(ws.cell(6,cols[1]),"%")
    for row in (5,6,7):
        ws.row_dimensions[row].height=18
        for col in range(1,14):
            cell=ws.cell(row,col)
            cell.fill=PatternFill("solid",fgColor=BLUE)
            cell.font=Font(name="Arial",size=10,bold=True,color="FFFFFF")
            cell.alignment=Alignment(horizontal="center",vertical="center")
    last=7
    for row in report["hotel_profitability"]+report["hotel_department_profitability"]:
        idx=row["source_row"];last=max(last,idx)
        kind=row["kind"]
        label=ws.cell(idx,7);text_cell(label,row["label"])
        label.alignment=Alignment(horizontal="left",vertical="center",wrap_text=True)
        ws.row_dimensions[idx].height=28 if len(row["label"])>48 else 16
        for col in range(1,14):
            cell=ws.cell(idx,col)
            cell.font=Font(name="Arial",size=9,bold=kind in ("heading","total"),color="FFFFFF" if kind=="heading" else INK)
            if kind=="heading":cell.fill=PatternFill("solid",fgColor=BLUE)
            elif kind=="total":
                cell.fill=PatternFill("solid",fgColor=PALE)
                cell.border=Border(top=Side(style="thin",color="94A9C4"))
        if kind=="heading":
            continue
        for key,(amount,pct) in zip(PERIODS,COLUMNS):
            numeric(ws.cell(idx,amount),row.get(key),percentage=idx==9,integer=idx==8)
            numeric(ws.cell(idx,pct),row.get(key+"_pct"),percentage=True)
    for col in range(1,14):
        ws.column_dimensions[get_column_letter(col)].width=43 if col==7 else 11 if col in (2,4,6,9,11,13) else 19
    ws.print_title_rows="1:7"
    ws.print_area=f"A1:M{last}"
    ws.page_setup.orientation="landscape"
    ws.page_setup.paperSize=ws.PAPERSIZE_A3
    ws.page_setup.fitToWidth=1
    ws.page_setup.fitToHeight=0
    ws.sheet_properties.pageSetUpPr.fitToPage=True
    ws.print_options.horizontalCentered=True
    ws.oddFooter.center.text="Internal report | Page &P of &N"
    notes=wb.create_sheet("Notes")
    notes.sheet_view.showGridLines=False
    notes.column_dimensions["A"].width=110
    notes.freeze_panes="A2"
    text_cell(notes["A1"],"REPORT BASIS & LIMITATIONS")
    notes["A1"].font=Font(name="Arial",size=13,bold=True,color="FFFFFF")
    notes["A1"].fill=PatternFill("solid",fgColor=NAVY)
    messages=[
        "Blank cells mean unavailable or not applicable, not zero. Values are server-calculated snapshots, not editable calculation formulas.",
        "Format reproduces the implemented visible worksheet row positions and 13-column arrangement. Other legacy workbook sheets and exact formula/layout parity are not included.",
        "Amounts with more than 15 significant digits are preserved as literal text to avoid Excel precision loss.",
        "No live exchange-rate lookup, automated night audit or unapproved departmental allocation is inferred.",
    ]+[str(item["label"]) for item in report.get("notices",[])]
    for i,message in enumerate(messages,2):
        cell=notes.cell(i,1);text_cell(cell,message)
        cell.font=Font(name="Arial",size=10,color=INK)
        cell.alignment=Alignment(wrap_text=True,vertical="top")
        notes.row_dimensions[i].height=max(30, min(160, 15*(len(message)//95+2)))
    output=BytesIO();wb.save(output);output.seek(0);return output
