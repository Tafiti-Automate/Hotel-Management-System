"""Client daily trial balance and departmental journal: read posted GL, never repost it."""
from collections import defaultdict
from decimal import Decimal
from django.db import transaction
from django.db.models import Sum, Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError, PermissionDenied
from rest_framework.response import Response
from apps.departments.models import Branch
from apps.audit_logs.services import record_audit
from apps.hospitality.models import POSCashReceipt, POSElectronicReceipt, ReservationDeposit
from .financial_reports import FinancialBase, DateInput, checked
from .ledger_service import posted_statements
from .ledger_models import LedgerLine, LedgerAccount, LedgerJournal, ReportingDepartment, LedgerDepartmentAttribution

ZERO=Decimal("0.00")
def money(v): return format(v,'.2f')
def output(data,status=200):
    r=Response(data,status=status);r["Cache-Control"]="no-store";return r
def range_for(request):
    s=DateInput(data=request.query_params);s.is_valid(raise_exception=True)
    start,end=s.validated_data["start"],s.validated_data["end"]
    if start>end or end>timezone.localdate() or (end-start).days>366:
        raise ValidationError("Select an actual reporting period of at most 367 days.")
    return start,end
def role(request,name):
    if request.user.is_superuser or not request.user.groups.filter(name=name).exists():
        raise PermissionDenied("Assigned "+name+" required.")
def totals(rows):
    return {k:money(sum((Decimal(r[k]) for r in rows),ZERO)) for k in
            ("opening_debit","opening_credit","period_debit","period_credit","closing_debit","closing_credit")}

