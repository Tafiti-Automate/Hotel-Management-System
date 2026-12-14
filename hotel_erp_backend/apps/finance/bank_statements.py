"""Statement evidence and one-to-one matching; never posts accounting entries."""
import csv
import hashlib
import zipfile
from datetime import date, datetime, timedelta
from decimal import Decimal
from io import BytesIO, StringIO
from pathlib import PurePath
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError, PermissionDenied, NotFound
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.response import Response
from apps.departments.models import Branch
from .financial_reports import FinancialBase, checked
from .ledger_models import LedgerAccount, LedgerJournal, LedgerLine
from .bank_statement_models import BankStatementBatch, BankStatementLine
from .reconciliation_service import snapshot
from .customer_receipts import authorized
from .receivables import money

ZERO=Decimal('0.00')
MAX_ROWS=5000
MAX_BYTES=5*1024*1024


class ImportInput(serializers.Serializer):
    account=serializers.CharField(max_length=50)
    start=serializers.DateField()
    end=serializers.DateField()
    opening=serializers.DecimalField(max_digits=22,decimal_places=2)
    closing=serializers.DecimalField(max_digits=22,decimal_places=2)
    evidence=serializers.CharField(min_length=12,max_length=500)
    file=serializers.FileField()


class LineInput(serializers.Serializer):
    date=serializers.DateField()
    reference=serializers.CharField(max_length=100)
    description=serializers.CharField(max_length=250,allow_blank=True)
    amount=serializers.DecimalField(max_digits=18,decimal_places=2)


def parse_statement(raw,filename,start,end):
    suffix=PurePath(filename).suffix.lower()
    try:
        if len(raw)>MAX_BYTES:raise ValidationError('Statement exceeds 5 MB.')
        if suffix=='.csv':
            source=csv.reader(StringIO(raw.decode('utf-8-sig')))
            rows=[]
            for row in source:
                if len(rows)>MAX_ROWS:raise ValidationError('Statement exceeds 5,000 lines.')
                rows.append(row)
        elif suffix=='.xlsx':
            from openpyxl import load_workbook
            with zipfile.ZipFile(BytesIO(raw)) as archive:
                if sum(i.file_size for i in archive.infolist())>40*1024*1024:raise ValidationError('Expanded workbook too large.')
            book=load_workbook(BytesIO(raw),read_only=True,data_only=False,keep_links=False)
            try:
                if len(book.worksheets)!=1:raise ValidationError('Use a single worksheet.')
                sh=book.worksheets[0]
                if (sh.max_row or 0)>MAX_ROWS+1 or (sh.max_column or 0)>4:raise ValidationError('Use four columns and at most 5,000 transactions.')
                rows=[]
                for row in sh.iter_rows():
                    if len(rows)>MAX_ROWS:raise ValidationError('Too many lines.')
                    if any(c.data_type=='f' for c in row):raise ValidationError('Formula cells are not accepted; export values.')
                    rows.append([c.value for c in row])
            finally:book.close()
        else:raise ValidationError('Upload UTF-8 CSV or XLSX.')
        if not rows or [str(x).strip().casefold() for x in rows[0]]!=['date','reference','description','amount']:
            raise ValidationError('Required header: date,reference,description,amount.')
        result=[]
        for number,row in enumerate(rows[1:],2):
            if not any(x is not None and str(x).strip() for x in row):continue
            if len(row)!=4:raise ValidationError(f'Row {number}: four columns required.')
            day,ref,desc,amount=row
            if isinstance(day,datetime):day=day.date()
            form=LineInput(data=dict(date=day.isoformat() if isinstance(day,date) else day,
                 reference=str(ref) if ref is not None else '',description=str(desc) if desc is not None else '',amount=amount))
            if not form.is_valid():raise ValidationError(f'Row {number}: {form.errors}')
            v=form.validated_data
            if not start<=v['date']<=end or not v['amount']:raise ValidationError(f'Row {number}: date outside period or zero amount.')
            result.append(dict(row_number=number,**v))
        return result
    except ValidationError:raise
    except Exception as exc:raise ValidationError('Cannot read statement; use the specified clean CSV or XLSX layout.') from exc


def first_opening(account):
    j=LedgerJournal.objects.filter(branch_id=account.branch_id,status='posted',is_opening=True).first()
    if not j:raise ValidationError('Verified opening journal required.')
    return j


def prior_batch(batch):
    return BankStatementBatch.objects.filter(account=batch.account,status='confirmed',end__lt=batch.start).order_by('-end').first()


