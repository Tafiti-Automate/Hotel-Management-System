"""Source validation and cashier receipt for matched electronic sales."""
from django.core.exceptions import ValidationError
from .models import POSElectronicReceipt
def payload(r):
    return dict(receipt_number=r.receipt_number,check=str(r.pos_check_id),business_date=r.business_date.isoformat(),
        currency='UGX',gross=str(r.gross),net=str(r.net),tax=str(r.tax),channel=r.evidence.channel,reference=r.evidence.reference,
        cash_amount=str(r.cash_amount),electronic_amount=str(r.gross-r.cash_amount),
        journal_status=r.journal.status,status='electronic_recorded',notice='Mixed receipt: only cash portion enters till; electronic portion enters clearing. Not a fiscal tax invoice.' if r.cash_amount else 'Statement-matched electronic receipt; funds recorded to clearing, not till cash. Not a fiscal tax invoice.')
def validate_post(journal):
    r=POSElectronicReceipt.objects.filter(journal=journal,pos_check__branch_id=journal.branch_id,session__branch_id=journal.branch_id).select_related('evidence','pos_check','clearing_account','session').first()
    if not r or r.evidence.status!='settled' or r.evidence.pos_check_id!=r.pos_check_id or r.evidence.session_id!=r.session_id or r.evidence.amount+r.cash_amount!=r.gross or r.evidence.planned_cash_amount!=r.cash_amount or r.business_date!=journal.business_date or r.evidence.business_date!=r.business_date or r.pos_check.status!='settled' or r.session.outlet_id!=r.pos_check.outlet_id or journal.source_key!='native-pos-electronic:'+str(r.pos_check_id) or not r.evidence.reviewed_by_id or r.evidence.reviewed_by_id==r.session.cashier.user_id:
        raise ValidationError('Electronic receipt source mismatch.')
    attempt=getattr(r.evidence,'provider_attempt',None)
    if attempt and (attempt.status!='successful' or attempt.financial_reference!=r.evidence.reference):raise ValidationError('Verified provider evidence mismatch.')
    if r.clearing_account.kind!='asset' or r.clearing_account.is_cash or r.clearing_account.branch_id!=journal.branch_id or journal.cash_activity!=('operating' if r.cash_amount else ''):
        raise ValidationError('Electronic clearing account or cash classification mismatch.')
    debits=list(journal.lines.filter(account=r.clearing_account,debit=r.evidence.amount,credit=0))
    if len(debits)!=1:raise ValidationError('Electronic clearing debit does not match receipt.')
    cash_lines=journal.lines.filter(account__is_cash=True)
    if r.cash_amount:
        if not r.cashflow_id or not r.cash_account_id or r.cash_account.branch_id!=journal.branch_id or not r.cash_account.is_cash or r.cash_account.kind!='asset' or r.cashflow.store_id!=r.pos_check.outlet_id or r.cashflow.amount!=r.cash_amount or r.cashflow.transaction_type!='inflow' or r.cashflow.reference!=r.receipt_number or cash_lines.count()!=1 or not cash_lines.filter(account=r.cash_account,debit=r.cash_amount,credit=0).exists():
            raise ValidationError('Mixed receipt cash portion does not match source.')
    elif cash_lines.exists() or r.cashflow_id or r.cash_account_id:raise ValidationError('Electronic-only receipt cannot contain cash.')
