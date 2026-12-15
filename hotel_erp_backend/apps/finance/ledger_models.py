"""Internal GL tables. Writes must go through ledger_service; no CRUD/admin exposure."""
import uuid
from django.conf import settings
from django.db import models


class LedgerAccountGroup(models.Model):
    """Non-posting account hierarchy; source codes are informational."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey('departments.Branch', on_delete=models.PROTECT)
    parent = models.ForeignKey('self', on_delete=models.PROTECT, null=True, blank=True, related_name='children')
    name = models.CharField(max_length=150)
    path = models.CharField(max_length=500)
    source_code = models.CharField(max_length=50, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('branch','path'), name='fin_coa_group_branch_path')]


class ChartImport(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey('departments.Branch', on_delete=models.PROTECT)
    filename = models.CharField(max_length=250)
    source_hash = models.CharField(max_length=64)
    source_groups = models.JSONField(default=list)
    source_rows = models.JSONField(default=list)
    reviewed_rows = models.JSONField(default=list)
    status = models.CharField(max_length=12, default='draft', choices=[(s,s.title()) for s in ('draft','submitted','approved','rejected')])
    prepared_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+',null=True,blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True,blank=True)
    reviewed_at = models.DateTimeField(null=True,blank=True)
    review_note = models.CharField(max_length=500,blank=True)
    result = models.JSONField(default=dict)


class LedgerAccount(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey('departments.Branch', on_delete=models.PROTECT)
    code = models.CharField(max_length=50)
    name = models.CharField(max_length=150)
    kind = models.CharField(max_length=10, choices=[(x, x.title()) for x in ('asset', 'liability', 'equity', 'revenue', 'expense')])
    report_group = models.CharField(max_length=100)
    group = models.ForeignKey('finance.LedgerAccountGroup', on_delete=models.PROTECT, null=True, blank=True, related_name='accounts')
    is_cash = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('branch', 'code'), name='fin_ledger_branch_code'),
                       models.CheckConstraint(condition=models.Q(is_cash=False) | models.Q(kind='asset'), name='fin_ledger_cash_asset')]


class LedgerJournal(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey('departments.Branch', on_delete=models.PROTECT)
    period = models.ForeignKey('materials_control.FiscalPeriod', on_delete=models.PROTECT)
    source_key = models.CharField(max_length=150)
    business_date = models.DateField()
    evidence = models.TextField()
    cash_activity = models.CharField(max_length=20, blank=True)
    is_opening = models.BooleanField(default=False)
    status = models.CharField(max_length=10, choices=[(x, x.title()) for x in ('draft', 'approved', 'posted')], default='draft')
    prepared_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+', null=True, blank=True)
    posted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    posted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('branch', 'source_key'), name='fin_ledger_source_unique'),
                       models.UniqueConstraint(fields=('branch',), condition=models.Q(is_opening=True, status='posted'), name='fin_ledger_opening_unique')]
        indexes = [models.Index(fields=('branch', 'status', 'business_date'), name='fin_ledger_date_idx')]


class LedgerLine(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    journal = models.ForeignKey(LedgerJournal, on_delete=models.PROTECT, related_name='lines')
    account = models.ForeignKey(LedgerAccount, on_delete=models.PROTECT)
    debit = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    credit = models.DecimalField(max_digits=18, decimal_places=2, default=0)

    class Meta:
        constraints = [models.CheckConstraint(condition=(models.Q(debit__gt=0, credit=0) | models.Q(credit__gt=0, debit=0)), name='fin_ledger_line_one_side')]


class OperationalAccountMapping(models.Model):
    """Immutable submitted account set; approved revisions retain history."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey('departments.Branch', on_delete=models.PROTECT)
    outlet = models.ForeignKey('inventory.StoreLocation', on_delete=models.PROTECT, null=True, blank=True)
    profile = models.CharField(max_length=40)
    accounts = models.JSONField(default=dict)
    status = models.CharField(max_length=12, default='submitted', choices=[(s,s.title()) for s in ('submitted','approved','rejected','superseded')])
    prepared_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+',null=True,blank=True)
    evidence = models.CharField(max_length=500)
    review_note = models.CharField(max_length=500,blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True,blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=('branch','profile'),condition=models.Q(outlet__isnull=True,status='approved'),name='fin_map_property_approved'),
            models.UniqueConstraint(fields=('branch','outlet','profile'),condition=models.Q(outlet__isnull=False,status='approved'),name='fin_map_outlet_approved'),
        ]


