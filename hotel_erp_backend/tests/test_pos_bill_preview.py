from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError

from apps.hospitality.bill_preview import build_bill_preview


class ProvisionalBillTests(SimpleTestCase):
    def check(self, status="open"):
        return SimpleNamespace(pk=1, reference="POS-1", status=status,
                               outlet=SimpleNamespace(name="Restaurant"),
                               table_reference="T1")

    def line(self, total, *, voided=False):
        return {"id": total, "item_name_snapshot": "Menu item", "quantity": Decimal("1.0000"),
                "unit_price_snapshot": Decimal(total), "line_total": Decimal(total),
                "voided_at": "voided" if voided else None}

    def test_decimal_total_ignores_voided_lines(self):
        bill = build_bill_preview(self.check(), [
            self.line("0.10"), self.line("0.20"), self.line("5000.00", voided=True),
        ], cashier_session_open=True)
        self.assertEqual(bill["draft_total"], "0.30")
        self.assertEqual(bill["active_line_count"], 2)
        self.assertTrue(bill["cashier_session_open"])
        self.assertFalse(bill["settlement_enabled"])
        self.assertEqual(len(bill["methods"]), 8)
        self.assertTrue(all(not method["enabled"] for method in bill["methods"]))

    def test_empty_bill_has_zero_total_and_no_settlement(self):
        bill = build_bill_preview(self.check(), [])
        self.assertEqual(bill["draft_total"], "0.00")
        self.assertEqual(bill["lines"], [])
        self.assertFalse(bill["settlement_enabled"])

    def test_closed_check_is_rejected(self):
        for status in ("settled", "void"):
            with self.subTest(status=status), self.assertRaises(ValidationError):
                build_bill_preview(self.check(status), [])
