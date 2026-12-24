import uuid

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    initial = True
    # The isolated app depends on the existing native room, reservation and
    # accommodation-rate schema. Freeze this to the current hospitality leaf
    # before introducing a reverse migration dependency.
    dependencies = [("hospitality", "__latest__")]
    operations = [
        migrations.CreateModel(
            name="CorporateProfile",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("code", models.CharField(max_length=30)),
                ("name", models.CharField(max_length=160)),
                ("contact_name", models.CharField(blank=True, max_length=100)),
                ("email", models.EmailField(blank=True, max_length=254)),
                ("phone", models.CharField(blank=True, max_length=30)),
                ("active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("branch", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="departments.branch")),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="employees.employee")),
            ],
            options={"ordering": ("name", "code"), "constraints": [models.UniqueConstraint(fields=("branch", "code"), name="booking_corporate_code_property")]},
        ),
        migrations.CreateModel(
            name="BookingRate",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("code", models.CharField(max_length=30)),
                ("name", models.CharField(max_length=100)),
                ("inclusions", models.CharField(blank=True, max_length=250)),
                ("active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("branch", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="departments.branch")),
                ("room_type", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="hospitality.roomtype")),
                ("corporate", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to="front_office_booking.corporateprofile")),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="employees.employee")),
            ],
            options={"ordering": ("name", "code"), "constraints": [models.UniqueConstraint(fields=("branch", "code"), name="booking_rate_code_property")]},
        ),
        migrations.CreateModel(
            name="BookingRateSegment",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("rate", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="segments", to="front_office_booking.bookingrate")),
                ("native_plan", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="booking_segment", to="hospitality.roomrateplan")),
            ],
        ),
        migrations.CreateModel(
            name="BookingGroup",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("corporate_name", models.CharField(blank=True, max_length=160)),
                ("reference", models.CharField(max_length=60, unique=True)),
                ("name", models.CharField(max_length=150)),
                ("arrival", models.DateField()),
                ("departure", models.DateField()),
                ("total", models.DecimalField(decimal_places=2, max_digits=20)),
                ("evidence", models.CharField(max_length=250)),
                ("request_id", models.UUIDField()),
                ("request_digest", models.CharField(max_length=64)),
                ("quote_fingerprint", models.CharField(max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("branch", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="departments.branch")),
                ("corporate", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to="front_office_booking.corporateprofile")),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="employees.employee")),
            ],
            options={"ordering": ("-created_at", "-id"), "constraints": [
                models.UniqueConstraint(fields=("branch", "request_id"), name="booking_group_request_once"),
                models.CheckConstraint(condition=models.Q(departure__gt=models.F("arrival"), total__gt=0), name="booking_group_positive_contract"),
            ]},
        ),
        migrations.CreateModel(
            name="BookingMember",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("room_number", models.CharField(max_length=20)),
                ("plan_name", models.CharField(max_length=100)),
                ("inclusions", models.CharField(blank=True, max_length=250)),
                ("quote_total", models.DecimalField(decimal_places=2, max_digits=20)),
                ("group", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="members", to="front_office_booking.bookinggroup")),
                ("reservation", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="booking_member", to="hospitality.reservation")),
                ("rate", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="front_office_booking.bookingrate")),
            ],
            options={"constraints": [models.CheckConstraint(condition=models.Q(quote_total__gt=0), name="booking_member_positive_total")]},
        ),
        migrations.CreateModel(
            name="StayNightRate",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("night", models.DateField()),
                ("gross", models.DecimalField(decimal_places=2, max_digits=15)),
                ("tax_rate", models.DecimalField(decimal_places=2, max_digits=5)),
                ("net", models.DecimalField(decimal_places=2, max_digits=15)),
                ("tax", models.DecimalField(decimal_places=2, max_digits=15)),
                ("agreement", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="booking_nights", to="hospitality.stayrateagreement")),
                ("source_plan", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="hospitality.roomrateplan")),
            ],
            options={"ordering": ("night",), "constraints": [
                models.UniqueConstraint(fields=("agreement", "night"), name="booking_one_contract_per_night"),
                models.CheckConstraint(condition=models.Q(gross__gt=0, tax_rate__gte=0, tax_rate__lte=100, net__gte=0, tax__gte=0, gross=models.F("net") + models.F("tax")), name="booking_nightly_rate_balanced"),
            ]},
        ),
    ]