def continuity(batch):
    prior=prior_batch(batch)
    if prior:
        _,digest=checked(snapshot,account=batch.account,as_of=prior.end)
        if digest!=prior.ledger_digest:raise ValidationError('Earlier confirmed reconciliation is stale; resolve historical changes before continuing.')
        if batch.start!=prior.end+timedelta(days=1) or batch.opening!=prior.closing:
            raise ValidationError('Statement must follow prior confirmed dates and closing balance.')
    else:
        j=first_opening(batch.account)
        amount,_=checked(snapshot,account=batch.account,as_of=j.business_date)
        if batch.start!=j.business_date+timedelta(days=1) or batch.opening!=amount:
            raise ValidationError('First statement must begin after verified opening date and match opening ledger balance.')


@transaction.atomic
def import_batch(actor,branch_id,v):
    authorized(actor,True)
    Branch.objects.select_for_update().get(pk=branch_id)
    account=LedgerAccount.objects.filter(branch_id=branch_id,code=v['account'],is_active=True,is_cash=True,kind='asset').first()
    if not account or v['start']>v['end'] or v['end']>timezone.localdate():
        raise ValidationError('Active property bank ledger and valid actual date range required.')
    if BankStatementBatch.objects.filter(account=account,status='draft').exists():
        raise ValidationError('Complete or cancel existing draft first.')
    if BankStatementBatch.objects.filter(account=account,status='confirmed',end__gte=v['start']).exists():
        raise ValidationError('Statement overlaps a confirmed period.')
    file=v['file']
    if file.size>MAX_BYTES:raise ValidationError('Statement exceeds 5 MB.')
    raw=file.read()
    lines=parse_statement(raw,file.name,v['start'],v['end'])
    if v['opening']+sum((r['amount'] for r in lines),ZERO)!=v['closing']:
        raise ValidationError('Opening plus signed movements must equal closing balance.')
    batch=BankStatementBatch(account=account,start=v['start'],end=v['end'],opening=v['opening'],closing=v['closing'],
        evidence=v['evidence'],filename=PurePath(file.name).name[:250],source_hash=hashlib.sha256(raw).hexdigest(),prepared_by=actor)
    continuity(batch)
    batch.save(force_insert=True)
    BankStatementLine.objects.bulk_create([BankStatementLine(batch=batch,**r) for r in lines])
    return batch


def ledger_scope(batch):
    return LedgerLine.objects.filter(account=batch.account,journal__branch_id=batch.account.branch_id,
        journal__status='posted',journal__is_opening=False,journal__business_date__lte=batch.end)


def line_valid(line,entry,batch):
    return (entry.account_id==batch.account_id and entry.journal.branch_id==batch.account.branch_id
            and entry.journal.status=='posted' and not entry.journal.is_opening
            and entry.journal.business_date<=batch.end and entry.debit-entry.credit==line.amount)


def report(batch):
    balance,digest=checked(snapshot,account=batch.account,as_of=batch.end)
    rows=list(batch.lines.select_related('ledger_line__journal').order_by('row_number'))
    invalid=[str(r.pk) for r in rows if r.ledger_line_id and not line_valid(r,r.ledger_line,batch)]
    # Exclude matches in this and earlier statements, but never matches after cutoff.
    matched=BankStatementLine.objects.filter(batch__account=batch.account,batch__end__lte=batch.end,
        ledger_line__isnull=False).filter(Q(batch__status='confirmed')|Q(batch=batch,batch__status='draft')).values('ledger_line_id')
    q=ledger_scope(batch).exclude(pk__in=matched).select_related('journal').order_by('journal__business_date','pk')
    entries=list(q[:MAX_ROWS+1])
    if len(entries)>MAX_ROWS:raise ValidationError('Too many unmatched ledger entries; narrower staged reconciliation required.')
    unmatched_bank=sum((r.amount for r in rows if not r.ledger_line_id),ZERO)
    outstanding=sum((l.debit-l.credit for l in entries),ZERO)
    adjusted=batch.closing+outstanding-unmatched_bank
    summary=dict(bank_closing=money(batch.closing),gl_balance=money(balance),unmatched_bank=money(unmatched_bank),
        unmatched_bank_count=sum(not r.ledger_line_id for r in rows),outstanding_gl=money(outstanding),
        outstanding_gl_count=len(entries),adjusted_bank=money(adjusted),difference=money(balance-adjusted),
        invalid_matches=len(invalid))
    return dict(summary=summary,lines=[dict(id=str(r.pk),date=r.date.isoformat(),reference=r.reference,description=r.description,
            amount=money(r.amount),ledger_line=str(r.ledger_line_id or ''),ledger_reference=r.ledger_line.journal.source_key if r.ledger_line_id else '',
            history=r.history) for r in rows],
        ledger=[dict(id=str(l.pk),date=l.journal.business_date.isoformat(),reference=l.journal.source_key,amount=money(l.debit-l.credit)) for l in entries],
        stale=batch.status=='confirmed' and digest!=batch.ledger_digest),digest


