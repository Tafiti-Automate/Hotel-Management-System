"""Resolve department from durable operational links, never account names or free-text references."""
from apps.hospitality.models import AccommodationNight, POSCashReceipt, POSElectronicReceipt, POSAccountCharge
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


def attribute_posted_journal(journal):
    """Caller holds property lock and posting transaction. No backfill, no financial writes."""
    if journal.is_opening or journal.status!='posted':
        return 0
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
