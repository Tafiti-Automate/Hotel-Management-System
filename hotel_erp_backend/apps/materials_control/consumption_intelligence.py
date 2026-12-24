"""Count-reconciled cost-control intelligence. All calculations use posted evidence."""
from collections import defaultdict
from decimal import Decimal

from django.db.models import F
from django.utils import timezone

from apps.inventory.models import StockCountItem, StockLedger
from apps.materials_control.models import WasteRecord
from core.constants.choices import LedgerReferenceType, StockCountStatus

ZERO = Decimal("0")
UNIT = Decimal("0.0001")


def _decimal(value):
    return None if value is None else str(value.quantize(UNIT))


def _count_lines(branch_ids, *, store_id=None, item_id=None):
    qs = StockCountItem.objects.filter(
        stock_count__store__branch_id__in=branch_ids,
        stock_count__store__is_virtual_transit=False,
        stock_count__status=StockCountStatus.APPLIED,
        stock_count__inventory_changes_applied=True,
        stock_count__approved_by__isnull=False,
        physical_quantity__isnull=False,
    ).select_related("stock_count__store__branch__hotel", "item__base_unit")
    if store_id:
        qs = qs.filter(stock_count__store_id=store_id)
    if item_id:
        qs = qs.filter(item_id=item_id)
    return qs


def _currency(store):
    hotel = store.branch.hotel
    return hotel.currency if hotel and hotel.currency else "UGX"


def _identity(line):
    count, item = line.stock_count, line.item
    return {
        "branch": count.store.branch.name, "branch_id": str(count.store.branch_id),
        "store": count.store.name, "store_id": str(count.store_id),
        "article": item.name, "item_id": str(item.pk), "sku": item.sku,
        "unit": (item.base_unit.abbreviation or item.base_unit.name) if item.base_unit_id else item.unit,
        "currency": _currency(count.store),
    }


def _variance_value(line):
    """Only a corresponding posted, valued ledger movement substantiates monetary variance."""
    loss = line.system_quantity - line.physical_quantity
    if not loss:
        return ZERO
    rows = list(StockLedger.objects.filter(
        store_id=line.stock_count.store_id, item_id=line.item_id,
        reference_type=LedgerReferenceType.STOCK_COUNT, reference_id=line.stock_count_id,
    ).values("quantity_in", "quantity_out", "total_cost_snapshot"))
    if len(rows) != 1:
        return None
    row = rows[0]
    if row["quantity_out"] - row["quantity_in"] != loss or row["total_cost_snapshot"] is None:
        return None
    return row["total_cost_snapshot"] if loss > ZERO else -row["total_cost_snapshot"]


def build_consumption_intelligence(*, branch_ids, start_date, end_date, store_id=None, item_id=None):
    """
    Compare recipe depletion and counted physical consumption between actual posted
    count anchors. Not a reconstruction from current recipe versions or prices.
    The selected dates select the closing count; the opening count can predate them.
    """
    scope = _count_lines(branch_ids, store_id=store_id, item_id=item_id)
    closings = scope.filter(stock_count__count_date__range=(start_date, end_date)).order_by(
        "stock_count__count_date", "stock_count__store__name", "item__name",
        "stock_count__updated_at", "pk",
    )
    results = []
    for closing in closings.iterator(chunk_size=200):
        count = closing.stock_count
        observed = closing.system_quantity - closing.physical_quantity
        earlier = scope.filter(
            stock_count__store_id=count.store_id, item_id=closing.item_id,
            stock_count__updated_at__lt=count.updated_at,
        ).order_by("-stock_count__updated_at", "-pk").first()
        record = {
            **_identity(closing), "closing_date": count.count_date.isoformat(),
            "closing_reference": count.count_no, "closing_physical": _decimal(closing.physical_quantity),
            "opening_date": earlier.stock_count.count_date.isoformat() if earlier else None,
            "opening_reference": earlier.stock_count.count_no if earlier else None,
            "opening_physical": _decimal(earlier.physical_quantity) if earlier else None,
            "observed_shortage": _decimal(observed),
            "variance_value": _decimal(_variance_value(closing)),
            "theoretical_pos": None, "recorded_waste": None, "other_net_movement": None,
            "actual_consumption": None, "unexplained_variance": None, "variance_percent": None,
            "evidence_status": "Opening physical count unavailable",
            "exception": "Review shortage" if observed > ZERO else "Review surplus" if observed < ZERO else "No count difference",
        }
        if count.correction_of_id:
            record["evidence_status"] = "Correction count; interval not comparable"
        elif earlier and earlier.stock_count.count_date <= count.count_date:
            # Timestamp boundaries reflect actual atomic stock postings, not a
            # guessed midnight cut-off. The closing adjustment is not consumption.
            ledger = StockLedger.objects.filter(
                store_id=count.store_id, item_id=closing.item_id,
                created_at__gt=earlier.stock_count.updated_at, created_at__lt=count.updated_at,
            ).exclude(reference_type=LedgerReferenceType.STOCK_COUNT, reference_id=count.pk)
            sums = defaultdict(lambda: ZERO)
            for movement in ledger.values("reference_type", "quantity_in", "quantity_out").iterator(chunk_size=500):
                sums[movement["reference_type"]] += movement["quantity_out"] - movement["quantity_in"]
            net_out = sum(sums.values(), ZERO)
            pos = sums[LedgerReferenceType.POS_DEPLETION]
            waste = sums[LedgerReferenceType.WASTE]
            other_out = net_out - pos - waste
            record.update(theoretical_pos=_decimal(pos), recorded_waste=_decimal(waste),
                          other_net_movement=_decimal(-other_out))
            # Unexpected between-anchor physical postings, or mismatch with closing
            # book quantity, make an independent usage estimate unsafe to claim.
            if sums[LedgerReferenceType.STOCK_COUNT] != ZERO or ledger.filter(reference_type=LedgerReferenceType.STOCK_COUNT).exists():
                record["evidence_status"] = "Intervening count posting; review sequence"
            elif earlier.physical_quantity - net_out != closing.system_quantity:
                record["evidence_status"] = "Ledger does not reconcile to closing book quantity"
            elif not ledger.filter(reference_type=LedgerReferenceType.POS_DEPLETION).exists():
                record["evidence_status"] = "No posted POS recipe depletion in interval"
            elif pos < ZERO or waste < ZERO:
                record["evidence_status"] = "Negative net depletion; review reversal evidence"
            else:
                actual = earlier.physical_quantity - other_out - closing.physical_quantity
                unexplained = actual - pos - waste
                if actual < ZERO:
                    record["evidence_status"] = "Negative inferred usage; review stock evidence"
                else:
                    record.update(
                        actual_consumption=_decimal(actual),
                        unexplained_variance=_decimal(unexplained),
                        variance_percent=_decimal(unexplained * 100 / pos) if pos > ZERO else None,
                        evidence_status="Count-reconciled estimate",
                    )
        elif earlier:
            record["evidence_status"] = "Backdated count sequence; not comparable"
        results.append(record)
    return {
        "rows": results,
        "notice": (
            "Theoretical usage is frozen POS ingredient depletion. Actual is a count-reconciled estimate "
            "after subtracting other recorded stock movements, including transfers, direct sales, issues "
            "and adjustments; known waste is shown separately. Closing count difference is not proof "
            "of theft or of recipe overportioning. No actual usage is inferred without reconciled physical anchors."
        ),
    }


