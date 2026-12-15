"""Resolve department from durable operational links, never account names or free-text references."""
from apps.hospitality.models import AccommodationNight, POSCashReceipt, POSElectronicReceipt, POSAccountCharge, POSCashReversal, POSItemReturn, FolioSettlement, CustomerCreditReceipt
from .ledger_models import DepartmentSourceMapping, LedgerDepartmentAttribution


def source_scope(journal):
    branch=journal.branch_id
    if journal.source_key.startswith('pms-night:'):
        row=AccommodationNight.objects.filter(journal=journal,folio__branch_id=branch,folio__reservation__branch_id=branch,night=journal.business_date).first()
        return 'accommodation' if row else None
    for prefix,model in (('native-pos-cash:',POSCashReceipt),('native-pos-electronic:',POSElectronicReceipt),('native-pos-account:',POSAccountCharge)):
        if journal.source_key.startswith(prefix):
            row=model.objects.filter(journal=journal,pos_check__branch_id=branch,pos_check__outlet__branch_id=branch,session__branch_id=branch,business_date=journal.business_date).select_related('pos_check').first()
            return 'outlet:'+str(row.pos_check.outlet_id) if row else None
    return None



def original_journal(journal):
    """Follow persisted source links to the original sale, not today's mapping."""
    branch=journal.branch_id
    if journal.source_key.startswith('native-pos-refund:'):
        row=POSCashReversal.objects.filter(journal=journal,status='paid',receipt__journal__branch_id=branch,receipt__pos_check__branch_id=branch).select_related('receipt__journal').first()
        return row.receipt.journal if row else None
    if journal.source_key.startswith('native-pos-item-return:'):
        row=POSItemReturn.objects.filter(journal=journal,status='paid',snapshot__receipt__journal__branch_id=branch,snapshot__receipt__pos_check__branch_id=branch).select_related('snapshot__receipt__journal').first()
        return row.snapshot.receipt.journal if row else None
    if journal.source_key.startswith('pms-settlement:'):
        row=FolioSettlement.objects.filter(journal=journal,branch_id=branch,folio__branch_id=branch).select_related('night__journal','charge__journal').first()
        return (row.night.journal if row.night_id else row.charge.journal) if row else None
    if journal.source_key.startswith('customer-credit-receipt:'):
        row=CustomerCreditReceipt.objects.filter(journal=journal,branch_id=branch,charge__pos_check__branch_id=branch).select_related('charge__journal').first()
        return row.charge.journal if row else None
    return None


def inherit_department(journal, original):
    if not original or original.branch_id!=journal.branch_id or original.status!='posted' or original.is_opening:
        return 0
    tags=list(LedgerDepartmentAttribution.objects.filter(line__journal=original).select_related('department'))
    if not tags or len(tags)!=original.lines.count():
        return 0
    # A partially attributed or mixed-department original cannot be inferred.
    identities={(t.department_id,t.code_snapshot,t.name_snapshot,t.reviewed_by_id) for t in tags}
    if len(identities)!=1 or any(t.department.branch_id!=journal.branch_id for t in tags):
        return 0
    if LedgerDepartmentAttribution.objects.filter(line__journal=journal).exists():
        return 0
    first=tags[0]
    lines=list(journal.lines.all())
    LedgerDepartmentAttribution.objects.bulk_create([
        LedgerDepartmentAttribution(line=l,department_id=first.department_id,code_snapshot=first.code_snapshot,
            name_snapshot=first.name_snapshot,reviewed_by_id=first.reviewed_by_id,
            evidence='Inherited original journal '+str(original.pk)) for l in lines
    ])
    return len(lines)


def attribute_posted_journal(journal):
    """Caller holds property lock and posting transaction. No backfill, no financial writes."""
    if journal.is_opening or journal.status!='posted':
        return 0
    if journal.source_key.startswith('payroll-accrual:'):
        from .payroll_department_allocation import allocate_payroll
        return allocate_payroll(journal)
    if journal.source_key.startswith(('native-pos-refund:', 'native-pos-item-return:', 'pms-settlement:', 'customer-credit-receipt:')):
        return inherit_department(journal, original_journal(journal))
    scope=source_scope(journal)
    if not scope:
        return 0
    mapping=DepartmentSourceMapping.objects.filter(branch_id=journal.branch_id,scope_key=scope,status='approved',
        department__branch_id=journal.branch_id,effective_date__lte=journal.business_date,reviewed_by__isnull=False,
        reviewed_at__isnull=False).select_related('department').first()
    if not mapping or mapping.prepared_by_id==mapping.reviewed_by_id:
        return 0
    # Never override previous reviewed evidence or create partial whole-journal attribution.
    lines=list(journal.lines.all())
    if LedgerDepartmentAttribution.objects.filter(line__journal=journal).exists():
        return 0
    department=mapping.department
    LedgerDepartmentAttribution.objects.bulk_create([
        LedgerDepartmentAttribution(line=l,department=department,code_snapshot=department.code,name_snapshot=department.name,
           evidence='Approved source mapping '+str(mapping.pk)+' · '+scope,reviewed_by_id=mapping.reviewed_by_id)
        for l in lines
    ])
    return len(lines)
