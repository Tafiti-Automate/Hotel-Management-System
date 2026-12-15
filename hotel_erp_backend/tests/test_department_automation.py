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
