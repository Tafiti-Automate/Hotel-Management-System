"""Property-local, cutoff-specific evidence for the existing maker/checker night audit.

This module is read-only. All rows are included in reconciliation totals and the
evidence digest; the bounded register is explicitly labelled as such. It never
posts transactions, invents a physical count, or changes the transaction clock.
"""
from collections import defaultdict
from decimal import Decimal
from django.db.models import Q, Sum
from django.utils import timezone
from apps.inventory.models import StoreLocation
from .models import (
    CashierSession, GuestFolio, POSCashReceipt, POSElectronicReceipt,
    POSCashReversal, POSItemReturn, ReservationDeposit, Reservation,
)

ZERO = Decimal("0.00")
REGISTER_LIMIT = 200


def money(value):
    return format(value, ".2f") if value is not None else None


def grouped(query, key, *fields):
    return {row[key]: [row[f"a{i}"] or ZERO for i in range(len(fields))]
            for row in query.order_by().values(key).annotate(**{
                f"a{i}": Sum(field) for i, field in enumerate(fields)
            })}


def get_values(data, key, n=1):
    return data.get(key, [ZERO] * n)


def bounded(rows):
    return {"count": len(rows), "shown": min(len(rows), REGISTER_LIMIT),
            "rows": rows[:REGISTER_LIMIT]}


def department_revenue(branch, lines, blockers):
    """Use recorded reporting department attribution, never HR/outlet guesses."""
    totals = defaultdict(lambda: ZERO)
    evidence = []
    for line in lines.filter(account__kind="revenue").select_related(
        "account", "department_attribution__department",
    ).prefetch_related("department_splits__department").order_by("pk"):
        tag = getattr(line, "department_attribution", None)
        splits = list(line.department_splits.all())
        if (line.account.branch_id != branch or (tag and tag.department.branch_id != branch)
                or (splits and (tag or any(s.department.branch_id != branch for s in splits)
                    or sum((s.debit for s in splits), ZERO) != line.debit
                    or sum((s.credit for s in splits), ZERO) != line.credit))):
            blockers.append("Invalid property or department allocation on a posted revenue line.")
            continue
        portions = [(s.code_snapshot, s.name_snapshot, s.credit - s.debit, str(s.pk)) for s in splits]
        if not portions:
            code, name = (tag.code_snapshot, tag.name_snapshot) if tag else ("UNALLOCATED", "Unallocated — review required")
            portions = [(code, name, line.credit - line.debit, str(tag.pk) if tag else "unallocated")]
        for code, name, value, identity in portions:
            totals[(code, name)] += value
            evidence.append([str(line.pk), identity, code, name, money(value)])
    rows = [dict(code=code, name=name, net=money(value))
            for (code, name), value in sorted(totals.items())]
    return rows, evidence


def revenue_centres(branch, outlet_ids, nights, cash, electronic, sales, refunds, items, blockers):
    """Native-source gross/net/tax, refunds deducted exactly once."""
    key = "pos_check__outlet_id"
    grouped_cash = grouped(cash, key, "gross", "net", "tax")
    grouped_electronic = grouped(electronic, key, "gross", "net", "tax")
    grouped_sales = grouped(sales, key, "gross", "net", "tax")
    full = grouped(refunds, "receipt__pos_check__outlet_id", "amount", "receipt__net", "receipt__tax")
    partial = grouped(items, "snapshot__receipt__pos_check__outlet_id", "snapshot__gross", "snapshot__tax")
    fields = nights.aggregate(gross=Sum("gross"), net=Sum("net"), tax=Sum("tax"))
    rows = [dict(id="accommodation", name="Accommodation", gross=money(fields["gross"] or ZERO),
                 net=money(fields["net"] or ZERO), tax=money(fields["tax"] or ZERO), refunds=money(ZERO))]
    locations = {r.pk: r.name for r in StoreLocation.objects.filter(pk__in=outlet_ids, branch_id=branch)}
    if set(locations) != outlet_ids:
        blockers.append("A native POS source has an invalid property outlet.")
    for oid, name in sorted(locations.items(), key=lambda pair: (pair[1], str(pair[0]))):
        c, e, a, f = [get_values(g, oid, 3) for g in (grouped_cash, grouped_electronic, grouped_sales, full)]
        p = get_values(partial, oid, 2)
        gross = c[0] + e[0] + a[0] - f[0] - p[0]
        net = c[1] + e[1] + a[1] - f[1] - p[0] + p[1]
        tax = c[2] + e[2] + a[2] - f[2] - p[1]
        rows.append(dict(id=str(oid), name=name, gross=money(gross), net=money(net), tax=money(tax), refunds=money(f[0] + p[0])))
    return rows


