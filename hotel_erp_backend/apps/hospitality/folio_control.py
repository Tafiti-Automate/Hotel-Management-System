"""Read-only, property-scoped guest statements and native till custody reconciliation."""
from collections import defaultdict
from decimal import Decimal
from django.core.paginator import Paginator
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from .models import (
    AccommodationNight, CashierSession, GuestFolio, ReservationDepositAllocation,
)
from .services import assigned_employee, require_property
from .folio_settlement import charge_rows, valid_charge, checkout_blockers
from .till_reconciliation import till_summary

ZERO = Decimal("0.00")
MANAGEMENT = ("Front Office Manager", "Financial Manager", "General Manager")
FOLIO_ROLES = MANAGEMENT + ("Receptionist",)


def scope(request, roles):
    user = request.user
    if user.is_superuser or not user.groups.filter(name__in=roles).exists():
        raise PermissionDenied("Assigned hotel operations role required.")
    employee = assigned_employee(user)
    require_property(user, employee.branch_id)
    return employee


def money(value):
    return format(value, ".2f")


def response(data):
    result = Response(data)
    result["Cache-Control"] = "no-store"
    return result


class RegisterInput(serializers.Serializer):
    search = serializers.CharField(required=False, allow_blank=True, max_length=120, default="")
    status = serializers.ChoiceField(choices=("all", "open", "closed"), default="all")
    page = serializers.IntegerField(min_value=1, default=1)


def register(request, query):
    filters = RegisterInput(data=request.query_params)
    filters.is_valid(raise_exception=True)
    v = filters.validated_data
    if v["status"] != "all":
        query = query.filter(status=v["status"])
    return v, query


def page_result(query, page, render):
    paginator = Paginator(query, 20)
    if page > paginator.num_pages:
        raise NotFound("Page not found. Return to the first page.")
    current = paginator.page(page)
    return response(dict(count=paginator.count, page=current.number, pages=paginator.num_pages,
                         results=[render(row) for row in current.object_list],
                         retrieved_at=timezone.now().isoformat()))


def folios(employee):
    return GuestFolio.objects.filter(
        branch_id=employee.branch_id, reservation__branch_id=employee.branch_id,
    ).select_related("reservation__customer", "reservation__room", "checkout_record")


def folio_metadata(folio):
    r = folio.reservation
    close = getattr(folio, "checkout_record", None) if folio.status == "closed" else None
    snapshot = close.snapshot if close and isinstance(close.snapshot, dict) else {}
    return dict(id=str(folio.pk), status=folio.status, reference=r.reference,
                guest=snapshot.get("name", "").partition(" · ")[2] or r.customer.name,
                room=close.room_number if close else r.room.number if r.room_id else None,
                arrival=snapshot.get("arrival", r.arrival_date.isoformat()),
                departure=snapshot.get("departure", r.departure_date.isoformat()),
                checked_in_at=r.checked_in_at.isoformat() if r.checked_in_at else None,
                checked_out_at=close.closed_at.isoformat() if close else None,
                checkout_reference=str(close.pk) if close else None)


