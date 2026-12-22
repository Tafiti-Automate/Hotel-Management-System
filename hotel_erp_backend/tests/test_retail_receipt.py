from decimal import Decimal as D
from types import SimpleNamespace
from apps.sales.retail_receipt import receipt_tax_breakdown


def test_mixed_receipt_tax_categories_are_reconciled_from_stored_lines():
    sale=SimpleNamespace(net=D('400'),tax=D('36'),gross=D('436'),lines=[
        dict(tax_category='standard',tax_rate='18.0000',net='100.00',tax='18.00',gross='118.00'),
        dict(tax_category='standard',tax_rate='18',net='100.00',tax='18.00',gross='118.00'),
        dict(tax_category='zero',tax_rate='0',net='100.00',tax='0',gross='100.00'),
        dict(tax_category='exempt',tax_rate='0',net='100.00',tax='0',gross='100.00'),
    ])
    assert receipt_tax_breakdown(sale)==[
        dict(category='standard',rate='18',net='200.00',tax='36.00',gross='236.00'),
        dict(category='zero',rate='0',net='100.00',tax='0.00',gross='100.00'),
        dict(category='exempt',rate='0',net='100.00',tax='0.00',gross='100.00'),
    ]
    sale.gross=D('437')
    assert receipt_tax_breakdown(sale)==[]
    sale.lines[0].pop('tax_category')
    assert receipt_tax_breakdown(sale)==[]