class ReportingDepartment(models.Model):
    """Client-approved property reporting code, separate from HR department names."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey('departments.Branch', on_delete=models.PROTECT)
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=100)
    evidence = models.CharField(max_length=500)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('code',)
        constraints = [models.UniqueConstraint(fields=('branch','code'),name='fin_reporting_department_code')]


class LedgerDepartmentAttribution(models.Model):
    """Approved reporting-only attribution of an entire individual ledger line."""
    line = models.OneToOneField(LedgerLine,on_delete=models.PROTECT,related_name='department_attribution')
    department = models.ForeignKey(ReportingDepartment,on_delete=models.PROTECT)
    code_snapshot = models.CharField(max_length=30)
    name_snapshot = models.CharField(max_length=100)
    evidence = models.CharField(max_length=500)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    reviewed_at = models.DateTimeField(auto_now_add=True)


class DepartmentSourceMapping(models.Model):
    """Maker-checker policy for whole-journal attribution at future posting."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey('departments.Branch', on_delete=models.PROTECT)
    scope_key = models.CharField(max_length=48)
    department = models.ForeignKey(ReportingDepartment, on_delete=models.PROTECT)
    effective_date = models.DateField()
    evidence = models.CharField(max_length=500)
    status = models.CharField(max_length=12, default='draft', choices=[(s,s.title()) for s in ('draft','approved','rejected')])
    prepared_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+',null=True,blank=True)
    review_note = models.CharField(max_length=500,blank=True)
    reviewed_at = models.DateTimeField(null=True,blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('branch','scope_key'),condition=models.Q(status__in=('draft','approved')),name='fin_department_active_source')]


class LedgerDepartmentSplit(models.Model):
    """Reporting-only share of one posted payroll ledger line; never a GL posting."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    line = models.ForeignKey(LedgerLine,on_delete=models.PROTECT,related_name='department_splits')
    department = models.ForeignKey(ReportingDepartment,on_delete=models.PROTECT)
    code_snapshot = models.CharField(max_length=30)
    name_snapshot = models.CharField(max_length=100)
    debit = models.DecimalField(max_digits=18,decimal_places=2,default=0)
    credit = models.DecimalField(max_digits=18,decimal_places=2,default=0)
    evidence = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=('line','department'),name='fin_department_split_unique'),
            models.CheckConstraint(condition=models.Q(debit__gt=0,credit=0)|models.Q(credit__gt=0,debit=0),name='fin_department_split_one_side'),
        ]


class SharedCostAllocation(models.Model):
    """Independently reviewed reporting allocation; not a new expense or journal."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    line = models.ForeignKey(LedgerLine,on_delete=models.PROTECT,related_name='shared_cost_proposals')
    basis = models.CharField(max_length=16,choices=[('percentage','Percentage'),('consumption','Actual consumption')])
    unit = models.CharField(max_length=40,blank=True)
    shares = models.JSONField(default=list)
    evidence = models.CharField(max_length=500)
    status = models.CharField(max_length=12,default='draft',choices=[(s,s.title()) for s in ('draft','approved','rejected')])
    prepared_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+',null=True,blank=True)
    review_note = models.CharField(max_length=500,blank=True)
    reviewed_at = models.DateTimeField(null=True,blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('line',),condition=models.Q(status__in=('draft','approved')),name='fin_shared_cost_active')]
