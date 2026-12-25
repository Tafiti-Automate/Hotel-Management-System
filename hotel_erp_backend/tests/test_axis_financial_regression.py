"""Synthetic API financial regression: independently computed cents, custody and payroll."""
from datetime import date, timedelta
from decimal import Decimal as D
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import IntegrityError, transaction
from django.test import override_settings
from django.utils import timezone

from apps.departments.models import Branch
from apps.employees.models import Employee, PayrollAffector, PayrollEntry, PayrollPeriod, PayrollProfile, SalaryAdvance, SalaryAdvanceRepayment
from apps.finance.ledger_models import LedgerJournal, OperationalAccountMapping
from apps.finance.models import CashFlow, PaymentMethod
from apps.inventory.models import Category, InventoryBalance, Item, StoreLocation, UnitOfMeasure
from apps.materials_control.models import FiscalPeriod, OutletAssignment
from apps.sales.models import RetailCashSale
from .test_combined_finance_rehearsal import FIN, RETAIL, amounts, check_report, get, post, setup_finance
from .test_combined_workspace import MODULES, token_client
from .test_hospitality_api import operational_context
from .test_hr_attendance_payroll import payroll_people, record_october_days


def period_uri(ctx):
    return "/api/v1/payroll-periods/" + str(ctx["period"].pk) + "/"


def create_advance(ctx, hr, fm, installment):
    value = post(hr, "/api/v1/salary-advances/", {
        "employee": str(ctx["employee"].pk), "request_date": "2026-10-01",
        "principal_amount": "100000.00", "monthly_installment": installment,
        "reason": "Synthetic staff advance with approved repayment",
    }, 201)
    url = "/api/v1/salary-advances/" + str(value["id"]) + "/"
    post(fm, url + "approve/")
    return value["id"], url


