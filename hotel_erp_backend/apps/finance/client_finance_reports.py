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
from apps.hospitality.models import POSCashReceipt, POSElectronicReceipt, ReservationDeposit, POSCashReversal, POSItemReturn, FolioSettlement, CustomerCreditReceipt
from .financial_reports import FinancialBase, DateInput, checked
from .ledger_service import posted_statements
from .ledger_models import LedgerLine, LedgerAccount, LedgerJournal, ReportingDepartment, LedgerDepartmentAttribution, DepartmentSourceMapping, LedgerDepartmentSplit, SharedCostAllocation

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

        # Registered source evidence remains distinct from GL cash and from deposits applied noncash.
        payments=defaultdict(lambda:ZERO)
        for f in FolioSettlement.objects.filter(branch_id=branch,folio__branch_id=branch,journal__branch_id=branch,journal__business_date__range=(start,end)).select_related("journal"):
            payments[(f.journal.status,"Guest folio deposit application" if f.deposit_id else "Guest folio bank receipt")]+=f.amount
        for f in CustomerCreditReceipt.objects.filter(branch_id=branch,journal__branch_id=branch,journal__business_date__range=(start,end)).select_related("journal"):
            payments[(f.journal.status,"Customer credit bank receipt")]+=f.amount
        from apps.sales.models import RetailCashSale, RetailCashReturn
        for sale in RetailCashSale.objects.filter(till__store__branch_id=branch,journal__branch_id=branch,business_date__range=(start,end)).select_related('journal'):
            payments[(sale.journal.status,'Retail cash receipt')]+=sale.gross
        refunds=defaultdict(lambda:ZERO)
        for refund in RetailCashReturn.objects.filter(sale__till__store__branch_id=branch,journal__branch_id=branch,journal__business_date__range=(start,end),status='paid').select_related('journal'):
            refunds[(refund.journal.status,'Retail cash refund')]+=refund.gross
        for f in POSCashReversal.objects.filter(status="paid",receipt__pos_check__branch_id=branch,journal__branch_id=branch,journal__business_date__range=(start,end)).select_related("journal"):
            refunds[(f.journal.status,"Full cash refund")]+=f.amount
        for f in POSItemReturn.objects.filter(status="paid",snapshot__receipt__pos_check__branch_id=branch,journal__branch_id=branch,journal__business_date__range=(start,end)).select_related("journal","snapshot"):
            refunds[(f.journal.status,"Item cash refund")]+=f.snapshot.gross
        summary=[{"label":"Posted net revenue (credit less debit)","amount":money(revenue)},
                 {"label":"Posted net cash-equivalent inflows by journal","amount":money(inflow)},
                 {"label":"Posted net cash-equivalent outflows by journal","amount":money(outflow)},
                 {"label":"Selected tax liability credits","amount":money(tax_credit) if tax_accounts else None},
                 {"label":"Selected tax liability debits","amount":money(tax_debit) if tax_accounts else None},
                 {"label":"Selected net tax liability movement","amount":money(tax_credit-tax_debit) if tax_accounts else None}]
        return output({"trial_balance":rows,"totals":[totals(rows)],"daily_summary":summary,
                       "tax_accounts":[{"code":a.code,"name":a.name} for a in chart.filter(kind="liability")],
                       "pos_collections":[{"posting":s,"channel":c,"amount":money(v)} for (s,c),v in sorted(receipts.items()) if v],
                       "other_payment_evidence":[{"posting":s,"source":c,"amount":money(v)} for (s,c),v in sorted(payments.items())],
                       "refund_evidence":[{"posting":s,"source":c,"amount":money(v)} for (s,c),v in sorted(refunds.items())],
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
        for l in qs.select_related("account","journal","department_attribution__department").prefetch_related("department_splits__department").order_by("journal__business_date","journal__source_key","account__code","pk"):
            if l.account.branch_id!=branch:raise ValidationError("Cross-property ledger data detected.")
            tag=getattr(l,"department_attribution",None)
            if tag and tag.department.branch_id!=branch:raise ValidationError("Cross-property department attribution.")
            splits=list(l.department_splits.all())
            if splits:
                if tag or any(s.department.branch_id!=branch for s in splits) or sum((s.debit for s in splits),ZERO)!=l.debit or sum((s.credit for s in splits),ZERO)!=l.credit:
                    raise ValidationError("Department split does not reconcile to its posted ledger line.")
                portions=[(s.code_snapshot,s.name_snapshot,s.debit,s.credit,("shared cost split" if s.evidence.startswith("Shared cost ") else "payroll split"),str(s.pk)) for s in splits]
            else:
                code,name=(tag.code_snapshot,tag.name_snapshot) if tag else ("UNALLOCATED","Unallocated — review required")
                mode=("inherited" if tag.evidence.startswith("Inherited original journal ") else "automatic" if tag.evidence.startswith("Approved source mapping ") else "reviewed") if tag else "unallocated"
                portions=[(code,name,l.debit,l.credit,mode,str(l.pk))]
            for code,name,debit,credit,mode,identity in portions:
                g=grouped[(code,name)];g["debit"]+=debit;g["credit"]+=credit
                if l.account.kind=="revenue":g["revenue"]+=credit-debit
                if l.account.kind=="expense":g["expense"]+=debit-credit
                if l.account.kind=="liability":g["liability_credit"]+=credit;g["liability_debit"]+=debit
                rows.append(dict(id=identity,department_code=code,department=name,business_date=l.journal.business_date,
                                 journal=l.journal.source_key,account=l.account.code,account_name=l.account.name,
                                 kind=l.account.kind,debit=money(debit),credit=money(credit),attribution=mode))
                if len(rows)>30000:raise ValidationError("More than 30,000 allocation rows. Narrow the reporting interval.")
        from apps.inventory.models import StoreLocation
        from apps.departments.models import Department
        from apps.employees.models import Employee, PayrollEntry
        department_ids=set(Employee.objects.filter(branch_id=branch).values_list("department_id",flat=True)) | set(PayrollEntry.objects.filter(period__branch_id=branch).values_list("department_id",flat=True))
        gl=qs.aggregate(debit=Sum("debit"),credit=Sum("credit"))
        gd=sum((g["debit"] for g in grouped.values()),ZERO);gc=sum((g["credit"] for g in grouped.values()),ZERO)
        ud=sum((g["debit"] for (code,name),g in grouped.items() if code=="UNALLOCATED"),ZERO)
        uc=sum((g["credit"] for (code,name),g in grouped.items() if code=="UNALLOCATED"),ZERO)
        from .shared_cost_allocation import proposal_row
        proposals=SharedCostAllocation.objects.filter(line__in=qs).select_related("line__journal","line__account","prepared_by","reviewed_by").order_by("-created_at")
        return output({"shared_cost_proposals":[proposal_row(p) for p in proposals],
                       "department_reconciliation":[{"gl_debit":money(gl["debit"] or ZERO),"gl_credit":money(gl["credit"] or ZERO),"department_debit":money(gd),"department_credit":money(gc),"debit_difference":money(gd-(gl["debit"] or ZERO)),"credit_difference":money(gc-(gl["credit"] or ZERO)),"unallocated_debit":money(ud),"unallocated_credit":money(uc)}],
                       "department_mappings":[{"id":str(m.pk),"scope":m.scope_key,"department":m.department.code,"effective_date":m.effective_date,"status":m.status,"evidence":m.evidence,"review_note":m.review_note} for m in DepartmentSourceMapping.objects.filter(branch_id=branch).select_related("department").order_by("-created_at")],
                       "mapping_payroll_departments":[{"id":str(d.pk),"name":d.name} for d in Department.objects.filter(pk__in=department_ids).order_by("name")],
                       "mapping_outlets":[{"id":str(o.pk),"name":o.name} for o in StoreLocation.objects.filter(branch_id=branch,is_active=True,is_virtual_transit=False).order_by("name")],
                       "department_journal":rows,"department_totals":[dict(department_code=c,department=n,**{k:money(v) for k,v in g.items()}) for (c,n),g in sorted(grouped.items())],
                       "departments":[{"id":str(d.pk),"code":d.code,"name":d.name} for d in ReportingDepartment.objects.filter(branch_id=branch)],
                       "notices":[{"label":"All posted non-opening amounts are included exactly once, including reconciled payroll/shared-cost splits and unallocated amounts. Liability columns include taxes and other liabilities; inspect account detail. Approved source mappings apply at future posting; no historical backfill. Payroll splits use finalized payroll evidence; shared costs use independently reviewed bases. Only expense debit lines are split; counterpart accounts remain as recorded."}]})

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
        if LedgerDepartmentSplit.objects.filter(line__in=lines).exists():raise ValidationError("Split allocations cannot be overwritten by whole-line attribution.")
        if SharedCostAllocation.objects.filter(line__in=lines,status="draft").exists():raise ValidationError("Resolve pending shared cost proposals before whole-line attribution.")
        for l in lines:
            tag,new=LedgerDepartmentAttribution.objects.get_or_create(line=l,defaults={"department":d,"code_snapshot":d.code,"name_snapshot":d.name,"evidence":v["evidence"],"reviewed_by":request.user})
            if not new and (tag.department_id!=d.pk or tag.evidence!=v["evidence"]):raise ValidationError("Existing attribution is immutable; correction requires a controlled reporting adjustment.")
            if new:record_audit(action="ledger_department_attributed",entity_type="finance.LedgerLine",entity_id=str(l.pk),actor=request.user,metadata={"code":d.code})
        return output({"reviewed":len(lines)})

class DepartmentMappings(FinancialBase):
    @transaction.atomic
    def post(self,request):
        from apps.inventory.models import StoreLocation
        from .ledger_models import DepartmentSourceMapping
        branch=self.scope(request)["branch_id"];role(request,"Financial Manager")
        class Input(serializers.Serializer):
            department=serializers.UUIDField()
            outlet=serializers.UUIDField(required=False,allow_null=True,default=None)
            payroll_department=serializers.UUIDField(required=False,allow_null=True,default=None)
            effective_date=serializers.DateField()
            evidence=serializers.CharField(min_length=12,max_length=500)
        s=Input(data=request.data);s.is_valid(raise_exception=True);v=s.validated_data
        Branch.objects.select_for_update().get(pk=branch)
        d=ReportingDepartment.objects.filter(pk=v["department"],branch_id=branch).first()
        if not d:raise ValidationError("Select a property reporting department.")
        outlet=v["outlet"]
        if outlet and not StoreLocation.objects.filter(pk=outlet,branch_id=branch,is_active=True,is_virtual_transit=False).exists():
            raise ValidationError("Select a physical outlet in this property.")
        payroll=v["payroll_department"]
        if payroll and outlet:raise ValidationError("Choose one source type.")
        if payroll:
            from apps.employees.models import Employee, PayrollEntry
            if not (Employee.objects.filter(branch_id=branch,department_id=payroll).exists() or PayrollEntry.objects.filter(period__branch_id=branch,department_id=payroll).exists()):
                raise ValidationError("Select a payroll department in this property.")
        key="payroll:"+str(payroll) if payroll else "outlet:"+str(outlet) if outlet else "accommodation"
        existing=DepartmentSourceMapping.objects.filter(branch_id=branch,scope_key=key,status__in=("draft","approved")).first()
        if existing:
            if existing.department_id==d.pk and existing.effective_date==v["effective_date"] and existing.evidence==v["evidence"] and existing.prepared_by_id==request.user.pk:
                return output({"id":str(existing.pk),"status":existing.status})
            raise ValidationError("An active mapping already exists. No automatic overwrite is permitted.")
        if v["effective_date"]<timezone.localdate():raise ValidationError("Effective date cannot precede today.")
        row=DepartmentSourceMapping.objects.create(branch_id=branch,scope_key=key,department=d,effective_date=v["effective_date"],evidence=v["evidence"],prepared_by=request.user)
        record_audit(action="department_mapping_prepared",entity_type="finance.DepartmentSourceMapping",entity_id=str(row.pk),actor=request.user,metadata={"scope":key})
        return output({"id":str(row.pk),"status":row.status},201)


class DepartmentMappingDecision(FinancialBase):
    @transaction.atomic
    def post(self,request,mapping_id):
        from .ledger_models import DepartmentSourceMapping
        branch=self.scope(request)["branch_id"];role(request,"General Manager")
        class Input(serializers.Serializer):
            decision=serializers.ChoiceField(choices=("approved","rejected"))
            note=serializers.CharField(min_length=12,max_length=500)
        s=Input(data=request.data);s.is_valid(raise_exception=True);v=s.validated_data
        Branch.objects.select_for_update().get(pk=branch)
        row=DepartmentSourceMapping.objects.select_for_update().filter(pk=mapping_id,branch_id=branch,department__branch_id=branch).first()
        if not row or row.prepared_by_id==request.user.pk:raise ValidationError("Independent property mapping review required.")
        if row.status==v["decision"] and row.reviewed_by_id==request.user.pk and row.review_note==v["note"]:
            return output({"status":row.status})
        if row.status!="draft":raise ValidationError("Only draft mappings may be reviewed.")
        if v["decision"]=="approved" and row.effective_date<timezone.localdate():raise ValidationError("Reject and resubmit with a current or future effective date.")
        row.status=v["decision"];row.review_note=v["note"];row.reviewed_by=request.user;row.reviewed_at=timezone.now()
        row.save(update_fields=["status","review_note","reviewed_by","reviewed_at"])
        record_audit(action="department_mapping_"+row.status,entity_type="finance.DepartmentSourceMapping",entity_id=str(row.pk),actor=request.user,metadata={"scope":row.scope_key})
        return output({"status":row.status})
