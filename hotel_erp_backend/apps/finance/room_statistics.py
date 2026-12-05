"""Room performance from approved daily evidence; no inferred historical inventory."""
from datetime import timedelta
from decimal import Decimal
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError,PermissionDenied,NotFound
from apps.departments.models import Branch
from .ledger_service import _scope
from .ledger_models import LedgerAccount,LedgerJournal,LedgerLine
from .room_statistics_models import RoomStatistics

ZERO=Decimal("0")

def evidence_note(value):
    if not isinstance(value,str) or not 12<=len(value.strip())<=500:
        raise ValidationError("Record 12–500 characters of source evidence.")
    return value.strip()

def payload(row):
    return {"id":str(row.pk),"business_date":row.business_date.isoformat(),"available":row.available,"occupied":row.occupied,"paid":row.paid,
            "room_revenue":str(row.room_revenue),"exchange_rate":str(row.exchange_rate),"status":row.status,"evidence":row.evidence,
            "prepared_by":row.prepared_by.get_username(),"review_note":row.review_note,"reviewed_by":row.reviewed_by.get_username() if row.reviewed_by_id else ""}

@transaction.atomic
def submit(*,actor,branch_id,business_date,available,occupied,paid,room_revenue,exchange_rate,evidence):
    _scope(actor,branch_id)
    if not actor.groups.filter(name="Financial Manager").exists():
        raise PermissionDenied("Financial Manager prepares room statistics.")
    if business_date>=timezone.localdate() or business_date.year<1901:
        raise ValidationError("Use a completed historical business date.")
    if not 0<=paid<=occupied<=available<=100000 or room_revenue<ZERO or exchange_rate<=ZERO or (not paid and room_revenue):
        raise ValidationError("Require paid ≤ occupied ≤ available; positive exchange rate and nonnegative lodging revenue. Revenue without paid nights needs a separate adjustment policy.")
    evidence=evidence_note(evidence)
    Branch.objects.select_for_update().get(pk=branch_id)
    values={"available":available,"occupied":occupied,"paid":paid,"room_revenue":room_revenue,"exchange_rate":exchange_rate,"evidence":evidence}
    old=RoomStatistics.objects.filter(branch_id=branch_id,business_date=business_date,status__in=("pending","approved")).first()
    if old:
        if old.prepared_by_id==actor.pk and all(getattr(old,k)==v for k,v in values.items()):
            return old,False
        raise ValidationError("An active daily record already exists; approved records cannot be overwritten.")
    return RoomStatistics.objects.create(branch_id=branch_id,business_date=business_date,prepared_by=actor,**values),True

@transaction.atomic
def review(*,actor,branch_id,row_id,decision,note):
    _scope(actor,branch_id)
    if not actor.groups.filter(name="General Manager").exists():
        raise PermissionDenied("General Manager review required.")
    note=evidence_note(note)
    Branch.objects.select_for_update().get(pk=branch_id)
    row=RoomStatistics.objects.select_for_update().filter(pk=row_id,branch_id=branch_id).first()
    if not row:
        raise NotFound("Daily room statistics not found in this property.")
    if row.prepared_by_id==actor.pk:
        raise PermissionDenied("Independent review required.")
    if row.status!="pending" or decision not in ("approved","rejected"):
        raise ValidationError("Only pending records may be approved or rejected.")
    row.status=decision;row.reviewed_by=actor;row.reviewed_at=timezone.now();row.review_note=note
    row.save(update_fields=("status","reviewed_by","reviewed_at","review_note"))
    return row

def period_statistics(branch_id,start,end,mapping,opening):
    if end>=timezone.localdate():
        return {},"Room statistics require a completed business date; exclude today."
    days=(end-start).days+1
    if not 1<=days<=366:
        return {},"Invalid room statistics reporting period."
    records=list(RoomStatistics.objects.filter(branch_id=branch_id,business_date__range=(start,end),status="approved").order_by("business_date"))
    if len(records)!=days:
        return {},f"Approved room statistics missing for {days-len(records)} day(s)."
    available=sum(row.available for row in records)
    occupied=sum(row.occupied for row in records)
    paid=sum(row.paid for row in records)
    result={8:Decimal(available),9:Decimal(occupied)*100/available if available else None,
        11:sum((row.exchange_rate for row in records),ZERO)/days}
    codes=[code for code,rule in (mapping or {}).items() if isinstance(rule,dict) and rule.get("lodging_kpi") is True]
    if not codes or any(mapping[c].get("row")!=16 or mapping[c].get("department")!=26 for c in codes) or LedgerAccount.objects.filter(branch_id=branch_id,code__in=codes,kind="revenue").count()!=len(codes):
        return result,"Counts and mean daily FX approved; ARR/RevPAR unavailable without approved lodging-only ledger mapping."
    if opening is None or opening.business_date>start:
        return result,"ARR/RevPAR unavailable without verified opening history."
    lines=LedgerLine.objects.filter(journal__branch_id=branch_id,journal__is_opening=False,journal__business_date__range=(start,end),account__branch_id=branch_id,account__code__in=codes)
    if lines.exclude(journal__status="posted").exists():
        return result,"ARR/RevPAR unavailable: lodging journals remain unposted."
    totals={row["journal__business_date"]:(row["credit"] or ZERO)-(row["debit"] or ZERO) for row in lines.values("journal__business_date").annotate(credit=Sum("credit"),debit=Sum("debit"))}
    if any(totals.get(row.business_date,ZERO)!=row.room_revenue for row in records):
        return result,"ARR/RevPAR unavailable: approved lodging revenue does not reconcile to daily posted ledger."
    revenue=sum((row.room_revenue for row in records),ZERO)
    usd=sum((row.room_revenue/row.exchange_rate for row in records),ZERO)
    result[10]=revenue/paid if paid else None
    result[12]=usd/available if available else None
    return result,"Approved daily evidence and reconciled posted lodging revenue. FX is arithmetic mean of daily UGX/USD rates; RevPAR converts each day's revenue before aggregation."