@pytest.mark.django_db
def test_payroll_excludes_future_hires_rejects_cancelled_plans_and_reconciles_gl(payroll_people):
    ctx = payroll_people
    hr = token_client(ctx["preparer"].employee_profile)
    fm = token_client(ctx["finance"].employee_profile)
    record_october_days(ctx)
    future_user = get_user_model().objects.create_user(
        username="audit-future-hire", employee_code="AUD-FUTURE", password="synthetic-only",
    )
    future = Employee.objects.create(user=future_user, branch=ctx["branch"],
        department=ctx["department"], designation="Synthetic future employee", date_joined=date(2026, 11, 1))
    PayrollProfile.objects.create(employee=future, basic_salary=D("3000000.00"),
        local_service_tax_annual=D("120000.00"))
    PayrollAffector.objects.create(branch=ctx["branch"], employee=future,
        name="Future hire allowance", category="housing_allowance", affector_type="earning",
        amount=D("100000.00"), effective_from=date(2026, 10, 1), approved_by=ctx["manager"],
        approved_at=timezone.now(), created_by=ctx["preparer"])
    uri = period_uri(ctx)
    coverage = get(hr, uri+"attendance-coverage/")
    assert coverage["ready"] and coverage["employee_count"] == 1
    assert coverage["employees"][0]["employee"] == str(ctx["employee"].pk)

    stale_id, stale_url = create_advance(ctx, hr, fm, "20000.00")
    post(hr, uri+"calculate/")
    assert PayrollEntry.objects.filter(period=ctx["period"]).count() == 1
    assert not PayrollEntry.objects.filter(period=ctx["period"], employee=future).exists()
    assert PayrollEntry.objects.get(period=ctx["period"]).salary_advance == D("20000.00")
    # A cancellation while payroll is calculated must force a recalculation.
    post(fm, stale_url+"cancel/")
    post(hr, uri+"submit/", expected=400)
    assert ctx["period"].entries.count() == 1
    assert PayrollPeriod.objects.get(pk=ctx["period"].pk).status == "calculated"
    assert not SalaryAdvanceRepayment.objects.exists()

    live_id, live_url = create_advance(ctx, hr, fm, "35555.55")
    post(hr, uri+"calculate/")
    entry = PayrollEntry.objects.get(period=ctx["period"])
    # Independent arithmetic: 30/31 days of 3.1m, 20k overtime, 30k LST,
    # 5%/10% NSSF, PAYE 33750 + 0.30*(2990000-485000).
    assert entry.gross_pay == D("3020000.00")
    assert entry.nssf_employee == D("151000.00") and entry.nssf_employer == D("302000.00")
    assert entry.local_service_tax == D("30000.00") and entry.paye == D("785250.00")
    assert entry.salary_advance == D("35555.55")
    assert entry.total_deductions == D("1001805.55") and entry.net_pay == D("2018194.45")
    # Approved advances are not deletable, including by Payroll Officer.
    assert hr.delete(live_url).status_code == 400
    post(hr, uri+"submit/")
    post(fm, live_url+"cancel/", expected=400)
    post(hr, uri+"approve/", expected=403)
    post(fm, uri+"approve/")
    post(fm, live_url+"cancel/", expected=400)
    post(fm, uri+"post/")
    post(fm, uri+"post/", expected=400)
    assert SalaryAdvanceRepayment.objects.count() == 1
    assert SalaryAdvanceRepayment.objects.get().amount == D("35555.55")
    assert SalaryAdvance.objects.get(pk=live_id).balance == D("64444.45")
    cancelled = SalaryAdvance.objects.get(pk=stale_id)
    assert cancelled.status == "cancelled" and cancelled.balance == D("100000.00")

    # Real independently approved ledger accrual from the calculated, posted
    # payroll, not a fabricated payroll entry or an imported accounting total.
    manager_user = get_user_model().objects.create_user(username="audit-payroll-gm",
        employee_code="AUD-PAY-GM", password="synthetic-only")
    manager_user.groups.add(Group.objects.get(name="General Manager"))
    manager = Employee.objects.create(user=manager_user, branch=ctx["branch"],
        department=ctx["department"], designation="General Manager")
    gm = token_client(manager)
    start, end = date(2026, 9, 30), date(2026, 10, 31)
    FiscalPeriod.objects.create(branch=ctx["branch"], name="Synthetic payroll GL",
        start_date=start, end_date=end)
    for code, kind in (("bank","asset"),("advance","asset"),("capital","equity"),
        ("gross","expense"),("employer","expense"),("nssf","liability"),
        ("paye","liability"),("lst","liability"),("net","liability")):
        post(fm, FIN+"accounts/", {"code":code,"name":code,"kind":kind,
             "report_group":code,"is_cash":code=="bank"}, 201)
    opening = post(fm, FIN+"journals/", {"source_key":"synthetic-payroll-opening",
        "business_date":str(start),"is_opening":True,"evidence":"Verified synthetic advance, bank and capital",
        "lines":[{"account":"bank","debit":"1000000.00"},
                 {"account":"advance","debit":"100000.00"},
                 {"account":"capital","credit":"1100000.00"}]}, 201)
    jurl = FIN+"journals/"+str(opening["id"])+"/"
    post(gm,jurl+"approve/"); post(fm,jurl+"post/")
    data = {"period":str(ctx["period"].pk),
        "mapping":{"departments":{str(ctx["department"].pk):{"gross":"gross","employer":"employer"}},
                   "credits":{"nssf_total":"nssf","paye":"paye","local_service_tax":"lst",
                              "salary_advance":"advance","net_pay":"net"}},
        "evidence":"Synthetic finalized payroll reconciliation","confirmed":True}
    accrual = post(fm,FIN+"payroll-accruals/",data,201)
    post(fm,FIN+"payroll-accruals/",data,400)
    journal = LedgerJournal.objects.get(pk=accrual["journal"])
    lines = {l.account.code:(l.debit,l.credit) for l in journal.lines.select_related("account")}
    assert lines == {"gross":(D("3020000"),D(0)),"employer":(D("302000"),D(0)),
                     "nssf":(D(0),D("453000")),"paye":(D(0),D("785250")),
                     "lst":(D(0),D("30000")),"advance":(D(0),D("35555.55")),
                     "net":(D(0),D("2018194.45"))}
    assert sum(d for d,c in lines.values()) == sum(c for d,c in lines.values()) == D("3322000")
    journal_uri = FIN+"journals/"+str(journal.pk)+"/"
    post(fm,journal_uri+"post/",expected=400)
    post(gm,journal_uri+"approve/"); post(fm,journal_uri+"post/")
    post(fm,journal_uri+"post/",expected=400)
    report = get(fm, FIN+"statements/", {"start":"2026-10-01","end":str(end)})
    profit = amounts(report,"profit_and_loss")
    balance = amounts(report,"balance_sheet")
    cash = amounts(report,"cash_flow")
    assert profit["Net profit / loss"] == D("-3322000")
    assert balance["Total assets"] == D("1064444.45")
    assert balance["Total liabilities"] == D("3286444.45")
    assert balance["Total equity"] == D("-2222000.00")
    assert balance["Unreconciled difference"] == 0
    assert cash["Opening Cash"] == cash["Closing Cash"] == D("1000000.00")
    assert cash["Operating"] == cash["Difference"] == 0


