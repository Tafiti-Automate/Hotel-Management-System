import uuid
from django.conf import settings
from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('finance','0015_asset_acquisitions'),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name='LedgerAccountGroup',fields=[
            ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ('name',models.CharField(max_length=150)),('path',models.CharField(max_length=500)),('source_code',models.CharField(max_length=50,blank=True)),
            ('branch',models.ForeignKey('departments.Branch',on_delete=models.PROTECT)),
            ('parent',models.ForeignKey('finance.ledgeraccountgroup',on_delete=models.PROTECT,null=True,blank=True,related_name='children')),
        ],options={'constraints':[models.UniqueConstraint(fields=('branch','path'),name='fin_coa_group_branch_path')]}),
        migrations.CreateModel(name='ChartImport',fields=[
            ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ('filename',models.CharField(max_length=250)),('source_hash',models.CharField(max_length=64)),
            ('source_groups',models.JSONField(default=list)),('source_rows',models.JSONField(default=list)),('reviewed_rows',models.JSONField(default=list)),
            ('status',models.CharField(max_length=12,default='draft',choices=[(s,s.title()) for s in ('draft','submitted','approved','rejected')])),
            ('created_at',models.DateTimeField(auto_now_add=True)),('submitted_at',models.DateTimeField(null=True,blank=True)),('reviewed_at',models.DateTimeField(null=True,blank=True)),
            ('review_note',models.CharField(max_length=500,blank=True)),('result',models.JSONField(default=dict)),
            ('branch',models.ForeignKey('departments.Branch',on_delete=models.PROTECT)),
            ('prepared_by',models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')),
            ('reviewed_by',models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+',null=True,blank=True)),
        ]),
        migrations.AddField(model_name='ledgeraccount',name='group',field=models.ForeignKey('finance.LedgerAccountGroup',on_delete=models.PROTECT,null=True,blank=True,related_name='accounts')),
    ]
