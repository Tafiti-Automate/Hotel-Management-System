import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies=[('finance','0017_operational_account_mapping'),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[
        migrations.CreateModel(name='BankStatementBatch',fields=[
            ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ('account',models.ForeignKey('finance.LedgerAccount',on_delete=models.PROTECT)),
            ('start',models.DateField()),('end',models.DateField()),
            ('opening',models.DecimalField(max_digits=22,decimal_places=2)),('closing',models.DecimalField(max_digits=22,decimal_places=2)),
            ('filename',models.CharField(max_length=250)),('source_hash',models.CharField(max_length=64)),('evidence',models.CharField(max_length=500)),
            ('status',models.CharField(max_length=12,default='draft',choices=[(s,s.title()) for s in ('draft','confirmed','cancelled')])),
            ('prepared_by',models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')),
            ('prepared_at',models.DateTimeField(auto_now_add=True)),
            ('reviewed_by',models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+',null=True,blank=True)),
            ('reviewed_at',models.DateTimeField(null=True,blank=True)),('review_note',models.CharField(max_length=500,blank=True)),
            ('ledger_digest',models.CharField(max_length=64,blank=True)),('approved_summary',models.JSONField(default=dict,blank=True)),
        ],options={'constraints':[
            models.CheckConstraint(condition=models.Q(end__gte=models.F('start')),name='bank_stmt_valid_dates'),
            models.UniqueConstraint(fields=('account',),condition=models.Q(status='draft'),name='bank_stmt_one_draft'),
        ]}),
        migrations.CreateModel(name='BankStatementLine',fields=[
            ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ('batch',models.ForeignKey('finance.BankStatementBatch',on_delete=models.PROTECT,related_name='lines')),
            ('row_number',models.PositiveIntegerField()),('date',models.DateField()),('reference',models.CharField(max_length=100)),
            ('description',models.CharField(max_length=250,blank=True)),('amount',models.DecimalField(max_digits=18,decimal_places=2)),
            ('ledger_line',models.OneToOneField('finance.LedgerLine',on_delete=models.PROTECT,null=True,blank=True)),
            ('history',models.JSONField(default=list,blank=True)),
        ],options={'constraints':[
            models.UniqueConstraint(fields=('batch','row_number'),name='bank_stmt_row_unique'),
            models.CheckConstraint(condition=~models.Q(amount=0),name='bank_stmt_nonzero'),
        ]}),
    ]