@pytest.mark.django_db
def test_payroll_post_rechecks_invalidated_advance_and_closed_period(payroll_people):
    ctx = payroll_people
    hr = token_client(ctx["preparer"].employee_profile)
    fm = token_client(ctx["finance"].employee_profile)
    record_october_days(ctx)
    aid, _ = create_advance(ctx, hr, fm, "20000.00")
    uri = period_uri(ctx)
    post(hr, uri+"calculate/"); post(hr, uri+"submit/"); post(fm, uri+"approve/")
    # Synthetic historical/import inconsistency: even if API safeguards are
    # bypassed and approval is invalidated, posting must fail atomically.
    SalaryAdvance.objects.filter(pk=aid).update(status="cancelled")
    post(fm, uri+"post/", expected=400)
    assert not SalaryAdvanceRepayment.objects.exists()
    SalaryAdvance.objects.filter(pk=aid).update(status="approved")
    FiscalPeriod.objects.create(branch=ctx["branch"], name="Closed payroll month",
        start_date=date(2026,10,1), end_date=date(2026,10,31), status="closed")
    post(fm, uri+"post/", expected=400)
    assert PayrollPeriod.objects.get(pk=ctx["period"].pk).status == "approved"
    assert SalaryAdvance.objects.get(pk=aid).balance == D("100000.00")
    assert not SalaryAdvanceRepayment.objects.exists()


