"""Import account definitions, never balances. Property-scoped independent approval."""
import hashlib
import zipfile
from collections import Counter
from io import BytesIO
from pathlib import PurePath

from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError, PermissionDenied, NotFound
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.response import Response

from apps.departments.models import Branch
from .financial_reports import FinancialBase
from .ledger_models import LedgerAccount, LedgerAccountGroup, ChartImport

MAX_BYTES=5*1024*1024
MAX_ROWS=5000
KINDS=('asset','liability','equity','revenue','expense')
SEP=' / '
def clean(value):
    if value is None:return ''
    if isinstance(value,float) and value.is_integer():return str(int(value))
    return str(value).strip()
def normal(value):
    return ' '.join(clean(value).casefold().split())
def suggested_kind(path,name):
    parts=[normal(p) for p in path.split(SEP)]
    n=normal(name)
    if 'suspense' in n or 'deffered tax' in n or 'deferred tax' in n:return ''
    if not parts:return ''
    if parts[0]=='assets':return 'asset'
    if parts[0] in ('incomes','income','revenues','revenue'):return 'revenue'
    if parts[0] in ('expenses','expense'):return 'expense'
    if parts[0]=='liabilities':return 'liability'
    if parts[0]=='equity':return 'equity'
    if parts[0] in ('liabilities & owners equity','liabilities and owners equity'):
        if any('equity' in p for p in parts[1:]):return 'equity'
        if any('liabilit' in p for p in parts[1:]):return 'liability'
    return ''
def workbook_rows(raw,filename):
    suffix=PurePath(filename).suffix.lower()
    try:
        if suffix=='.xls':
            import xlrd
            book=xlrd.open_workbook(file_contents=raw,on_demand=True)
            try:
                if book.nsheets!=1:raise ValidationError('Upload a single-sheet account export.')
                sh=book.sheet_by_index(0)
                if sh.nrows>MAX_ROWS or sh.ncols>100:raise ValidationError('Workbook exceeds row or column limits.')
                return [sh.row_values(i) for i in range(sh.nrows)]
            finally:book.release_resources()
        if suffix=='.xlsx':
            from openpyxl import load_workbook
            with zipfile.ZipFile(BytesIO(raw)) as z:
                if sum(i.file_size for i in z.infolist())>40*1024*1024:raise ValidationError('Expanded workbook exceeds safety limit.')
            book=load_workbook(BytesIO(raw),read_only=True,data_only=True,keep_links=False)
            try:
                if len(book.worksheets)!=1:raise ValidationError('Upload a single-sheet account export.')
                sh=book.worksheets[0]
                if (sh.max_row or 0)>MAX_ROWS or (sh.max_column or 0)>100:raise ValidationError('Workbook exceeds row or column limits.')
                rows=[]
                for i,row in enumerate(sh.iter_rows(values_only=True)):
                    if i>=MAX_ROWS:raise ValidationError('Too many workbook rows.')
                    rows.append(row)
                return rows
            finally:book.close()
    except ValidationError:raise
    except Exception as exc:raise ValidationError('Cannot read Excel workbook. Save a clean single-sheet .xls or .xlsx export.') from exc
    raise ValidationError('Only .xls and .xlsx account exports are accepted.')
