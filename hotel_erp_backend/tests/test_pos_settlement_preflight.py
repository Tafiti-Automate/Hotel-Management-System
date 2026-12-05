from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError

from apps.hospitality.settlement_preflight import bill_fingerprint, validate_tender


class SettlementPreflightTests(SimpleTestCase):
    def test_cash_change(self):
        self.assertEqual(validate_tender("cash", Decimal("35000.00"), "50000"),
                         (Decimal("50000.00"), Decimal("15000.00"), ""))

    def test_invalid_and_insufficient_cash(self):
        for amount in ("NaN", "Infinity", "-1", "0", "34999.99", "35000.001", "1e50"):
            with self.subTest(amount=amount), self.assertRaises(ValidationError):
                validate_tender("cash", Decimal("35000"), amount)

    def test_electronic_reference_and_exact_amount(self):
        self.assertEqual(validate_tender("electronic", Decimal("35000"), "35000", "TX-123"),
                         (Decimal("35000.00"), Decimal("0.00"), "TX-123"))
        for amount, reference in (("34999", "TX-123"), ("35000", ""), ("35001", "TX-123"), ("35000", "a\nb")):
            with self.subTest(amount=amount, reference=reference), self.assertRaises(ValidationError):
                validate_tender("electronic", Decimal("35000"), amount, reference)

    def test_unsupported_methods_rejected(self):
        with self.assertRaises(ValidationError):
            validate_tender("room_charge", Decimal("35000"), "35000")

    def test_fingerprint_detects_line_replacement_and_void(self):
        check = SimpleNamespace(pk="check-1")
        line = {"id": "line-a", "quantity": Decimal("1"), "unit_price_snapshot": Decimal("100"),
                "line_total": Decimal("100"), "voided_at": None}
        original = bill_fingerprint(check, [line])
        self.assertNotEqual(original, bill_fingerprint(check, [dict(line, id="line-b")]))
        self.assertNotEqual(original, bill_fingerprint(check, [dict(line, voided_at=True)]))
        self.assertNotEqual(original, bill_fingerprint(check, [dict(line, quantity=Decimal("2"))]))
        self.assertEqual(original, bill_fingerprint(check, [line, dict(line, id="void", voided_at=True)]))