def build_loss_exceptions(*, branch_ids, start_date, end_date, store_id=None, item_id=None):
    """Auto-identify posted physical differences and documented waste; no stock mutations."""
    rows = []
    counts = _count_lines(branch_ids, store_id=store_id, item_id=item_id).filter(
        stock_count__count_date__range=(start_date, end_date),
    ).exclude(physical_quantity=F("system_quantity"))
    for line in counts.iterator(chunk_size=200):
        count = line.stock_count
        loss = line.system_quantity - line.physical_quantity
        rows.append({
            **_identity(line), "date": count.count_date.isoformat(), "reference": count.count_no,
            "exception": "Correction count" if count.correction_of_id else "Unexplained shortage" if loss > ZERO else "Unexplained surplus",
            "quantity": _decimal(loss), "value": _decimal(_variance_value(line)),
            "status": "Review count evidence", "reason": "Physical less book stock" if loss > ZERO else "Physical exceeds book stock",
        })
    waste = WasteRecord.objects.filter(
        outlet__branch_id__in=branch_ids, inventory_changes_applied=True,
        outlet__is_virtual_transit=False, submitted_at__date__range=(start_date, end_date),
    ).select_related("outlet__branch__hotel", "item__base_unit", "usage_group")
    if store_id:
        waste = waste.filter(outlet_id=store_id)
    if item_id:
        waste = waste.filter(item_id=item_id)
    for record in waste.iterator(chunk_size=200):
        store, item = record.outlet, record.item
        movement = list(StockLedger.objects.filter(
            store=store, item=item, reference_type=LedgerReferenceType.WASTE,
            reference_id=record.pk,
        ).values("quantity_in", "quantity_out", "total_cost_snapshot"))
        reliable = (
            len(movement) == 1 and movement[0]["quantity_out"] - movement[0]["quantity_in"] == record.base_quantity
        )
        rows.append({
            "branch": store.branch.name, "branch_id": str(store.branch_id),
            "store": store.name, "store_id": str(store.pk), "article": item.name, "item_id": str(item.pk),
            "sku": item.sku, "unit": (item.base_unit.abbreviation or item.base_unit.name) if item.base_unit_id else item.unit,
            "currency": _currency(store), "date": timezone.localtime(record.submitted_at).date().isoformat(), "reference": str(record.pk),
            "exception": "Documented waste", "quantity": _decimal(record.base_quantity),
            "value": _decimal(movement[0]["total_cost_snapshot"]) if reliable else None,
            "status": record.get_status_display() if reliable else "Missing/inconsistent ledger evidence",
            "reason": record.reason_label,
        })
    return {
        "rows": sorted(rows, key=lambda row: (row["date"], row["branch"], row["store"], row["article"], row["reference"]), reverse=True),
        "notice": "Positive count variance is a shortage; negative is a surplus. Waste is separately documented, not added again to count differences. Blank monetary values indicate missing historical evidence. Corrections remain visibly identified. Review, never automatic posting or allegations.",
    }