class FolioCentre(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        employee = scope(request, FOLIO_ROLES)
        v, query = register(request, folios(employee))
        if v["search"]:
            term = v["search"]
            query = query.filter(Q(reservation__reference__icontains=term) |
                                 Q(reservation__customer__name__icontains=term) |
                                 Q(reservation__room__number__icontains=term) |
                                 Q(checkout_record__room_number__icontains=term))
        return page_result(query.order_by("-created_at", "pk"), v["page"], folio_metadata)


def property_header(branch):
    hotel = branch.hotel
    return dict(name=hotel.name if hotel else branch.name,
                property=branch.name, legal_name=hotel.legal_name if hotel else "",
                address=branch.physical_address or branch.location or (hotel.address if hotel else ""),
                city=branch.city, country=branch.country,
                phone=branch.contact or (hotel.phone if hotel else ""),
                email=branch.email or (hotel.email if hotel else ""),
                tin=hotel.tax_identification_number if hotel else "")


def statement_for(request, folio):
    warnings = []
    totals = dict(net=ZERO, tax=ZERO, gross=ZERO, accommodation=ZERO, pos=ZERO,
                  payments=ZERO, applied=ZERO, deposits=ZERO, pending_charges=ZERO,
                  pending_payments=ZERO, pending_deposits=ZERO, pending_allocations=ZERO)
    charges, credits, advances = [], [], []
    targets, deposit_sources = {}, {}
    target_applied, deposit_applied = defaultdict(lambda: ZERO), defaultdict(lambda: ZERO)

    def safe_journal(row):
        return row.journal.branch_id == folio.branch_id and row.journal.status in ("draft", "approved", "posted")

    def journal_fields(row):
        return dict(status=row.journal.status, date=row.journal.business_date.isoformat(),
                    posted_at=row.journal.posted_at.isoformat() if row.journal.posted_at else None,
                    journal_reference=str(row.journal_id))

    for row in charge_rows(folio):
        night = isinstance(row, AccommodationNight)
        if (not valid_charge(row, folio) or not safe_journal(row) or
                row.gross != row.net + row.tax or row.gross <= ZERO or
                row.net < ZERO or row.tax < ZERO):
            warnings.append("A charge has invalid property, journal or amount linkage. Finance review is required.")
            continue
        targets[row.pk] = row
        charges.append(dict(id=str(row.pk), kind="Accommodation" if night else "Room charge",
                            reference=row.journal.source_key if night else row.reference,
                            description="Room night " + str(row.night) if night else "POS room charge",
                            net=money(row.net), tax=money(row.tax), gross=money(row.gross),
                            **journal_fields(row)))
        if row.journal.status == "posted":
            for field in ("net", "tax", "gross"):
                totals[field] += getattr(row, field)
            totals["accommodation" if night else "pos"] += row.gross
        else:
            totals["pending_charges"] += row.gross
    for row in folio.reservation.cash_deposits.select_related("session", "journal", "liability_account"):
        if (row.session.branch_id != folio.branch_id or not safe_journal(row) or
                row.liability_account.branch_id != folio.branch_id or row.liability_account.kind != "liability" or row.amount <= ZERO):
            warnings.append("A reservation advance has invalid property or liability linkage.")
            continue
        deposit_sources[row.pk] = row
        advances.append(dict(id=str(row.pk), reference=row.reference, amount=money(row.amount), **journal_fields(row)))
        totals["deposits" if row.journal.status == "posted" else "pending_deposits"] += row.amount

    def credit(row, target_id, deposit_id, reference):
        target = targets.get(target_id)
        deposit = deposit_sources.get(deposit_id)
        if (not target or not safe_journal(row) or row.amount <= ZERO or
                target.journal.status != "posted" or
                (deposit_id and (not deposit or deposit.journal.status != "posted"))):
            warnings.append("A payment or deposit application has invalid source linkage.")
            return
        target_applied[target_id] += row.amount
        if deposit_id:
            deposit_applied[deposit_id] += row.amount
        kind = "Deposit application" if deposit_id else "Verified bank payment"
        credits.append(dict(id=str(row.pk), kind=kind, reference=reference, target=str(target_id),
                            amount=money(row.amount), **journal_fields(row)))
        posted = row.journal.status == "posted"
        totals[("applied" if posted else "pending_allocations") if deposit_id else
               ("payments" if posted else "pending_payments")] += row.amount

    for row in folio.settlements.select_related("journal", "deposit").order_by("created_at", "pk"):
        if row.branch_id != folio.branch_id:
            warnings.append("A settlement has invalid property linkage.")
            continue
        credit(row, row.night_id or row.charge_id, row.deposit_id, row.reference)
    for row in ReservationDepositAllocation.objects.filter(charge__folio=folio).select_related("journal", "deposit").order_by("created_at", "pk"):
        credit(row, row.charge_id, row.deposit_id, row.deposit.reference)
    if any(value > targets[key].gross for key, value in target_applied.items()):
        warnings.append("A charge is over-allocated.")
    if any(value > deposit_sources[key].amount for key, value in deposit_applied.items()):
        warnings.append("A reservation advance is over-allocated.")
    totals["balance"] = totals["gross"] - totals["payments"] - totals["applied"]
    totals["unapplied_deposits"] = totals["deposits"] - totals["applied"]
    if totals["balance"] < ZERO or totals["unapplied_deposits"] < ZERO:
        warnings.append("Negative balance requires Finance review.")

    from apps.front_office_billing.services import statement as payer_statement
    payer = payer_statement(request.user, folio.pk)
    warnings.extend(payer["integrity_warnings"])
    if Decimal(payer["folio"]["balance"]) != totals["balance"]:
        warnings.append("Payer allocations do not reconcile with the guest folio.")
    if folio.status == "closed":
        checkout = getattr(folio, "checkout_record", None)
        snapshot = checkout.snapshot if checkout and isinstance(checkout.snapshot, dict) else {}
        fields = {"accommodation": "accommodation", "pos": "pos", "payments": "payments",
                  "applied": "applied", "balance": "posted_balance", "unapplied_deposits": "unapplied_deposits"}
        if (not checkout or any(str(snapshot.get(target, "")) == "" for target in fields.values())):
            warnings.append("Final checkout snapshot is unavailable or incomplete.")
        else:
            try:
                if any(Decimal(str(snapshot[target])) != totals[key] for key, target in fields.items()):
                    warnings.append("Posted sources no longer reconcile with the final checkout snapshot.")
            except (ArithmeticError, ValueError, TypeError):
                warnings.append("Final checkout snapshot contains invalid amounts.")
        if any(totals[key] != ZERO for key in ("balance", "unapplied_deposits", "pending_charges",
                                               "pending_payments", "pending_deposits", "pending_allocations")):
            warnings.append("Closed folio contains unsettled or pending amounts.")
    return dict(folio=folio_metadata(folio), property=property_header(folio.branch),
                generated_at=timezone.now().isoformat(), currency="UGX",
                charges=sorted(charges, key=lambda row: (row["date"], row["id"])),
                payments=sorted(credits, key=lambda row: (row["date"], row["id"])),
                deposits=advances, totals={key: money(value) for key, value in totals.items()},
                windows=[{k: w[k] for k in ("id", "name", "kind", "reference", "gross", "posted_settlement", "balance", "pending_settlement")}
                         for w in payer["windows"]],
                warnings=list(dict.fromkeys(warnings)), can_print=not warnings,
                checkout_blockers=checkout_blockers(folio) if folio.status == "open" else [])


class FolioStatement(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, folio_id):
        employee = scope(request, FOLIO_ROLES)
        row = folios(employee).select_related("branch__hotel").filter(pk=folio_id).first()
        if row is None:
            raise NotFound("Folio not found in your property.")
        return response(statement_for(request, row))


def till_row(session):
    owner = session.cashier.user
    result = till_summary(session)
    result.update(id=str(session.pk), cashier=owner.get_full_name() or owner.username,
                  outlet_name=session.outlet.name, opened_at=session.opened_at.isoformat(),
                  closed_at=session.closed_at.isoformat() if session.closed_at else None)
    return result


class CashierControl(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        employee = scope(request, MANAGEMENT)
        v, query = register(request, CashierSession.objects.filter(
            branch_id=employee.branch_id, outlet__branch_id=employee.branch_id,
        ).select_related("cashier__user", "outlet"))
        if v["search"]:
            term = v["search"]
            query = query.filter(Q(outlet__name__icontains=term) | Q(cashier__user__username__icontains=term) |
                                 Q(cashier__user__first_name__icontains=term) | Q(cashier__user__last_name__icontains=term))
        return page_result(query.order_by("-opened_at", "pk"), v["page"], till_row)
