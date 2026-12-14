from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('hospitality', '0033_hotel_supply_evidence')]
    operations = [
        migrations.AddField(model_name='facilitybooking', name='customer',
            field=models.ForeignKey('customers.Customer', on_delete=models.PROTECT, null=True, blank=True)),
        migrations.AddField(model_name='facilitybooking', name='event_authorization',
            field=models.OneToOneField('hospitality.POSSettlementAuthorization', on_delete=models.PROTECT, null=True, blank=True)),
        migrations.AddField(model_name='facilitybooking', name='membership_invoice',
            field=models.ForeignKey('hospitality.MembershipInvoice', on_delete=models.PROTECT, null=True, blank=True)),
        migrations.AddConstraint(model_name='facilitybooking',
            constraint=models.CheckConstraint(
                condition=(models.Q(event_authorization__isnull=True,membership_invoice__isnull=True)
                           |models.Q(customer__isnull=False,event_authorization__isnull=False,membership_invoice__isnull=True)
                           |models.Q(customer__isnull=False,event_authorization__isnull=True,membership_invoice__isnull=False)),
                name='hotel_facility_one_billing_link')),
    ]