def parse_rows(rows):
    header=None;indices={}
    for i,row in enumerate(rows[:50]):
        labels=[normal(v) for v in row]
        if all(v in labels for v in ('ledger code','account name','type')):
            indices={v:labels.index(v) for v in ('ledger code','account name','type')}
            header=i;break
    if header is None:raise ValidationError('Expected Ledger Code, Account Name and Type headers.')
    groups=[];accounts=[];stack=[];seen_paths=set()
    for number,row in enumerate(rows[header+1:],header+2):
        def cell(k):return row[indices[k]] if len(row)>indices[k] else ''
        code=clean(cell('ledger code'));raw_name=str(cell('account name') or '')
        name=clean(raw_name);typ=normal(cell('type'))
        if not name and not code and not typ:continue
        if typ not in ('group','user group','ledger'):
            raise ValidationError(f'Row {number}: unknown row type; remove unrelated rows.')
        if not name or len(name)>150 or len(code)>50 or SEP in name:
            raise ValidationError(f'Row {number}: invalid name or code.')
        indent=len(raw_name)-len(raw_name.lstrip())
        if typ in ('group','user group'):
            while stack and stack[-1]['indent']>=indent:stack.pop()
            parent=stack[-1]['path'] if stack else ''
            path=parent+SEP+name if parent else name
            if len(path)>500 or path.casefold() in seen_paths:raise ValidationError(f'Row {number}: duplicate or excessively long group path.')
            seen_paths.add(path.casefold())
            group=dict(path=path,parent=parent,name=name,source_code=code,source_type=typ,indent=indent)
            groups.append(group);stack.append(group)
        else:
            parents=[g for g in stack if g['indent']<indent]
            parent=parents[-1] if parents else None
            path=parent['path'] if parent else ''
            warnings=[]
            if stack and stack[-1]['indent']>=indent:warnings.append('Indentation differs from preceding group; verify classification.')
            kind=suggested_kind(path,name)
            if not kind:warnings.append('Select accounting classification.')
            if 'bank & cash accounts' in normal(path):warnings.append('Confirm cash-equivalent versus clearing/receivable classification.')
            if not code:warnings.append('Missing ledger code.')
            accounts.append(dict(row=number,code=code,name=name,group_path=path,kind=kind,
                report_group=parent['name'][:100] if parent else '',is_cash=None if 'bank & cash accounts' in normal(path) else False,
                include=True,reason='',warnings=warnings))
    if not accounts:raise ValidationError('No ledger accounts were found.')
    counts=Counter(a['code'].casefold() for a in accounts if a['code'])
    for a in accounts:
        if a['code'] and counts[a['code'].casefold()]>1:a['warnings'].append('Duplicate ledger code in source.')
    return groups,accounts
def role(request,roles):
    if request.user.is_superuser or not request.user.groups.filter(name__in=roles).exists():
        raise PermissionDenied('Assigned Finance or General Manager role required.')
def batch_row(b,detail=False):
    data=dict(id=str(b.pk),filename=b.filename,hash=b.source_hash,status=b.status,created=b.created_at.isoformat(),
        prepared_by=b.prepared_by.get_username(),reviewed_by=b.reviewed_by.get_username() if b.reviewed_by_id else '',
        review_note=b.review_note,result=b.result,account_count=len(b.source_rows),group_count=len(b.source_groups))
    if detail:data.update(groups=b.source_groups,source_rows=b.source_rows,rows=b.reviewed_rows if b.status!='draft' else b.source_rows)
    return data
def private_response(data,status=200):
    r=Response(data,status=status);r['Cache-Control']='no-store';return r
def find_batch(branch,pk,lock=False):
    q=ChartImport.objects.filter(branch_id=branch)
    if lock:q=q.select_for_update()
    b=q.filter(pk=pk).first()
    if not b:raise NotFound('Import not found in your property.')
    return b
class ReviewedRow(serializers.Serializer):
    row=serializers.IntegerField(min_value=1)
    include=serializers.BooleanField()
    code=serializers.CharField(max_length=50,allow_blank=True)
    name=serializers.CharField(max_length=150,allow_blank=True)
    group_path=serializers.CharField(max_length=500,allow_blank=True)
    kind=serializers.ChoiceField(choices=KINDS,allow_blank=True)
    report_group=serializers.CharField(max_length=100,allow_blank=True)
    is_cash=serializers.BooleanField(allow_null=True)
    reason=serializers.CharField(max_length=250,allow_blank=True,default='')
class ReviewInput(serializers.Serializer):
    rows=ReviewedRow(many=True,min_length=1,max_length=MAX_ROWS)
    confirmed=serializers.BooleanField()
class DecisionInput(serializers.Serializer):
    note=serializers.CharField(min_length=12,max_length=500)
