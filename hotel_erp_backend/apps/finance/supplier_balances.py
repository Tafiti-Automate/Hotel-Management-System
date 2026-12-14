"""Current supplier subledger snapshot; no fabricated native GL linkage."""
from collections import defaultdict
from decimal import Decimal
from django.utils import timezone
from rest_framework.response import Response
from .financial_reports import FinancialBase
from .models import SupplierInvoice, SupplierPayment, SupplierCreditNote
from .receivables import bounded, money, age_bucket
from .customer_receipts import authorized

ZERO=Decimal('0.00')


class SupplierBalances(FinancialBase):
    def get(self,request):
        scope=self.scope(request);authorized(request.user)
        today=timezone.localdate()
        rows=[];notices=[];summary=defaultdict(lambda:dict(invoiced=ZERO,paid=ZERO,credited=ZERO,outstanding=ZERO,pending=ZERO))
        names={}
        invoices=bounded(SupplierInvoice.objects.filter(purchase_order__requisition__branch_id=scope['branch_id'],
            status__in=('approved','partially_paid','paid')).select_related('supplier','purchase_order').prefetch_related('payments__bank_reconciliation','supplier_credits').order_by('invoice_date','pk'))
        for inv in invoices:
            if inv.supplier_id!=inv.purchase_order.supplier_id or inv.total_amount<=0 or inv.due_date<inv.invoice_date:
                notices.append({'label':'Excluded inconsistent supplier invoice '+inv.invoice_number});continue
            posted=[p for p in inv.payments.all() if p.status==SupplierPayment.STATUS_POSTED]
            pending=sum((p.amount for p in inv.payments.all() if p.status in ('submitted','approved','released')),ZERO)
            paid=sum((p.amount for p in posted),ZERO)
            credited=sum((c.total_amount for c in inv.supplier_credits.all() if c.status==SupplierCreditNote.STATUS_POSTED),ZERO)
            balance=inv.total_amount-paid-credited
            if balance<0 or pending>balance or (inv.status=='paid' and balance!=0):
                notices.append({'label':'Invoice balance/status or reservations require review: '+inv.invoice_number})
            unreconciled=sum((p.amount for p in posted if not hasattr(p,'bank_reconciliation') or p.bank_reconciliation.status!='confirmed'),ZERO)
            values=dict(invoiced=inv.total_amount,paid=paid,credited=credited,outstanding=balance,pending=pending)
            sid=str(inv.supplier_id);names[sid]=inv.supplier.name
            for k,v in values.items():summary[sid][k]+=v
            days=max(0,(today-inv.due_date).days)
            rows.append(dict(id=str(inv.pk),supplier=inv.supplier.name,invoice=inv.invoice_number,date=inv.invoice_date.isoformat(),
                due_date=inv.due_date.isoformat(),age_days=days,age_bucket=age_bucket(days),**{k:money(v) for k,v in values.items()},
                posted_without_confirmed_bank_match=money(unreconciled),status=inv.status))
        result=Response(dict(supplier_balances=rows,supplier_summary=[dict(supplier_id=k,supplier=names[k],**{f:money(v) for f,v in vals.items()}) for k,vals in sorted(summary.items(),key=lambda kv:(names[kv[0]],kv[0]))],
            notices=[{'label':'Current approved operational invoice snapshot, not historical cutoff or complete GL AP. Draft and unmatched invoices excluded. Recorded bank matches are not independent statement verification. Negative discrepancies are shown, not clamped.'}]+notices))
        result['Cache-Control']='no-store';return result
