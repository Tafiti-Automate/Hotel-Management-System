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


def test_uganda_and_empty_numbers_do_not_require_foreign_parser(monkeypatch):
    import builtins
    original_import = builtins.__import__

    def missing_foreign_parser(name, *args, **kwargs):
        if name == "phonenumbers":
            raise ModuleNotFoundError("phonenumbers unavailable")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", missing_foreign_parser)
    assert normalize_contact_phone("+256701234567") == "+256701234567"
    assert normalize_contact_phone("0701234567") == "+256701234567"
    assert normalize_contact_phone("") == ""
    with pytest.raises(ValidationError):
        normalize_contact_phone("070123456789")
    # International validation must fail closed rather than accepting unverified numbers.
    with pytest.raises(ModuleNotFoundError):
        normalize_contact_phone("+442079460958")


def test_phone_parser_pin_matches_production_and_development_manifests():
    from pathlib import Path
    backend = Path(__file__).resolve().parents[1]
    manifests = [
        backend / "requirements.txt",
        backend / "requirements" / "base.txt",
        backend / "requirements" / "prod.txt",
    ]
    pins = []
    for manifest in manifests:
        declarations = [
            line.strip() for line in manifest.read_text().splitlines()
            if line.lower().strip().startswith("phonenumbers")
        ]
        assert len(declarations) == 1, f"Missing or duplicated dependency in {manifest.name}"
        assert declarations[0].startswith("phonenumbers=="), f"Pin parser in {manifest.name}"
        pins.append(declarations[0])
    assert len(set(pins)) == 1, "Production and CI must install the same numbering-plan release"
