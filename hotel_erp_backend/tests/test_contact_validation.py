import pytest
from rest_framework.exceptions import ValidationError
from core.phone_validation import normalize_contact_phone, normalize_contact_email


@pytest.mark.parametrize(("raw","expected"),[
    ("0701 234 567","+256701234567"),
    ("00256701234567","+256701234567"),
    ("+44 20 7946 0958","+442079460958"),
    ("00254 712 345 678","+254712345678"),
    ("+1 (202) 555-0123","+12025550123"),
    ("",""),
])
def test_normalize_phone_formats(raw,expected):
    assert normalize_contact_phone(raw)==expected


@pytest.mark.parametrize("raw", ["123","ABC0701234567","++256701234567","+99900000000","442079460958","070123456789","٠٧٠١٢٣٤٥٦٧"])
def test_reject_invalid_phone(raw):
    with pytest.raises(ValidationError):
        normalize_contact_phone(raw)


def test_optional_contact_and_email():
    assert normalize_contact_email("  guest+visit@example.org ")=="guest+visit@example.org"
    assert normalize_contact_email("")==""
    with pytest.raises(ValidationError):
        normalize_contact_phone("",allow_blank=False)
    for invalid in ("not-an-email","someone@@example.com","a..b@example.com"):
        with pytest.raises(ValidationError):
            normalize_contact_email(invalid)


def test_payroll_mobile_payout_field_validation():
    from apps.employees.payroll_serializers import PayrollProfileSerializer
    serializer = PayrollProfileSerializer()
    assert serializer.validate_mobile_money_number("0772123456") == "+256772123456"
    assert serializer.validate_mobile_money_number("") == ""
    for invalid in ("0414123456", "not-a-number", "+442079460958"):
        with pytest.raises(ValidationError):
            serializer.validate_mobile_money_number(invalid)
