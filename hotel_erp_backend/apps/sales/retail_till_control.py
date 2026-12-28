"""Retail trading deadlines and recorded cash custody; never manufacture cash."""
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.audit_logs.services import record_audit
from apps.departments.models import Branch
from apps.inventory.models import StoreLocation
from apps.inventory.retail_catalogue import context, output, store_for
from apps.notifications.services import notify_employee
from .models import RetailTradingHours, RetailTill, RetailCashReturn

ZERO = Decimal("0.00")
WARNING = timedelta(minutes=30)
REVIEW_ROLES = ("General Manager", "Financial Manager")


def local_time(day, hour):
    return timezone.make_aware(datetime.combine(day, hour), timezone.get_default_timezone())


def midnight(day):
    return local_time(day + timedelta(days=1), time.min)


def window(store, now=None):
    now = now or timezone.now()
    day = timezone.localdate(now)
    policy = RetailTradingHours.objects.filter(store=store).first()
    enabled = bool(policy and policy.enabled)
    opening = local_time(day, policy.opens_at) if enabled else local_time(day, time.min)
    closing = local_time(day, policy.closes_at) if enabled else midnight(day)
    return {
        "store": str(store.pk), "name": store.name, "enabled": enabled,
        "opens_at": policy.opens_at.strftime("%H:%M") if policy else "08:00",
        "closes_at": policy.closes_at.strftime("%H:%M") if policy else "22:00",
        "opening_at": opening.isoformat(), "cutoff_at": closing.isoformat(),
        "can_open": opening <= now < closing,
    }


def deadline(till):
    return till.cutoff_at or midnight(till.business_date)


def trading_state(till, now=None):
    now = now or timezone.now()
    if till.status != "open":
        return "closed"
    cutoff = deadline(till)
    if till.business_date != timezone.localdate(now) or now >= cutoff:
        return "awaiting_reconciliation"
    if now >= cutoff - WARNING:
        return "closing_soon"
    return "open"


def require_trading(till):
    if trading_state(till) not in ("open", "closing_soon"):
        raise ValidationError("Trading cutoff reached. Reconcile the till before opening a new one.")


def variance_pending_q():
    return Q(status="closed", closing_variance__isnull=False, variance_reviewed_at__isnull=True) & ~Q(closing_variance=ZERO)


def manager_scope(request, *, configure=False, review=False):
    emp, stores, manager = context(request)
    if not manager:
        raise PermissionDenied("Assigned retail management role required.")
    if configure and not request.user.groups.filter(name="General Manager").exists():
        raise PermissionDenied("General Manager required to set trading hours.")
    if review and not request.user.groups.filter(name__in=REVIEW_ROLES).exists():
        raise PermissionDenied("Independent General Manager or Financial Manager required.")
    return emp, stores


def manager_tills(emp):
    # A till must remain recoverable by the property even when its outlet or
    # the cashier assignment is later deactivated. Never cross property scope.
    return RetailTill.objects.filter(store__branch_id=emp.branch_id, store__is_virtual_transit=False)


def unresolved_for_cashier(emp):
    return RetailTill.objects.filter(cashier=emp).filter(variance_pending_q()).exists()


def close_till(till, count, actor, note=""):
    from .retail_checkout import till_payload
    if till.status == "closed":
        if till.closing_count == count:
            return till_payload(till)
        raise ValidationError("Closed count is immutable.")
    if RetailCashReturn.objects.filter(sale__till=till, status__in=("pending", "approved")).exists():
        raise ValidationError("Resolve pending or approved returns before closing this till.")
    expected = Decimal(till_payload(till)["expected_cash"])
    till.closing_count = count
    till.closing_variance = count - expected
    till.closed_at = timezone.now()
    till.closed_by = actor
    till.close_note = note
    till.status = "closed"
    till.save(update_fields=["closing_count", "closing_variance", "closed_at", "closed_by", "close_note", "status"])
    record_audit(action="retail_till_closed", entity_type="sales.RetailTill", entity_id=str(till.pk), actor=actor,
                 metadata={"expected": str(expected), "counted": str(count), "variance": str(till.closing_variance), "note": note})
    return till_payload(till)


def manager_row(till):
    from .retail_checkout import till_payload
    return {**till_payload(till), "cashier": till.cashier.user.get_username(), "outlet": till.store.name,
            "closed_by": till.closed_by.get_username() if till.closed_by_id else None,
            "close_note": till.close_note, "pending_returns": RetailCashReturn.objects.filter(sale__till=till,status__in=("pending","approved")).count(),
            "reviewed_by": till.variance_reviewed_by.get_username() if till.variance_reviewed_by_id else None,
            "review_note": till.variance_review_note}