def folio_register(branch, nights, room_charges, allocations, settlements, deposits, blockers):
    """Outstanding posted guest receivables at cutoff, not today's balance."""
    totals = defaultdict(lambda: dict(charges=ZERO, settlements=ZERO))
    for query, key, field, kind in (
        (nights, "folio_id", "gross", "charges"),
        (room_charges, "folio_id", "gross", "charges"),
        (allocations, "charge__folio_id", "amount", "settlements"),
        (settlements, "folio_id", "amount", "settlements"),
    ):
        for pk, value in grouped(query, key, field).items():
            totals[pk][kind] += value[0]
    # Deposits may belong to a reserved guest without a folio. List only the
    # amounts tied to a confirmed property folio; aggregate advances are separate.
    applied = grouped(allocations, "deposit__reservation_id", "amount")
    applied_bank = grouped(settlements.filter(deposit__isnull=False), "deposit__reservation_id", "amount")
    advances = grouped(deposits, "reservation_id", "amount")
    ids = set(totals)
    rows = []
    for folio in GuestFolio.objects.filter(branch_id=branch, reservation__branch_id=branch).filter(Q(pk__in=ids) | Q(reservation_id__in=advances)).select_related("reservation").order_by("reservation__reference", "pk"):
        values = totals.pop(folio.pk, dict(charges=ZERO, settlements=ZERO))
        balance = values["charges"] - values["settlements"]
        rid = folio.reservation_id
        advance = get_values(advances, rid)[0] - get_values(applied, rid)[0] - get_values(applied_bank, rid)[0]
        if balance < ZERO or advance < ZERO:
            blockers.append("Negative posted amount on a guest folio requires Finance review: " + folio.reservation.reference)
        if balance or advance:
            rows.append(dict(id=str(folio.pk), reference=folio.reservation.reference,
                             charges=money(values["charges"]), settlements=money(values["settlements"]),
                             balance=money(balance), unapplied_advance=money(advance)))
    if totals:
        blockers.append("A posted guest balance has invalid property or folio linkage.")
    return rows


def cashier_register(branch, day, closures, blockers):
    # A shift opened on the cutoff date, or carried into it, must be visible.
    shifts = list(CashierSession.objects.filter(branch_id=branch, opened_at__date__lte=day).filter(
        Q(opened_at__date=day) | Q(closed_at__date__gte=day) | Q(closed_at__isnull=True),
    ).select_related("outlet", "cashier__user").order_by("opened_at", "pk"))
    ids = [s.pk for s in shifts]
    cash = grouped(POSCashReceipt.objects.filter(session_id__in=ids, business_date__lte=day, pos_check__branch_id=branch), "session_id", "gross")
    electronic = grouped(POSElectronicReceipt.objects.filter(session_id__in=ids, business_date__lte=day, pos_check__branch_id=branch), "session_id", "cash_amount")
    refunds = grouped(POSCashReversal.objects.filter(receipt__session_id__in=ids, status="paid", journal__business_date__lte=day, receipt__pos_check__branch_id=branch), "receipt__session_id", "amount")
    items = grouped(POSItemReturn.objects.filter(snapshot__receipt__session_id__in=ids, status="paid", journal__business_date__lte=day, snapshot__receipt__pos_check__branch_id=branch), "snapshot__receipt__session_id", "snapshot__gross")
    deposits = grouped(ReservationDeposit.objects.filter(session_id__in=ids, business_date__lte=day), "session_id", "amount")
    reviewed = {}
    for closure in closures:
        for row in closure.snapshot.get("tills", []):
            if isinstance(row, dict) and row.get("session"):
                reviewed[(closure.outlet_id, row["session"])] = (closure.closed_by_id, row)
    rows = []
    for shift in shifts:
        if shift.outlet.branch_id != branch:
            blockers.append("A till session has invalid property linkage.")
            continue
        received = get_values(cash, shift.pk)[0] + get_values(electronic, shift.pk)[0]
        refunded = get_values(refunds, shift.pk)[0] + get_values(items, shift.pk)[0]
        advanced = get_values(deposits, shift.pk)[0]
        expected = shift.opening_float + received - refunded + advanced
        closed = shift.status == "closed" and shift.closed_at is not None and timezone.localtime(shift.closed_at).date() <= day
        counted = shift.closing_count if closed else None
        variance = counted - expected if counted is not None else None
        reviewer, verified = reviewed.get((shift.outlet_id, str(shift.pk)), (None, {}))
        evidence_matches = bool(reviewer and reviewer != shift.cashier.user_id and all(
            verified.get(key) == value for key, value in (
                ("status", "closed"), ("opening_float", money(shift.opening_float)),
                ("cash_sales", money(received)), ("cash_refunds", money(refunded)),
                ("cash_deposits", money(advanced)), ("expected_cash", money(expected)),
                ("counted_cash", money(counted)), ("variance", money(variance)), ("note", shift.note),
            )
        ))
        state = "open_at_cutoff" if not closed else "count_missing" if counted is None else "balanced" if variance == ZERO else "variance_reviewed" if evidence_matches and len(shift.note.strip()) >= 8 else "variance_unresolved"
        if state == "count_missing":
            blockers.append("Closed cashier shift missing physical cash count: " + str(shift.pk))
        if state == "variance_unresolved":
            blockers.append("Cashier variance requires documented outlet closure and independent review: " + str(shift.pk))
        rows.append(dict(id=str(shift.pk), outlet=shift.outlet.name, cashier=shift.cashier.user.employee_code or shift.cashier.user.get_username(),
                         opened_at=shift.opened_at.isoformat(), closed_at=shift.closed_at.isoformat() if closed else None,
                         opening_float=money(shift.opening_float), cash_sales=money(received), refunds=money(refunded),
                         advances=money(advanced), expected=money(expected), counted=money(counted),
                         variance=money(variance), status=state, note=shift.note if closed else ""))
    return rows


