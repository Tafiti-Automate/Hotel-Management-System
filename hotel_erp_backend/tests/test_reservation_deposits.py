from datetime import timedelta
from decimal import Decimal as D
from uuid import uuid4
import pytest
from django.test import override_settings
from django.utils import timezone
from apps.finance.ledger_models import LedgerAccount, LedgerJournal, LedgerLine
from apps.finance.ledger_service import approve_journal, post_journal
from apps.finance.models import CashFlow, PaymentMethod
from apps.hospitality.models import CashierSession,Reservation,POSReservation,POSCheck,POSAccountCharge,GuestFolio,ReservationDeposit,ReservationDepositAllocation
from apps.materials_control.models import FiscalPeriod,OutletAssignment
from .test_hospitality_api import operational_context

@pytest.mark.django_db
def test_reservation_deposit_and_matching_receivable_allocation(operational_context):
    c=operational_context
    cashier,employee=c["staff"]("Cashier","deposit-cashier",c["a"])
    gm,gm_employee=c["staff"]("General Manager","deposit-gm",c["a"])
    fm,fm_employee=c["staff"]("Financial Manager","deposit-fm",c["a"])
    OutletAssignment.objects.create(employee=employee,outlet=c["outlet_a"],is_active=True)
    today=timezone.localdate()
    session=CashierSession.objects.create(branch=c["a"],outlet=c["outlet_a"],cashier=employee,opened_at=timezone.now())
    booking=Reservation.objects.create(branch=c["a"],room=c["room_a"],customer=c["guest"],reference="DEP-STAY",arrival_date=today,departure_date=today+timedelta(days=2))
    other=Reservation.objects.create(branch=c["b"],room=c["room_b"],customer=c["guest"],reference="DEP-OTHER",arrival_date=today,departure_date=today+timedelta(days=2))
    restaurant=POSReservation.objects.create(branch=c["a"],outlet=c["outlet_a"],reference="DEP-TABLE",guest_name="Guest",booked_for=timezone.now(),created_by_employee=c["bar_person"])
    period=FiscalPeriod.objects.create(branch=c["a"],name="Deposit period",start_date=today-timedelta(days=2),end_date=today+timedelta(days=5))
    LedgerJournal.objects.create(branch=c["a"],period=period,source_key="opening-deposit",business_date=today-timedelta(days=1),evidence="Opening fixture",is_opening=True,status="posted",prepared_by=employee.user)
    accounts={}
    for code,kind,is_cash in [("CASH","asset",True),("ADV","liability",False),("AR","asset",False),("REV","revenue",False)]:
        accounts[code]=LedgerAccount.objects.create(branch=c["a"],code=code,name=code,kind=kind,is_cash=is_cash,report_group=code)
    PaymentMethod.objects.create(name="Deposit cash")
    url=f"/api/v1/hospitality-cashier-sessions/{session.pk}/"
    data={"kind":"accommodation","booking":str(booking.pk),"request_id":str(uuid4()),"amount":"100000","note":"Received reservation advance","confirmed":True}
    assert cashier.post(url+"collect-deposit/",data,format="json").status_code==400
    cfg={str(c["outlet_a"].pk):{"enabled":True,"native_only":True,"accounts":{"cash":"CASH"},"cash_payment_method":"Deposit cash","deposits":{"enabled":True,"advance_liability_tax_policy_approved":True,"accommodation_enabled":True,"liability_account":"ADV","max_per_booking":"200000"}}}
    with override_settings(POS_CASH_SETTLEMENT_CONFIG=cfg):
        options=cashier.get(url+"deposit-options/").data
        assert {row["id"] for row in options}=={str(booking.pk),str(restaurant.pk)}
        assert cashier.post(url+"collect-deposit/",dict(data,booking=str(other.pk)),format="json").status_code==400
        assert cashier.post(url+"collect-deposit/",dict(data,confirmed=False),format="json").status_code==400
        result=cashier.post(url+"collect-deposit/",data,format="json")
        assert result.status_code==201,result.data
        assert cashier.post(url+"collect-deposit/",data,format="json").status_code==200
        assert cashier.post(url+"collect-deposit/",dict(data,amount="100001",request_id=str(uuid4())),format="json").status_code==400
        pos=cashier.post(url+"collect-deposit/",dict(data,kind="restaurant",booking=str(restaurant.pk),request_id=str(uuid4()),amount="20000"),format="json")
        assert pos.status_code==201,pos.data
        assert cashier.get(url+"cash-summary/").data["expected_cash"]=="120000.00"
    deposit=ReservationDeposit.objects.get(pk=result.data["id"])
    assert CashFlow.objects.filter(reference=deposit.reference).count()==1
    assert deposit.journal.lines.get(account=accounts["ADV"]).credit==D("100000")
    assert deposit.journal.lines.count()==2
    assert c["front"].post(f"/api/v1/hospitality-reservations/{booking.pk}/cancel/",{},format="json").status_code==400
    approve_journal(actor=gm_employee.user,branch_id=c["a"].pk,journal_id=deposit.journal_id)
    post_journal(actor=fm_employee.user,branch_id=c["a"].pk,journal_id=deposit.journal_id)
    folio=GuestFolio.objects.create(branch=c["a"],reservation=booking,opened_by=c["front_person"])
    check=POSCheck.objects.create(branch=c["a"],outlet=c["outlet_a"],reservation=booking,reference="DEP-CHARGE",opened_by=c["bar_person"],status="settled")
    journal=LedgerJournal.objects.create(branch=c["a"],period=period,source_key="test-charge",business_date=today,evidence="Posted receivable fixture",status="posted",prepared_by=employee.user)
    LedgerLine.objects.create(journal=journal,account=accounts["AR"],debit=60000)
    LedgerLine.objects.create(journal=journal,account=accounts["REV"],credit=60000)
    charge=POSAccountCharge.objects.create(pos_check=check,session=session,journal=journal,method="room_charge",customer=c["guest"],folio=folio,reference="DEP-ACCT",fingerprint="a"*64,business_date=today,gross=60000,net=60000,tax=0,cogs=0)
    endpoint=f"/api/v1/financial-reports/deposits/{deposit.pk}/"
    assert fm.get(endpoint+"options/").data[0]["id"]==str(charge.pk)
    allocation={"charge":str(charge.pk),"request_id":str(uuid4()),"amount":"60000","note":"Apply advance to room receivable"}
    assert gm.post(endpoint+"allocate/",allocation,format="json").status_code==403
    applied=fm.post(endpoint+"allocate/",allocation,format="json")
    assert applied.status_code==201,applied.data
    assert fm.post(endpoint+"allocate/",allocation,format="json").status_code==200
    assert fm.post(endpoint+"allocate/",dict(allocation,request_id=str(uuid4()),amount="1"),format="json").status_code==400
    row=ReservationDepositAllocation.objects.get(deposit=deposit)
    assert row.journal.lines.get(account=accounts["ADV"]).debit==D("60000")
    assert row.journal.lines.get(account=accounts["AR"]).credit==D("60000")
    assert CashFlow.objects.count()==2
    assert cashier.get(url+"cash-summary/").data["expected_cash"]=="120000.00"
