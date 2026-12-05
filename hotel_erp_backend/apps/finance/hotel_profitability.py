"""Client Format worksheet, summary rows 8–57. No assumed budget or occupancy data."""
from calendar import monthrange
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import json
from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from apps.departments.models import Branch
from .ledger_models import LedgerAccount, LedgerJournal, LedgerLine
from .ledger_service import _scope
from .profitability_budgets import budget_amounts
from .room_statistics import period_statistics
from .profitability_details import SCHEDULES,detail_values,detail_denominator

ZERO=Decimal("0.00")
# Row identifiers and labels transcribed from the visible Format worksheet.
ROWS=(
    (8,"ROOM AVAILABLE","kpi"),(9,"OCCUPANCY/PERCENTAGE","kpi"),
    (10,"ARR IN UGX","kpi"),(11,"EXCHNAGE RATE / $","kpi"),(12,"REVPAR IN $","kpi"),
    (14,"GROSS OPER REVENUE","heading"),
    (16,"ROOM","value"),(17,"FOOD","value"),(18,"BEVERAGE","value"),
    (19,"GIFT SHOP","value"),(20,"VALET","value"),(21,"TRANSPORTATION","value"),
    (22,"HEALTH CLUB","value"),(23,"REVENUE-ADMIN FEES","value"),
    (24,"GROSS OPER REVENUE","total"),(25,"DEPT. GROSS PROFIT(LOSS)","heading"),
    (26,"ROOM","value"),(27,"FOOD & BEVERAGE","value"),(28,"VALET","value"),
    (29,"TRANSPORTATION","value"),(30,"HEALTH CLUB","value"),(31,"TOTAL DEPT. PROFIT","total"),
    (32,"DEDUCTIONS FROM INCOME","heading"),(33,"ADMIN & GENERAL","value"),
    (34,"ADV. & PROMOTION","value"),(35,"REPAIRS & MAINTENANCE","value"),(36,"HEAT, LIGHT & POWER","value"),
    (38,"TOTAL DEDUCTIONS","total"),(40,"GROSS OPERATING PROFIT","total"),
    (42,"TAXES & INSURANCE","value"),(43,"PROFIT BEFORE FEES","total"),
    (45,"DIRECTORS FIXED FEES","value"),(46,"NET OPERATING PROFIT","total"),
    (48,"OTHER EXPENSES","heading"),(49,"DEPRECIATION","value"),(50,"EXCHANGE GAIN/LOSS","value"),
    (51,"BANK INTEREST","value"),(52,"INTEREST ON BANK LOAN","value"),
    (53,"INTEREST TO MGL ON EQUITY INSTRUMENT","value"),(54,"INSURANCE CLAIM RECEVIED","value"),
    (55,"TOTAL OTHER EXPENSES","total"),(57,"NET PROFIT","total"),
)
REVENUE=set(range(16,24))
DEPTS=set(range(26,31))
DEDUCTIONS=set(range(33,37))
OTHER=set(range(49,55))
EXPENSES=DEPTS|DEDUCTIONS|{42,45}|OTHER
# These pairs are explicit accounting policy, not inferred from account names.
STANDARD_DEPARTMENT={16:26,17:27,18:27,20:28,21:29,22:30}
PERIOD_KEYS=("mtd_actual","mtd_budget","mtd_ly_actual","ytd_actual","ytd_budget","ytd_ly_actual")

def policy(branch_id):
    raw=getattr(settings,"HOTEL_PROFITABILITY_MAPPING","")
    try:
        cfg=json.loads(raw) if isinstance(raw,str) and raw else (raw or {})
    except (ValueError,TypeError) as exc:
        raise ValidationError("Invalid hotel profitability configuration.") from exc
    if not isinstance(cfg,dict):
        raise ValidationError("Invalid hotel profitability configuration.")
    entry=cfg.get(str(branch_id))
    if not entry:
        return None
    if not isinstance(entry,dict) or entry.get("approved") is not True:
        return None
    accounts=entry.get("accounts")
    if not isinstance(accounts,dict):
        raise ValidationError("Approved account-to-report mapping required.")
    return accounts