class RetailTillControl(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        emp, stores = manager_scope(request)
        rows = manager_tills(emp).filter(Q(status="open") | variance_pending_q()).select_related(
            "store", "cashier__user", "closed_by", "variance_reviewed_by").order_by("business_date", "opened_at")
        # Return all actionable tills, not a date-filtered sales sample.
        history = manager_tills(emp).filter(status="closed").select_related(
            "store", "cashier__user", "closed_by", "variance_reviewed_by").order_by("-closed_at")[:20]
        return output({"outlets": [window(store) for store in stores.order_by("name")],
                       "recent_closed": [manager_row(till) for till in history],
                       "tills": [manager_row(till) for till in rows],
                       "can_configure": request.user.groups.filter(name="General Manager").exists(),
                       "can_review": request.user.groups.filter(name__in=REVIEW_ROLES).exists()})

    @transaction.atomic
    def post(self, request):
        emp, stores = manager_scope(request, configure=True)
        class Input(serializers.Serializer):
            store = serializers.UUIDField()
            enabled = serializers.BooleanField()
            opens_at = serializers.TimeField(input_formats=["%H:%M"])
            closes_at = serializers.TimeField(input_formats=["%H:%M"])
            def validate(self, values):
                if values["opens_at"] >= values["closes_at"]:
                    raise serializers.ValidationError("Select a same-day opening and closing time. Disable scheduled hours for midnight cutoff.")
                return values
        data = Input(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        Branch.objects.select_for_update().get(pk=emp.branch_id)
        store = store_for(stores, str(v.pop("store")))
        policy, _ = RetailTradingHours.objects.update_or_create(store=store, defaults={**v, "updated_by": request.user})
        record_audit(action="retail_trading_hours_configured", entity_type="sales.RetailTradingHours",
                     entity_id=str(policy.pk), actor=request.user,
                     metadata={"store": str(store.pk), "enabled": policy.enabled, "opens_at": str(policy.opens_at), "closes_at": str(policy.closes_at)})
        return output(window(store))


class RetailTillSupervisorClose(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request, till_id):
        emp, _ = manager_scope(request, review=True)
        class Input(serializers.Serializer):
            closing_count = serializers.DecimalField(max_digits=15, decimal_places=2, min_value=ZERO)
            note = serializers.CharField(min_length=12, max_length=500)
            confirmed = serializers.BooleanField()
        data = Input(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        if not v["confirmed"]:
            raise ValidationError("Confirm the money was physically counted.")
        Branch.objects.select_for_update().get(pk=emp.branch_id)
        till = manager_tills(emp).select_for_update().filter(pk=till_id).first()
        if not till:
            raise NotFound("Retail till not found.")
        if till.cashier_id == emp.pk:
            raise PermissionDenied("Independent supervisor required.")
        if till.status == "closed":
            if till.closed_by_id == request.user.pk and till.closing_count == v["closing_count"] and till.close_note == v["note"]:
                return output(manager_row(till))
            raise ValidationError("Till already closed; count is immutable.")
        if trading_state(till) != "awaiting_reconciliation":
            raise ValidationError("Supervisor closure is only for overdue tills.")
        close_till(till, v["closing_count"], request.user, v["note"])
        return output(manager_row(till))


class RetailTillVarianceReview(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request, till_id):
        emp, _ = manager_scope(request, review=True)
        class Input(serializers.Serializer):
            note = serializers.CharField(min_length=12, max_length=500)
        data = Input(data=request.data)
        data.is_valid(raise_exception=True)
        note = data.validated_data["note"]
        Branch.objects.select_for_update().get(pk=emp.branch_id)
        till = manager_tills(emp).select_for_update().filter(pk=till_id).first()
        if not till:
            raise NotFound("Retail till not found.")
        if till.cashier_id == emp.pk or till.closed_by_id == request.user.pk:
            raise PermissionDenied("Independent variance reviewer required.")
        if till.variance_reviewed_at:
            if till.variance_reviewed_by_id == request.user.pk and till.variance_review_note == note:
                return output(manager_row(till))
            raise ValidationError("Variance review is immutable.")
        if till.status != "closed" or till.closing_variance in (None, ZERO):
            raise ValidationError("No recorded variance requires review.")
        till.variance_reviewed_by = request.user
        till.variance_reviewed_at = timezone.now()
        till.variance_review_note = note
        till.save(update_fields=["variance_reviewed_by", "variance_reviewed_at", "variance_review_note"])
        record_audit(action="retail_till_variance_reviewed", entity_type="sales.RetailTill", entity_id=str(till.pk),
                     actor=request.user, metadata={"variance": str(till.closing_variance), "note": note})
        return output(manager_row(till))


def notify_for_employee(emp, now=None):
    if not emp or not emp.is_active or not emp.user.is_active or not emp.branch_id or not emp.branch.is_active or not emp.department.is_active or emp.user.is_superuser:
        return 0
    if not getattr(settings, "AXIS_RETAIL_CASH_PILOT", False) or getattr(settings, "AXIS_DEPLOYMENT_PROFILE", "") not in ("retail_preview", "combined"):
        return 0
    from core.combined_workspace import require_branch_sector, effective_modules
    try:
        require_branch_sector(emp.branch_id, "retail")
    except NotFound:
        return 0
    if getattr(settings, "AXIS_DEPLOYMENT_PROFILE", "") == "combined" and "retail_catalogue" not in effective_modules(emp.user):
        return 0
    roles = set(emp.user.groups.values_list("name", flat=True))
    manager = bool(roles.intersection(REVIEW_ROLES))
    if not manager and "Cashier" not in roles:
        return 0
    now = now or timezone.now()
    qs = manager_tills(emp).filter(Q(status="open") | variance_pending_q()).select_related("store", "cashier__user")
    if not manager:
        qs = qs.filter(cashier=emp)
    generated = 0
    for till in qs:
        state = trading_state(till, now)
        if till.status == "closed":
            kind, title = "variance", "Retail till variance requires review"
            message = f"{till.store.name}: {till.cashier.user.get_username()} recorded a cash variance of UGX {till.closing_variance}. Independent review is required."
        elif state == "awaiting_reconciliation":
            kind, title = "overdue", "Retail till awaiting reconciliation"
            message = f"{till.store.name}: till for {till.cashier.user.get_username()} ({till.business_date}) is past trading cutoff. Count actual cash; do not start another till."
        elif state == "closing_soon" and till.cashier_id == emp.pk:
            kind, title = "reminder", "Retail till closing soon"
            message = f"{till.store.name}: trading ends at {timezone.localtime(deadline(till)).strftime('%H:%M')}. Prepare to count actual cash."
        else:
            continue
        if notify_employee(emp, title=title, message=message, deduplication_key=f"retail-till:{till.pk}:{kind}"):
            generated += 1
    return generated