class DailyTrialBalance(FinancialBase):
    @transaction.atomic
    def get(self,request):
        scope=self.scope(request);branch=scope["branch_id"];start,end=range_for(request)
        Branch.objects.select_for_update().get(pk=branch)
        # Reuse the existing GL validation boundary (verified opening, balanced journals).
        checked(posted_statements,**scope,start=start,end=end)
        chart=LedgerAccount.objects.filter(branch_id=branch).order_by("code")
        lines=LedgerLine.objects.filter(journal__branch_id=branch,journal__status="posted",journal__business_date__lte=end)
        amounts={r["account_id"]:r for r in lines.values("account_id").annotate(
            od=Sum("debit",filter=Q(journal__business_date__lt=start)),
            oc=Sum("credit",filter=Q(journal__business_date__lt=start)),
            pd=Sum("debit",filter=Q(journal__business_date__gte=start)),
            pc=Sum("credit",filter=Q(journal__business_date__gte=start)))}
        rows=[]
        revenue=ZERO
        for a in chart:
            v=amounts.get(a.pk,{})
            opening=(v.get("od") or ZERO)-(v.get("oc") or ZERO)
            debit,credit=v.get("pd") or ZERO,v.get("pc") or ZERO
            ending=opening+debit-credit
            if a.kind=="revenue": revenue+=credit-debit
            rows.append(dict(account=a.code,name=a.name,kind=a.kind,opening_debit=money(max(opening,ZERO)),
                             opening_credit=money(max(-opening,ZERO)),period_debit=money(debit),period_credit=money(credit),
                             closing_debit=money(max(ending,ZERO)),closing_credit=money(max(-ending,ZERO))))
        # Explicitly selected liability accounts, not a guessed name/code tax mapping.
        tax_codes=request.query_params.getlist("tax_account")
        tax_accounts=list(chart.filter(code__in=tax_codes,kind="liability"))
        if len(tax_accounts)!=len(set(tax_codes)):raise ValidationError("Select valid property liability tax accounts.")
        tax_debit=sum(((amounts.get(a.pk,{}).get("pd") or ZERO) for a in tax_accounts),ZERO)
        tax_credit=sum(((amounts.get(a.pk,{}).get("pc") or ZERO) for a in tax_accounts),ZERO)
        cash_by_journal=lines.filter(journal__business_date__gte=start,account__is_cash=True).values("journal_id").annotate(d=Sum("debit"),c=Sum("credit"))
        inflow=outflow=ZERO
        for v in cash_by_journal:
            net=v["d"]-v["c"]
            inflow+=max(net,ZERO);outflow+=max(-net,ZERO)
        receipts=defaultdict(lambda:ZERO)
        for r in POSCashReceipt.objects.filter(pos_check__branch_id=branch,journal__branch_id=branch,business_date__range=(start,end)).select_related("journal"):
            receipts[(r.journal.status,"cash")]+=r.gross
        for r in POSElectronicReceipt.objects.filter(pos_check__branch_id=branch,journal__branch_id=branch,business_date__range=(start,end)).select_related("journal","evidence"):
            receipts[(r.journal.status,"cash")]+=r.cash_amount
            receipts[(r.journal.status,r.evidence.channel)]+=r.gross-r.cash_amount
        deposits=ReservationDeposit.objects.filter(session__branch_id=branch,journal__branch_id=branch,business_date__range=(start,end)).values("journal__status").annotate(amount=Sum("amount"))
        summary=[{"label":"Posted net revenue (credit less debit)","amount":money(revenue)},
                 {"label":"Posted net cash-equivalent inflows by journal","amount":money(inflow)},
                 {"label":"Posted net cash-equivalent outflows by journal","amount":money(outflow)},
                 {"label":"Selected tax liability credits","amount":money(tax_credit) if tax_accounts else None},
                 {"label":"Selected tax liability debits","amount":money(tax_debit) if tax_accounts else None},
                 {"label":"Selected net tax liability movement","amount":money(tax_credit-tax_debit) if tax_accounts else None}]
        return output({"trial_balance":rows,"totals":[totals(rows)],"daily_summary":summary,
                       "tax_accounts":[{"code":a.code,"name":a.name} for a in chart.filter(kind="liability")],
                       "pos_collections":[{"posting":s,"channel":c,"amount":money(v)} for (s,c),v in sorted(receipts.items()) if v],
                       "deposit_receipts":[{"posting":r["journal__status"],"amount":money(r["amount"])} for r in deposits],
                       "notices":[{"label":"Posted GL only for trial balance. Cash inflows/outflows are net per journal; internal transfers net to zero. POS registered gross collections before refunds and deposit receipts are separate source evidence, not additive to GL cash. Electronic clearing is not bank cash. Tax account selection is a report filter, not tax certification."}]})

class DepartmentJournal(FinancialBase):
    @transaction.atomic
    def get(self,request):
        branch=self.scope(request)["branch_id"];start,end=range_for(request)
        Branch.objects.select_for_update().get(pk=branch)
        qs=LedgerLine.objects.filter(journal__branch_id=branch,journal__status="posted",journal__is_opening=False,journal__business_date__range=(start,end))
        count=qs.count()
        if count>10000:raise ValidationError("More than 10,000 posted lines. Narrow the reporting interval; no partial totals returned.")
        rows=[];grouped=defaultdict(lambda:dict(debit=ZERO,credit=ZERO,revenue=ZERO,expense=ZERO,liability_credit=ZERO,liability_debit=ZERO))
        for l in qs.select_related("account","journal","department_attribution__department").order_by("journal__business_date","journal__source_key","account__code","pk"):
            if l.account.branch_id!=branch:raise ValidationError("Cross-property ledger data detected.")
            tag=getattr(l,"department_attribution",None)
            if tag and tag.department.branch_id!=branch:raise ValidationError("Cross-property department attribution.")
            code,name=(tag.code_snapshot,tag.name_snapshot) if tag else ("UNALLOCATED","Unallocated — review required")
            g=grouped[(code,name)];g["debit"]+=l.debit;g["credit"]+=l.credit
            if l.account.kind=="revenue":g["revenue"]+=l.credit-l.debit
            if l.account.kind=="expense":g["expense"]+=l.debit-l.credit
            if l.account.kind=="liability":g["liability_credit"]+=l.credit;g["liability_debit"]+=l.debit
            rows.append(dict(id=str(l.pk),department_code=code,department=name,business_date=l.journal.business_date,
                             journal=l.journal.source_key,account=l.account.code,account_name=l.account.name,
                             kind=l.account.kind,debit=money(l.debit),credit=money(l.credit),attribution="reviewed" if tag else "unallocated"))
        return output({"department_journal":rows,"department_totals":[dict(department_code=c,department=n,**{k:money(v) for k,v in g.items()}) for (c,n),g in sorted(grouped.items())],
                       "departments":[{"id":str(d.pk),"code":d.code,"name":d.name} for d in ReportingDepartment.objects.filter(branch_id=branch)],
                       "notices":[{"label":"All posted non-opening lines are included exactly once, including unallocated. Liability columns include taxes and other liabilities; inspect account detail. No automatic historical allocation or split-line assumption."}]})