def validate_review(batch,rows,branch):
    original={r['row']:r for r in batch.source_rows}
    paths={g['path'] for g in batch.source_groups}
    if len(rows)!=len(original) or {r['row'] for r in rows}!=set(original):
        raise ValidationError('Review must retain exactly one entry for every source ledger row.')
    existing=LedgerAccount.objects.filter(branch_id=branch).select_related('group')
    by_code={}
    for account in existing:by_code.setdefault(account.code.casefold(),[]).append(account)
    counts=Counter(r['code'].casefold() for r in rows if r['include'] and r['code'])
    errors=[];new=[];matched=[]
    for r in rows:
        n=r['row']
        if not r['include']:
            if len(r['reason'].strip())<8:errors.append(f'Row {n}: exclusion reason required.')
            continue
        if not r['code'] or not r['name'] or not r['kind'] or not r['report_group'] or r['is_cash'] is None or r['group_path'] not in paths:
            errors.append(f'Row {n}: code, name, classification, group, statement group and cash treatment required.');continue
        if r['is_cash'] and r['kind']!='asset':errors.append(f'Row {n}: cash equivalent must be an asset.')
        if counts[r['code'].casefold()]>1:errors.append(f'Row {n}: duplicate reviewed code.')
        old=original[n]
        if any(r[k]!=old[k] for k in ('code','name','group_path','kind','report_group','is_cash')) and len(r['reason'].strip())<8:
            errors.append(f'Row {n}: document changes to the source or suggested classification.')
        matches=by_code.get(r['code'].casefold(),[])
        if matches:
            a=matches[0]
            if len(matches)!=1 or not a.is_active or any(getattr(a,k)!=r[k] for k in ('code','name','kind','report_group','is_cash')) or (a.group_id and a.group.path!=r['group_path']):
                errors.append(f'Row {n}: conflicts with existing ledger code; no overwrite permitted.')
            else:matched.append((a,r))
        else:new.append(r)
    if errors:raise ValidationError({'rows':errors[:100]})
    if not new and not matched:raise ValidationError('At least one reviewed account must be included.')
    return new,matched
class ChartCentre(FinancialBase):
    def get(self,request):
        role(request,('Financial Manager','General Manager'))
        branch=self.scope(request)['branch_id']
        accounts=LedgerAccount.objects.filter(branch_id=branch).select_related('group').order_by('code')
        groups=LedgerAccountGroup.objects.filter(branch_id=branch).order_by('path')
        batches=ChartImport.objects.filter(branch_id=branch).select_related('prepared_by','reviewed_by').order_by('-created_at')[:100]
        return private_response(dict(accounts=[dict(id=str(a.pk),code=a.code,name=a.name,kind=a.kind,report_group=a.report_group,is_cash=a.is_cash,is_active=a.is_active,group_path=a.group.path if a.group_id else '') for a in accounts],
            groups=[dict(path=g.path,name=g.name,source_code=g.source_code) for g in groups],imports=[batch_row(b) for b in batches]))
class ChartUpload(FinancialBase):
    parser_classes=[MultiPartParser,FormParser]
    def post(self,request):
        role(request,('Financial Manager',))
        branch=self.scope(request)['branch_id'];file=request.FILES.get('file')
        if not file or file.size>MAX_BYTES:raise ValidationError('Choose a workbook up to 5 MB.')
        raw=file.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:raise ValidationError('Workbook exceeds upload limit.')
        groups,rows=parse_rows(workbook_rows(raw,file.name))
        b=ChartImport.objects.create(branch_id=branch,filename=PurePath(file.name).name[:250],source_hash=hashlib.sha256(raw).hexdigest(),source_groups=groups,source_rows=rows,prepared_by=request.user)
        return private_response(batch_row(b,True),201)
class ChartImportDetail(FinancialBase):
    def get(self,request,batch_id):
        role(request,('Financial Manager','General Manager'))
        return private_response(batch_row(find_batch(self.scope(request)['branch_id'],batch_id),True))