def prior_year(day):
    year=day.year-1
    return date(year,day.month,min(day.day,monthrange(year,day.month)[1]))

def money(value):
    return format(value.quantize(Decimal(".01"),rounding=ROUND_HALF_UP),"f")

def calculation(accounts,mapping,amounts):
    result={row:ZERO for row,_,kind in ROWS if kind in ("value","total")}
    unmapped=[]
    ledger_profit=ZERO
    for code,kind,debit,credit in amounts:
        ledger_profit+=credit-debit
        rule=mapping.get(code)
        if not isinstance(rule,dict) or type(rule.get("row")) is not int:
            unmapped.append(code)
            continue
        row=rule["row"]
        if kind=="revenue" and row in REVENUE:
            dept=rule.get("department")
            if type(dept) is not int or dept not in DEPTS or (row in STANDARD_DEPARTMENT and dept!=STANDARD_DEPARTMENT[row]):
                unmapped.append(code)
                continue
            net=credit-debit
            result[row]+=net
            result[dept]+=net
        elif (kind=="expense" and row in EXPENSES) or (kind=="revenue" and row in {50,51,54}):
            if rule.get("department") is not None:
                unmapped.append(code)
                continue
            delta=debit-credit
            result[row]+=(-delta if row in DEPTS else delta)
        else:
            unmapped.append(code)
    if unmapped:
        return None,sorted(set(unmapped))
    result[24]=sum((result[k] for k in REVENUE),ZERO)
    result[31]=sum((result[k] for k in DEPTS),ZERO)
    result[38]=sum((result[k] for k in DEDUCTIONS),ZERO)
    result[40]=result[31]-result[38]
    result[43]=result[40]-result[42]
    result[46]=result[43]-result[45]
    result[55]=sum((result[k] for k in OTHER),ZERO)
    result[57]=result[46]-result[55]
    if result[57]!=ledger_profit:
        raise ValidationError("Profitability summary does not reconcile to posted revenue and expense accounts.")
    return result,[]

def period_values(branch_id,mapping,accounts,start,end,opening):
    if mapping is None:
        return None,"Approved property account mapping not configured.",None
    if opening is None or opening.business_date>start:
        return None,"Verified opening balance does not cover this reporting period.",None
    journals=LedgerJournal.objects.filter(branch_id=branch_id,status="posted",is_opening=False,business_date__range=(start,end))
    if not journals.exists():
        return None,"No posted journals for this period.",None
    lines=LedgerLine.objects.filter(journal__in=journals)
    if lines.exclude(account__branch_id=branch_id).exists():
        raise ValidationError("Cross-property ledger account detected.")
    rows=lines.filter(account__kind__in=("revenue","expense")).values("account__code","account__kind").annotate(d=Sum("debit"),c=Sum("credit"))
    amounts=[(x["account__code"],x["account__kind"],x["d"],x["c"]) for x in rows]
    result,missing=calculation(accounts,mapping,amounts)
    if missing:
        return None,"Unmapped or invalid P&L accounts: "+", ".join(missing),None
    return result,"Posted internal journals only; completeness requires reconciliation.",amounts

