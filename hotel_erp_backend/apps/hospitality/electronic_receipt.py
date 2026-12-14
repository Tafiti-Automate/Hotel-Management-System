"""Source validation and cashier receipt for matched electronic sales."""
from django.core.exceptions import ValidationError
from .models import POSElectronicReceipt
def payload(r):
    return dict(receipt_number=r.receipt_number,check=str(r.pos_check_id),business_date=r.business_date.isoformat(),
        currency='UGX',gross=str(r.gross),net=str(r.net),tax=str(r.tax),channel=r.evidence.channel,reference=r.evidence.reference,
        journal_status=r.journal.status,status='electronic_recorded',notice='Statement-matched electronic receipt; funds recorded to clearing, not till cash. Not a fiscal tax invoice.')
def validate_post(journal):
    r=POSElectronicReceipt.objects.filter(journal=journal,pos_check__branch_id=journal.branch_id,session__branch_id=journal.branch_id).select_related('evidence','pos_check','clearing_account','session').first()
    if not r or r.evidence.status!='settled' or r.evidence.pos_check_id!=r.pos_check_id or r.evidence.session_id!=r.session_id or r.evidence.amount!=r.gross or r.business_date!=journal.business_date or r.evidence.business_date!=r.business_date or r.pos_check.status!='settled' or r.session.outlet_id!=r.pos_check.outlet_id or journal.source_key!='native-pos-electronic:'+str(r.pos_check_id) or not r.evidence.reviewed_by_id or r.evidence.reviewed_by_id==r.session.cashier.user_id:
        raise ValidationError('Electronic receipt source mismatch.')
    if r.clearing_account.kind!='asset' or r.clearing_account.is_cash or r.clearing_account.branch_id!=journal.branch_id or journal.cash_activity:
        raise ValidationError('Electronic clearing account or cash classification mismatch.')
    debits=list(journal.lines.filter(account=r.clearing_account,debit=r.gross,credit=0))
    if len(debits)!=1:raise ValidationError('Electronic clearing debit does not match receipt.')