class DepartmentCodes(FinancialBase):
    @transaction.atomic
    def post(self,request):
        branch=self.scope(request)["branch_id"];role(request,"Financial Manager")
        class Input(serializers.Serializer):
            code=serializers.RegexField(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,29}$",max_length=30)
            name=serializers.CharField(max_length=100)
            evidence=serializers.CharField(min_length=12,max_length=500)
        s=Input(data=request.data);s.is_valid(raise_exception=True);v=s.validated_data
        code=v["code"].upper()
        if code=="UNALLOCATED":raise ValidationError("Reserved reporting code.")
        Branch.objects.select_for_update().get(pk=branch)
        d,created=ReportingDepartment.objects.get_or_create(branch_id=branch,code=code,defaults={"name":v["name"],"evidence":v["evidence"],"created_by":request.user})
        if not created and (d.name!=v["name"] or d.evidence!=v["evidence"]):raise ValidationError("Department code already exists.")
        if created:record_audit(action="reporting_department_created",entity_type="finance.ReportingDepartment",entity_id=str(d.pk),actor=request.user,metadata={"code":code})
        return output({"id":str(d.pk),"code":code},201 if created else 200)

class DepartmentAttribution(FinancialBase):
    @transaction.atomic
    def post(self,request):
        branch=self.scope(request)["branch_id"];role(request,"General Manager")
        class Input(serializers.Serializer):
            department=serializers.UUIDField()
            lines=serializers.ListField(child=serializers.UUIDField(),min_length=1,max_length=200)
            evidence=serializers.CharField(min_length=12,max_length=500)
        s=Input(data=request.data);s.is_valid(raise_exception=True);v=s.validated_data
        Branch.objects.select_for_update().get(pk=branch)
        d=ReportingDepartment.objects.filter(pk=v["department"],branch_id=branch).first()
        if not d or d.created_by_id==request.user.pk:raise ValidationError("Select an independently configured property department.")
        ids=set(v["lines"])
        lines=list(LedgerLine.objects.filter(pk__in=ids,journal__branch_id=branch,journal__status="posted",journal__is_opening=False,account__branch_id=branch).select_related("journal"))
        if len(lines)!=len(ids):raise ValidationError("All selected lines must be posted non-opening lines in your property.")
        for l in lines:
            tag,new=LedgerDepartmentAttribution.objects.get_or_create(line=l,defaults={"department":d,"code_snapshot":d.code,"name_snapshot":d.name,"evidence":v["evidence"],"reviewed_by":request.user})
            if not new and (tag.department_id!=d.pk or tag.evidence!=v["evidence"]):raise ValidationError("Existing attribution is immutable; correction requires a controlled reporting adjustment.")
            if new:record_audit(action="ledger_department_attributed",entity_type="finance.LedgerLine",entity_id=str(l.pk),actor=request.user,metadata={"code":d.code})
        return output({"reviewed":len(lines)})