def batch_row(b):
    return dict(id=str(b.pk),account=b.account.code,start=b.start.isoformat(),end=b.end.isoformat(),opening=money(b.opening),
        closing=money(b.closing),filename=b.filename,source_hash=b.source_hash,status=b.status,evidence=b.evidence,
        prepared_by=b.prepared_by.get_username(),review_note=b.review_note,approved_summary=b.approved_summary)


def fetch_batch(branch,key):
    b=BankStatementBatch.objects.filter(pk=key,account__branch_id=branch).select_related('account','prepared_by').first()
    if not b:raise NotFound('Statement not found in assigned property.')
    return b


def event(actor,action,note,entry=None):
    return dict(actor=str(actor.pk),action=action,note=note,at=timezone.now().isoformat(),ledger_line=str(entry or ''))


class BankStatementCentre(FinancialBase):
    parser_classes=[MultiPartParser,FormParser]
    def get(self,request):
        scope=self.scope(request);authorized(request.user);branch=scope['branch_id']
        result=Response(dict(accounts=list(LedgerAccount.objects.filter(branch_id=branch,is_cash=True,is_active=True,kind='asset').order_by('code').values('code','name')),
          batches=[batch_row(b) for b in BankStatementBatch.objects.filter(account__branch_id=branch).select_related('account','prepared_by').order_by('-end','pk')[:500]]))
        result['Cache-Control']='no-store';return result
    def post(self,request):
        scope=self.scope(request);form=ImportInput(data=request.data);form.is_valid(raise_exception=True)
        b=import_batch(**scope,v=form.validated_data)
        return Response(batch_row(b),status=201)


class BankStatementDetail(FinancialBase):
    @transaction.atomic
    def get(self,request,batch_id):
        scope=self.scope(request);authorized(request.user)
        Branch.objects.select_for_update().get(pk=scope['branch_id'])
        b=fetch_batch(scope['branch_id'],batch_id)
        data,_=report(b)
        result=Response(dict(batch=batch_row(b),**data));result['Cache-Control']='no-store';return result


class Action(serializers.Serializer):
    action=serializers.ChoiceField(choices=('match','unmatch','confirm','cancel'))
    line=serializers.UUIDField(required=False)
    ledger_line=serializers.UUIDField(required=False)
    note=serializers.CharField(min_length=12,max_length=500)


class BankStatementAction(FinancialBase):
    @transaction.atomic
    def post(self,request,batch_id):
        scope=self.scope(request);authorized(request.user)
        form=Action(data=request.data);form.is_valid(raise_exception=True);v=form.validated_data
        Branch.objects.select_for_update().get(pk=scope['branch_id'])
        b=fetch_batch(scope['branch_id'],batch_id)
        if b.status!='draft':raise ValidationError('Only draft statements can change.')
        actor=request.user;action=v['action']
        if action in ('match','unmatch'):
            authorized(actor,True)
            line=b.lines.filter(pk=v.get('line')).first()
            if not line:raise ValidationError('Select a statement line.')
            if action=='match':
                entry=ledger_scope(b).filter(pk=v.get('ledger_line')).first()
                if line.ledger_line_id or not entry or not line_valid(line,entry,b) or BankStatementLine.objects.filter(ledger_line=entry).exists():
                    raise ValidationError('Choose an unused posted ledger line of identical signed amount and valid date.')
                line.ledger_line=entry
            else:
                if not line.ledger_line_id:raise ValidationError('Statement line is not matched.')
                entry=line.ledger_line;line.ledger_line=None
            line.history=[*line.history,event(actor,action,v['note'],entry.pk)]
            line.save(update_fields=('ledger_line','history'))
        else:
            if not actor.groups.filter(name='General Manager').exists() or b.prepared_by_id==actor.pk:
                raise PermissionDenied('Independent General Manager review required.')
            if action=='confirm':
                continuity(b)
                data,digest=report(b);summary=data['summary']
                if summary['unmatched_bank_count'] or summary['invalid_matches'] or Decimal(summary['difference'])!=0:
                    raise ValidationError('Match all bank lines and resolve adjusted balance differences first.')
                if any(r['history'] and r['history'][-1]['actor']==str(actor.pk) for r in data['lines']):
                    raise PermissionDenied('Reviewer cannot confirm their own line matches.')
                b.status='confirmed';b.ledger_digest=digest;b.approved_summary=summary
            else:
                for line in b.lines.filter(ledger_line__isnull=False):
                    line.history=[*line.history,event(actor,'cancel_unmatch',v['note'],line.ledger_line_id)]
                    line.ledger_line=None;line.save(update_fields=('ledger_line','history'))
                b.status='cancelled'
            b.reviewed_by=actor;b.reviewed_at=timezone.now();b.review_note=v['note']
            b.save(update_fields=('status','reviewed_by','reviewed_at','review_note','ledger_digest','approved_summary'))
        return Response(batch_row(b))
