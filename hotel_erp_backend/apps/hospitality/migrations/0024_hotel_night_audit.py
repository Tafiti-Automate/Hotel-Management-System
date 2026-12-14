import uuid
from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies=[('hospitality','0023_folio_settlement_checkout')]
    operations=[migrations.CreateModel(name='HotelNightAudit',fields=[
        ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
        ('branch',models.ForeignKey('departments.Branch',on_delete=models.PROTECT)),
        ('business_date',models.DateField()),
        ('prepared_by',models.ForeignKey('accounts.User',on_delete=models.PROTECT,related_name='+')),
        ('closed_by',models.ForeignKey('accounts.User',on_delete=models.PROTECT,related_name='+',null=True,blank=True)),
        ('prepared_at',models.DateTimeField(auto_now_add=True)),('closed_at',models.DateTimeField(null=True,blank=True)),
        ('evidence',models.CharField(max_length=500)),('review_note',models.CharField(max_length=500,blank=True)),
        ('fingerprint',models.CharField(max_length=64)),('snapshot',models.JSONField()),
        ('status',models.CharField(max_length=12,default='submitted',choices=[('submitted','Submitted'),('closed','Closed'),('rejected','Rejected')]))
    ],options={'constraints':[models.UniqueConstraint(fields=['branch','business_date'],condition=models.Q(status__in=('submitted','closed')),name='hotel_one_active_night_audit')]})]