def pending_arrivals(branch, day, blockers):
    rows = []
    for stay in Reservation.objects.filter(branch_id=branch, status=Reservation.STATUS_RESERVED,
                                           arrival_date__lte=day, checked_in_at__isnull=True).order_by("arrival_date", "reference"):
        rows.append(dict(id=str(stay.pk), reference=stay.reference, kind="arrival_pending",
                         arrival=stay.arrival_date.isoformat(), departure=stay.departure_date.isoformat(),
                         reason="Arrival not recorded. Confirm a late arrival, reschedule or use the authorized cancellation/no-show procedure."))
    if rows:
        blockers.append(f"{len(rows)} unresolved reserved arrival(s) at cutoff; review possible no-shows.")
    return rows


def audit_details(*, branch, day, lines, journals, nights, cash, electronic, sales, refunds, items,
                  outlet_ids, closures, posted_nights, posted_pos, posted_apps, posted_settle, posted_deposits,
                  stay_exceptions, blockers, digest):
    revenue = revenue_centres(branch, outlet_ids, nights, cash, electronic, sales, refunds, items, blockers)
    departments, department_evidence = department_revenue(branch, lines, blockers)
    revenue_gl=lines.filter(account__kind="revenue").aggregate(debit=Sum("debit"),credit=Sum("credit"))
    if sum((Decimal(row["net"]) for row in departments), ZERO) != (revenue_gl["credit"] or ZERO)-(revenue_gl["debit"] or ZERO):
        blockers.append("Department revenue allocations do not reconcile to posted GL revenue.")
    folios = folio_register(branch, posted_nights, posted_pos, posted_apps, posted_settle, posted_deposits, blockers)
    cashiers = cashier_register(branch, day, closures, blockers)
    arrivals = pending_arrivals(branch, day, blockers)
    pending = [dict(id=str(pk), reference=ref, date=date.isoformat(), status=status)
               for pk, ref, date, status in journals.exclude(status="posted").order_by("business_date", "source_key", "pk").values_list("pk","source_key","business_date","status")]
    stay_rows = arrivals + stay_exceptions
    variances = [Decimal(row["variance"]) for row in cashiers if row["variance"] is not None]
    return dict(
        schema=1, revenue_centres=bounded(revenue), department_revenue=bounded(departments),
        unallocated_revenue=money(sum((Decimal(x["net"]) for x in departments if x["code"]=="UNALLOCATED"), ZERO)),
        outstanding_folios=bounded(folios), stay_exceptions=bounded(stay_rows), pending_journals=bounded(pending),
        cashier_shifts=bounded(cashiers), shortage=money(-sum((v for v in variances if v < ZERO),ZERO)),
        overage=money(sum((v for v in variances if v > ZERO),ZERO)),
        no_show_candidates=len(arrivals), overstay_candidates=sum(1 for r in stay_exceptions if r["kind"]=="overstay"),
        digest=digest([revenue,departments,department_evidence,folios,stay_rows,pending,cashiers]),
    )
