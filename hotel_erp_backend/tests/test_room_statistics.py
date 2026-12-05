from datetime import timedelta
from decimal import Decimal as D
import pytest
from django.utils import timezone
from apps.finance.room_statistics import period_statistics
from apps.finance.ledger_models import LedgerAccount,LedgerJournal,LedgerLine
from apps.materials_control.models import FiscalPeriod
from .test_hospitality_api import operational_context

@pytest.mark.django_db
def test_room_statistics_approval_and_daily_ledger_reconciliation(operational_context):
    c=operational_context
    fm,person=c["staff"]("Financial Manager","room-stats-fm",c["a"])
    gm,_=c["staff"]("General Manager","room-stats-gm",c["a"])
    other,_=c["staff"]("General Manager","room-stats-other",c["b"])
    day=timezone.localdate()-timedelta(days=2)
    root="/api/v1/financial-reports/room-statistics/"
    data={"business_date":day.isoformat(),"available":10,"occupied":8,"paid":7,"room_revenue":"700000","exchange_rate":"3500","evidence":"Night report and approved FX source"}
    assert fm.post(root,dict(data,occupied=11),format="json").status_code==400
    assert fm.post(root,dict(data,business_date=timezone.localdate().isoformat()),format="json").status_code==400
    assert gm.post(root,data,format="json").status_code==403
    created=fm.post(root,data,format="json")
    assert created.status_code==201,created.data
    assert fm.post(root,data,format="json").status_code==200
    assert period_statistics(c["a"].pk,day,day,None,None)[0]=={}
    url=root+created.data["id"]+"/review/"
    decision={"decision":"approved","note":"Independent night report verification"}
    assert other.post(url,decision,format="json").status_code==404
    assert fm.post(url,decision,format="json").status_code==403
    assert gm.post(url,decision,format="json").status_code==200
    result,_=period_statistics(c["a"].pk,day,day,None,None)
    assert result=={8:D(10),9:D(80),11:D(3500)}
    assert period_statistics(c["a"].pk,day,day+timedelta(days=1),None,None)[0]=={}
    period=FiscalPeriod.objects.create(branch=c["a"],name="Room stats",start_date=day-timedelta(days=2),end_date=day+timedelta(days=2))
    room=LedgerAccount.objects.create(branch=c["a"],code="lodging",name="Lodging",kind="revenue",report_group="room")
    cash=LedgerAccount.objects.create(branch=c["a"],code="cash-stats",name="Cash",kind="asset",is_cash=True,report_group="cash")
    opening=LedgerJournal.objects.create(branch=c["a"],period=period,source_key="room-stats-opening",business_date=day-timedelta(days=1),evidence="Opening test fixture",status="posted",is_opening=True,prepared_by=person.user)
    mapping={"lodging":{"row":16,"department":26,"lodging_kpi":True}}
    assert 10 not in period_statistics(c["a"].pk,day,day,mapping,opening)[0]
    journal=LedgerJournal.objects.create(branch=c["a"],period=period,source_key="room-stats-sales",business_date=day,evidence="Posted test room sales",status="posted",prepared_by=person.user)
    LedgerLine.objects.bulk_create([LedgerLine(journal=journal,account=room,credit=700000),LedgerLine(journal=journal,account=cash,debit=700000)])
    result,_=period_statistics(c["a"].pk,day,day,mapping,opening)
    assert result[10]==D(100000) and result[12]==D(20)
    assert fm.get(root,{"start":day.isoformat(),"end":day.isoformat()}).data["room_statistics"][0]["status"]=="approved"