class ChartImportAction(FinancialBase):
    @transaction.atomic
    def post(self,request,batch_id,action):
        branch=self.scope(request)['branch_id']
        role(request,('Financial Manager',) if action=='submit' else ('General Manager',))
        Branch.objects.select_for_update().get(pk=branch)
        b=find_batch(branch,batch_id,True)
        if action=='submit':
            if b.status!='draft' or b.prepared_by_id!=request.user.pk:raise ValidationError('Only the original preparer may submit a draft.')
            form=ReviewInput(data=request.data);form.is_valid(raise_exception=True);v=form.validated_data
            if not v['confirmed']:raise ValidationError('Confirm review of all account classifications and cash treatment.')
            rows=v['rows'];validate_review(b,rows,branch)
            b.reviewed_rows=rows;b.status='submitted';b.submitted_at=timezone.now()
            b.save(update_fields=['reviewed_rows','status','submitted_at'])
        elif action in ('approve','reject'):
            if b.status!='submitted' or b.prepared_by_id==request.user.pk:raise ValidationError('Independent management review of a submitted import is required.')
            form=DecisionInput(data=request.data);form.is_valid(raise_exception=True)
            b.review_note=form.validated_data['note'];b.reviewed_by=request.user;b.reviewed_at=timezone.now()
            if action=='approve':
                new,matched=validate_review(b,b.reviewed_rows,branch)
                by_path={}
                for g in b.source_groups:
                    parent=by_path.get(g['parent'])
                    if g['parent'] and parent is None:raise ValidationError('Invalid group hierarchy.')
                    group,created=LedgerAccountGroup.objects.get_or_create(branch_id=branch,path=g['path'],defaults=dict(name=g['name'],source_code=g['source_code'],parent=parent))
                    if not created and (group.name!=g['name'] or group.source_code!=g['source_code'] or group.parent_id!=(parent.pk if parent else None)):
                        raise ValidationError('Existing account group conflicts with source; no overwrite permitted.')
                    by_path[g['path']]=group
                for row in new:
                    a=LedgerAccount(branch_id=branch,code=row['code'],name=row['name'],kind=row['kind'],report_group=row['report_group'],is_cash=row['is_cash'],group=by_path[row['group_path']])
                    a.save(force_insert=True)
                linked=0
                for a,row in matched:
                    if not a.group_id:
                        a.group=by_path[row['group_path']];a.save(update_fields=['group']);linked+=1
                b.status='approved';b.result=dict(created=len(new),matched=len(matched),linked_existing=linked,excluded=len(b.reviewed_rows)-len(new)-len(matched),balances_imported=0)
            else:b.status='rejected'
            b.save(update_fields=['status','review_note','reviewed_by','reviewed_at','result'])
        else:raise NotFound('Unknown import action.')
        return private_response(batch_row(b,True))
class ChartExport(FinancialBase):
    def get(self,request):
        role(request,('Financial Manager','General Manager'))
        branch=self.scope(request)['branch_id']
        from openpyxl import Workbook
        from openpyxl.styles import Font,PatternFill
        wb=Workbook();sh=wb.active;sh.title='Chart of Accounts'
        sh.append(['Ledger code','Account name','Account kind','Group path','Statement group','Cash equivalent','Active'])
        for cell in sh[1]:cell.font=Font(bold=True,color='FFFFFF');cell.fill=PatternFill('solid',fgColor='17324D')
        for a in LedgerAccount.objects.filter(branch_id=branch).select_related('group').order_by('code'):
            sh.append([a.code,a.name,a.kind,a.group.path if a.group_id else '',a.report_group,'Yes' if a.is_cash else 'No','Yes' if a.is_active else 'No'])
            for c in sh[sh.max_row]:c.data_type='s'
        for col,width in zip('ABCDEFG',(18,45,16,55,28,18,12)):sh.column_dimensions[col].width=width
        sh.freeze_panes='A2';sh.auto_filter.ref=sh.dimensions
        out=BytesIO();wb.save(out)
        r=HttpResponse(out.getvalue(),content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        r['Content-Disposition']='attachment; filename="chart-of-accounts.xlsx"';r['Cache-Control']='no-store';return r