@pytest.mark.django_db
def test_retail_mixed_vat_rounding_and_posted_gl_reconcile_exact_cents(operational_context):
    c = operational_context
    branch = Branch.objects.create(name="Synthetic mixed VAT market")
    outlet = StoreLocation.objects.create(branch=branch, name="Synthetic VAT till")
    _, cashier = c["staff"]("Cashier","vat-cashier",branch)
    _, controller = c["staff"]("Cost Controller","vat-controller",branch)
    _, finance = c["staff"]("Financial Manager","vat-finance",branch)
    _, manager = c["staff"]("General Manager","vat-manager",branch)
    cc, cash, fm, gm = map(token_client,(controller,cashier,finance,manager))
    OutletAssignment.objects.create(employee=cashier,outlet=outlet,is_active=True)
    day = timezone.localdate()
    unit = UnitOfMeasure.objects.create(name="Synthetic VAT unit",abbreviation="VATU")
    category = Category.objects.create(name="Synthetic VAT products")
    PaymentMethod.objects.create(name="Synthetic VAT cash")
    # gross: 10.03 + 3*1.00 + 2.35 + 4.21 = 19.59.
    # Line-inclusive VAT: 1.53 + 0.46 + 0 + 0 = 1.99; COGS 5.67.
    options = [("standard","18","10.03","1","2.25"),
               ("standard","18","1.00","3","0.27"),
               ("zero","0","2.35","1","1.03"),
               ("exempt","0","4.21","1","1.58")]
    with override_settings(AXIS_DEPLOYMENT_PROFILE="combined", AXIS_INDUSTRY_MODULES=MODULES,
            AXIS_COMBINED_BRANCH_SECTORS={str(c["a"].pk):"hospitality",str(branch.pk):"retail"},
            AXIS_RETAIL_CASH_PILOT=True, AXIS_RETAIL_FISCAL_POLICY="internal_test",
            AXIS_RETAIL_CASH_PAYMENT_METHOD="Synthetic VAT cash"):
        setup_finance(branch,day,fm,gm,D("20"),D("51.30"))
        OperationalAccountMapping.objects.create(branch=branch,outlet=outlet,profile="pos_cash",
            accounts={k:k for k in ("cash","inventory","revenue","tax","cogs")},
            status="approved",prepared_by=finance.user,reviewed_by=manager.user,
            evidence="Synthetic mixed VAT mapping",review_note="Verified synthetic policy",reviewed_at=timezone.now())
        basket = {"store":str(outlet.pk),"lines":[]}
        for i,(kind,rate,price,quantity,cost) in enumerate(options):
            item = Item.objects.create(category=category,name=f"Synthetic VAT {i}",
                sku=f"MIXVAT-{i}",unit="piece",base_unit=unit,reorder_level=0,business_type="resale_revenue")
            InventoryBalance.objects.create(item=item,store=outlet,quantity_in_stock=10,weighted_average_cost=D(cost))
            offer = post(cc,"/api/v1/retail-catalogue/",{
                "store":str(outlet.pk),"item":str(item.pk),"unit":str(unit.pk),"barcodes":[f"0034{i}"],
                "price":{"effective_date":str(day),"retail_price":price,"tax_category":kind,
                         "tax_rate":rate,"evidence":"Synthetic verified VAT price"}},201)
            basket["lines"].append({"offer":offer["id"],"quantity":quantity})
        quote = post(cash,RETAIL+"quote/",basket)
        assert tuple(D(quote[k]) for k in ("gross","net","tax")) == (D("19.59"),D("17.60"),D("1.99"))
        till = post(cash,RETAIL+"tills/",{"store":str(outlet.pk),"opening_float":"20"},201)
        req = dict(basket,till=till["id"],request_key=str(uuid4()),fingerprint=quote["fingerprint"],
                   tendered="20.00",confirmed=True)
        result = post(cash,RETAIL+"cash/",req,201)
        assert post(cash,RETAIL+"cash/",req)["receipt_number"] == result["receipt_number"]
        sale = RetailCashSale.objects.get(till_id=till["id"])
        assert (sale.gross,sale.net,sale.tax,sale.cogs,sale.change) == (D("19.59"),D("17.60"),D("1.99"),D("5.67"),D("0.41"))
        assert result["tax_breakdown"] == [
            {"category":"standard","rate":"18","net":"11.04","tax":"1.99","gross":"13.03"},
            {"category":"zero","rate":"0","net":"2.35","tax":"0.00","gross":"2.35"},
            {"category":"exempt","rate":"0","net":"4.21","tax":"0.00","gross":"4.21"},
        ]
        # A valid cent-valued receipt must survive both database engines,
        # and even an ORM update bypassing model immutability must not break
        # either exact monetary equation.
        for field in ("net", "change"):
            with pytest.raises(IntegrityError), transaction.atomic():
                RetailCashSale.objects.filter(pk=sale.pk).update(**{field:getattr(sale,field)+D("0.01")})
        sale.refresh_from_db()
        assert (sale.gross,sale.net,sale.tax,sale.change) == (D("19.59"),D("17.60"),D("1.99"),D("0.41"))
        assert CashFlow.objects.filter(reference=sale.receipt_number).count() == 1
        assert sum(l.debit for l in sale.journal.lines.all()) == sum(l.credit for l in sale.journal.lines.all()) == D("25.26")
        url = FIN+"journals/"+str(sale.journal_id)+"/"
        post(gm,url+"approve/"); post(fm,url+"post/")
        post(fm,url+"post/",expected=400)
        closed = post(cash,RETAIL+"tills/"+till["id"]+"/close/",{"closing_count":"39.59"})
        assert D(closed["variance"]) == 0
        check_report(fm,day,revenue=D("17.60"),cogs=D("5.67"),opening_cash=D("20"),
            gross=D("19.59"),inventory=D("45.63"),liabilities=D("1.99"),equity=D("83.23"))


