from django.test import override_settings
from django.utils import timezone
import pytest
from apps.finance.ledger_models import LedgerDepartmentAttribution
from apps.finance.ledger_service import approve_journal, post_journal
from .test_hospitality_api import operational_context
from .test_financial_transaction_integrity import settlement_fixture, assert_one_sale


@pytest.mark.django_db
def test_approved_outlet_mapping_attributes_posted_sale_once(operational_context):
    c=operational_context
    cashier,_,balance,batch,cfg,checks,urls,payloads=settlement_fixture(c)
    fm,finance=c["staff"]("Financial Manager","mapping-fm",c["a"])
    gm,manager=c["staff"]("General Manager","mapping-gm",c["a"])
    root="/api/v1/financial-reports/"
    d=fm.post(root+"department-codes/",{"code":"TEST-BAR","name":"Synthetic bar","evidence":"Approved test code list"},format="json")
    assert d.status_code==201,d.data
    payload={"department":d.data["id"],"outlet":str(c["outlet_b"].pk),"effective_date":str(timezone.localdate()),"evidence":"Approved synthetic allocation"}
    assert fm.post(root+"department-mappings/",payload,format="json").status_code==400
    payload["outlet"]=str(c["outlet_a"].pk)
    mapping=fm.post(root+"department-mappings/",payload,format="json")
    assert mapping.status_code==201,mapping.data
    decision=root+"department-mappings/"+mapping.data["id"]+"/decision/"
    approval={"decision":"approved","note":"Independently checked policy"}
    assert fm.post(decision,approval,format="json").status_code==403
    assert gm.post(decision,approval,format="json").status_code==200
    with override_settings(POS_CASH_SETTLEMENT_CONFIG=cfg):
        response=cashier.post(urls[0],payloads[0],format="json")
        assert response.status_code==201,response.data
    receipt=assert_one_sale(c,balance,batch,checks)
    assert not LedgerDepartmentAttribution.objects.filter(line__journal=receipt.journal).exists()
    approve_journal(actor=manager.user,branch_id=c["a"].pk,journal_id=receipt.journal_id)
    post_journal(actor=finance.user,branch_id=c["a"].pk,journal_id=receipt.journal_id)
    tags=LedgerDepartmentAttribution.objects.filter(line__journal=receipt.journal)
    assert tags.count()==5
    assert set(tags.values_list("code_snapshot",flat=True))=={"TEST-BAR"}
    assert set(tags.values_list("reviewed_by_id",flat=True))=={manager.user_id}
    from apps.finance.department_automation import attribute_posted_journal
    receipt.journal.refresh_from_db()
    assert attribute_posted_journal(receipt.journal)==0
    assert tags.count()==5
    day=str(timezone.localdate())
    report=fm.get(root+"department-journal/",{"start":day,"end":day})
    assert report.status_code==200,report.data
    assert all(r["attribution"]=="automatic" for r in report.data["department_journal"])
    assert report.data["department_totals"][0]["debit"]==report.data["department_totals"][0]["credit"]=="13800.00"


@pytest.mark.django_db
def test_refund_inherits_original_department_and_daily_evidence(operational_context):
    from apps.finance.ledger_models import LedgerLine, ReportingDepartment
    from apps.hospitality.cash_reversal import request_reversal, decide_reversal
    from apps.finance.department_automation import attribute_posted_journal
    c=operational_context
    cashier,employee,balance,batch,cfg,checks,urls,payloads=settlement_fixture(c)
    fm,finance=c["staff"]("Financial Manager","refund-map-fm",c["a"])
    gm,manager=c["staff"]("General Manager","refund-map-gm",c["a"])
    cfg[str(c["outlet_a"].pk)]["refunds"]={"enabled":True,"full_cash_no_stock_recovery_approved":True,"tax_reversal_approved":True}
    day=str(timezone.localdate())
    root="/api/v1/financial-reports/"
    with override_settings(POS_CASH_SETTLEMENT_CONFIG=cfg):
        result=cashier.post(urls[0],payloads[0],format="json")
        assert result.status_code==201,result.data
        receipt=assert_one_sale(c,balance,batch,checks)
        approve_journal(actor=manager.user,branch_id=c["a"].pk,journal_id=receipt.journal_id)
        post_journal(actor=finance.user,branch_id=c["a"].pk,journal_id=receipt.journal_id)
        d=ReportingDepartment.objects.create(branch=c["a"],code="ORIGINAL",name="Original bar",evidence="Synthetic evidence",created_by=finance.user)
        tags=[LedgerDepartmentAttribution(line=l,department=d,code_snapshot=d.code,name_snapshot=d.name,evidence="Reviewed original evidence",reviewed_by=manager.user) for l in receipt.journal.lines.all()]
        # A partial original must not be silently treated as a complete department.
        LedgerDepartmentAttribution.objects.bulk_create(tags)
        reversal,_=request_reversal(employee.user,checks[0],"Synthetic refund request")
        decide_reversal(manager.user,c["a"].pk,reversal.pk,"approve","Verified original receipt")
        result=cashier.post("/api/v1/hospitality-pos-checks/"+str(checks[0].pk)+"/record-cash-refund/",{"confirmed":True,"note":"Synthetic physical cash payout"},format="json")
        assert result.status_code==201,result.data
    reversal.refresh_from_db()
    approve_journal(actor=manager.user,branch_id=c["a"].pk,journal_id=reversal.journal_id)
    post_journal(actor=finance.user,branch_id=c["a"].pk,journal_id=reversal.journal_id)
    inherited=LedgerDepartmentAttribution.objects.filter(line__journal=reversal.journal)
    assert inherited.count()==3
    assert set(inherited.values_list("code_snapshot",flat=True))=={"ORIGINAL"}
    reversal.journal.refresh_from_db()
    assert attribute_posted_journal(reversal.journal)==0
    report=fm.get(root+"department-journal/",{"start":day,"end":day})
    assert report.status_code==200,report.data
    recon=report.data["department_reconciliation"][0]
    assert recon["debit_difference"]==recon["credit_difference"]=="0.00"
    assert recon["unallocated_debit"]==recon["unallocated_credit"]=="0.00"
    assert report.data["department_totals"][0]["revenue"]=="0.00"
    # settlement_fixture provides a placeholder opening journal; complete it for
    # the validated trial balance rather than weakening opening checks.
    from apps.finance.ledger_models import LedgerAccount, LedgerJournal
    opening=LedgerJournal.objects.get(branch=c["a"],is_opening=True)
    equity=LedgerAccount.objects.create(branch=c["a"],code="opening-equity",name="Opening equity",kind="equity",report_group="Equity")
    cash=LedgerAccount.objects.get(branch=c["a"],code="cash")
    LedgerLine.objects.create(journal=opening,account=cash,debit=100)
    LedgerLine.objects.create(journal=opening,account=equity,credit=100)
    daily=fm.get(root+"daily-trial-balance/",{"start":day,"end":day})
    assert daily.status_code==200,daily.data
    assert daily.data["refund_evidence"]==[{"posting":"posted","source":"Full cash refund","amount":"11800.00"}]