@transaction.atomic
def profitability(*,actor,branch_id,start,end):
    _scope(actor,branch_id)
    if start!=end.replace(day=1) or end>timezone.localdate() or end.year<1901:
        raise ValidationError("Select the first day of the reporting month through a valid current or historical end date.")
    Branch.objects.select_for_update().get(pk=branch_id)
    mapping=policy(branch_id)
    accounts={a.code:a.kind for a in LedgerAccount.objects.filter(branch_id=branch_id)}
    if mapping is not None and any(code not in accounts or accounts[code] not in ("expense","revenue") for code in mapping):
        raise ValidationError("Profitability mapping contains an unknown or non-P&L account.")
    opening=LedgerJournal.objects.filter(branch_id=branch_id,is_opening=True,status="posted").first()
    ly=prior_year(end)
    periods={"mtd_actual":(start,end),"mtd_ly_actual":(ly.replace(day=1),ly),
        "ytd_actual":(date(end.year,1,1),end),"ytd_ly_actual":(date(ly.year,1,1),ly)}
    values={}
    sources={}
    notes=[]
    for key,(first,last) in periods.items():
        values[key],status,sources[key]=period_values(branch_id,mapping,accounts,first,last,opening)
        notes.append({"label":key.replace("_"," ").upper()+": "+status})
    for key,first in (("mtd_budget",start),("ytd_budget",date(end.year,1,1))):
        amounts,status=budget_amounts(branch_id,first,end)
        values[key]=None
        if amounts is not None and mapping is not None:
            result,missing=calculation(accounts,mapping,amounts)
            if missing:
                status="Invalid budget mapping: "+", ".join(missing)
            else:
                values[key]=result
                sources[key]=amounts
        notes.append({"label":key.replace("_"," ").upper()+": "+status})
    kpis={}
    for key,(first,last) in periods.items():
        kpis[key],status=period_statistics(branch_id,first,last,mapping,opening)
        notes.append({"label":key.upper()+" ROOM STATISTICS: "+status})
    rows=[]
    for row,label,kind in ROWS:
        data={"source_row":row,"label":label,"kind":kind}
        for key in PERIOD_KEYS:
            result=values.get(key)
            value=kpis.get(key,{}).get(row) if kind=="kpi" else result.get(row) if result is not None else None
            data[key]=money(value) if value is not None else None
            gross=result.get(24) if result is not None and kind!="kpi" else None
            # Explicit provisional convention; source percentages not fully specified.
            data[key+"_pct"]=money(value/gross*100) if value is not None and gross else None
        rows.append(data)
    details=[]
    detail_notes=[]
    for dept,schedule in SCHEDULES.items():
        detail_periods={}
        for key in PERIOD_KEYS:
            if values.get(key) is None or sources.get(key) is None:
                detail_periods[key]=None
                continue
            result,status=detail_values(dept,mapping,sources[key],values[key])
            detail_periods[key]=result
            if result is None:
                detail_notes.append({"label":schedule[0][1]+" / "+key.upper()+": "+status})
        for row,label,kind in schedule:
            data={"source_row":row,"label":label,"kind":kind}
            for key in PERIOD_KEYS:
                result=detail_periods.get(key)
                value=result.get(row) if result is not None else None
                data[key]=money(value) if value is not None else None
                gross=detail_denominator(dept,result) if result is not None else None
                data[key+"_pct"]=money(value/gross*100) if value is not None and gross else None
            details.append(data)
    pending=LedgerJournal.objects.filter(branch_id=branch_id,business_date__range=(date(end.year,1,1),end)).exclude(status="posted").count()
    notes.extend([{"label":"Source: Profit or Loss Format.xls, visible Format sheet, rows 8–57. Summary and detailed schedule labels through row 806; internal allocations remain outstanding."},
        {"label":"YTD is calendar-year-to-date (January 1). Previous year uses the comparable date; February 29 is clamped when necessary. Percentage columns use gross operating revenue as a provisional denominator, pending client approval."},
        {"label":"Budgets require every included calendar month to be approved, and no partial-month proration is assumed. Room KPI budgets remain unavailable; actual KPIs require approved daily evidence and reconciled lodging revenue. Blanks are not zero. Gift shop and administration revenue must have an approved allocation to one of the five source department profit lines."},
        {"label":f"Current YTD unposted journals excluded: {pending}. No automatic account classification or revenue recognition is performed."}])
    return {"hotel_profitability":rows,"hotel_department_profitability":details,"notices":notes+detail_notes+[{"label":"Detail rows require explicit mappings. Gift shop, transport, boat and jetty are direct attributed subsets, not certified consolidated rollups. Rooms/F&B remain unavailable if their original summary reconciliation fails. Laundry and staff cafeteria charge-out schedules are unavailable until an approved allocation policy is implemented. Expense-only schedule percentages are unavailable; other departmental percentages use mapped revenue provisionally."}]}