@pytest.mark.django_db
def test_partial_bank_receipts_reserve_remaining_ar_and_reconcile_final_cents(operational_context):
    from apps.hospitality.models import CashierSession, CustomerCreditReceipt, POSAccountCharge, POSCheck
    c = operational_context
    branch = c["a"]
    _, finance = c["staff"]("Financial Manager","audit-credit-finance",branch)
    _, manager = c["staff"]("General Manager","audit-credit-manager",branch)
    fm, gm = token_client(finance), token_client(manager)
    day = timezone.localdate()
    opening_date, charge_date = day-timedelta(days=2), day-timedelta(days=1)
    FiscalPeriod.objects.create(branch=branch,name="Synthetic credit receipts",
        start_date=opening_date,end_date=day+timedelta(days=1))
    for code,kind in (("bank","asset"),("capital","equity"),("ar","asset"),
                      ("revenue","revenue"),("tax","liability")):
        post(fm,FIN+"accounts/",{"code":code,"name":code,"kind":kind,
            "report_group":code,"is_cash":code=="bank"},201)
    opening = post(fm,FIN+"journals/",{"source_key":"synthetic-credit-opening",
        "business_date":str(opening_date),"is_opening":True,"evidence":"Verified synthetic opening cash",
        "lines":[{"account":"bank","debit":"50.00"},{"account":"capital","credit":"50.00"}]},201)
    opening_uri = FIN+"journals/"+str(opening["id"])+"/"
    post(gm,opening_uri+"approve/");post(fm,opening_uri+"post/")
    original = post(fm,FIN+"journals/",{"source_key":"synthetic-credit-original",
        "business_date":str(charge_date),"evidence":"Synthetic approved guest charge",
        "lines":[{"account":"ar","debit":"118.01"},{"account":"revenue","credit":"100.01"},
                 {"account":"tax","credit":"18.00"}]},201)
    original_uri = FIN+"journals/"+str(original["id"])+"/"
    post(gm,original_uri+"approve/");post(fm,original_uri+"post/")
    # A fixture supplies the existing independently verified source charge;
    # every receipt, reservation of receivable and journal transition below
    # is exercised through the authenticated finance API.
    check = POSCheck.objects.create(branch=branch,outlet=c["outlet_a"],reference="AUDIT-CREDIT-CHECK",
                                    opened_by=finance,status="settled")
    session = CashierSession.objects.create(branch=branch,outlet=c["outlet_a"],cashier=finance,
                                            opened_at=timezone.now(),status="closed")
    charge = POSAccountCharge.objects.create(pos_check=check,session=session,journal_id=original["id"],
        method="credit_sale",customer=c["guest"],reference="AUDIT-CREDIT",fingerprint="a"*64,
        business_date=charge_date,gross=D("118.01"),net=D("100.01"),tax=D("18.00"),cogs=D("0"))
    url=FIN+"customer-credit-receipts/"
    report_url=FIN+"customer-receivables/"
    payload = {"charge":str(charge.pk),"amount":"69.99","bank_account":"bank",
        "reference":"BANK-AUDIT-001","evidence":"Verified synthetic bank statement entry","verified":True}
    first=post(fm,url,payload,201)
    post(fm,url,dict(payload,reference="bank-audit-001"),400)
    post(fm,url,dict(payload,reference="BANK-AUDIT-002",amount="48.03"),400)
    assert D(get(fm,url)["credit_targets"][0]["available"]) == D("48.02")
    assert D(get(fm,report_url,{"as_of":str(day)})["customer_receivables"][0]["balance"]) == D("118.01")
    second=post(fm,url,dict(payload,reference="BANK-AUDIT-002",amount="48.02"),201)
    assert not get(fm,url)["credit_targets"]
    post(fm,url,dict(payload,reference="BANK-AUDIT-003",amount="0.01"),400)
    for receipt, expected in ((first,D("48.02")),(second,D("0.00"))):
        receipt_uri=FIN+"journals/"+str(receipt["journal"])+"/"
        post(fm,receipt_uri+"post/",expected=400)
        post(gm,receipt_uri+"approve/");post(fm,receipt_uri+"post/")
        post(fm,receipt_uri+"post/",expected=400)
        result=get(fm,report_url,{"as_of":str(day)})
        assert sum(D(row["balance"]) for row in result["customer_receivables"]) == expected
        assert all(D(row["difference"])==0 for row in result["ar_summary"])
    assert CustomerCreditReceipt.objects.filter(charge=charge).count()==2
    assert sum(r.amount for r in CustomerCreditReceipt.objects.filter(charge=charge)) == D("118.01")
    report=get(fm,FIN+"statements/",{"start":str(charge_date),"end":str(day)})
    balance=amounts(report,"balance_sheet");profit=amounts(report,"profit_and_loss")
    cash=amounts(report,"cash_flow");indirect=amounts(report,"cash_flow_indirect")
    assert balance["Total assets"]==D("168.01") and balance["Total equity"]==D("150.01")
    assert balance["Total liabilities"]==D("18.00") and balance["Unreconciled difference"]==0
    assert profit["Net profit / loss"]==D("100.01")
    assert cash["Opening Cash"]==D("50.00") and cash["Closing Cash"]==D("168.01")
    assert cash["Operating"]==D("118.01") and cash["Difference"]==0
    assert indirect["Difference from direct operating cash"]==0
