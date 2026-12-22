"""Receipt presentation based on persisted sale evidence."""
from collections import defaultdict
from decimal import Decimal, InvalidOperation

ZERO = Decimal('0.00')
CATEGORIES = ('standard', 'zero', 'exempt')


def snapshot_receipt_context(store, cashier):
    """Capture merchant and operator labels at settlement, not at reprint."""
    branch = store.branch
    company = branch.hotel if branch else None
    user = cashier.user

    def clean(value):
        return str(value or '').strip()

    def attr(obj, name):
        return clean(getattr(obj, name, ''))

    address = attr(store, 'address') or attr(branch, 'physical_address') or attr(branch, 'location') or attr(company, 'address')
    city = attr(branch, 'city') or attr(company, 'city')
    country = attr(branch, 'country') or attr(company, 'country')
    parts = []
    for part in (address, city, country):
        if part and not any(part.casefold() in existing.casefold() for existing in parts):
            parts.append(part)
    return {
        'business_name': attr(company, 'name') or attr(branch, 'name') or attr(store, 'name'),
        'legal_name': attr(company, 'legal_name'),
        'address': ', '.join(parts),
        'phone': attr(branch, 'contact') or attr(company, 'phone'),
        'email': attr(branch, 'email') or attr(company, 'email'),
        'tin': attr(company, 'tax_identification_number'),
        'branch_name': attr(branch, 'name'),
        'branch_code': attr(branch, 'branch_code'),
        'outlet_name': attr(store, 'name'),
        'cashier_name': clean(user.get_full_name()) or clean(user.username),
        'cashier_code': attr(user, 'employee_code'),
    }


def receipt_tax_breakdown(sale):
    """Group immutable line tax snapshots, never read current product prices."""
    groups = defaultdict(lambda: [ZERO, ZERO, ZERO])
    try:
        for line in sale.lines:
            category = line['tax_category']
            rate = Decimal(line['tax_rate'])
            net, tax, gross = (Decimal(line[key]) for key in ('net', 'tax', 'gross'))
            if (category not in CATEGORIES or not rate.is_finite() or not ZERO <= rate <= 100
                    or (category == 'standard') != (rate > ZERO)
                    or any(not value.is_finite() or value < ZERO for value in (net, tax, gross))
                    or net + tax != gross or (rate == ZERO and tax != ZERO)):
                return []
            row = groups[(category, rate)]
            row[0] += net
            row[1] += tax
            row[2] += gross
        if tuple(sum((row[i] for row in groups.values()), ZERO) for i in range(3)) != (sale.net, sale.tax, sale.gross):
            return []
    except (KeyError, TypeError, ValueError, InvalidOperation):
        return []
    return [
        {'category': category, 'rate': format(rate.normalize(), 'f'),
         'net': format(net, '.2f'), 'tax': format(tax, '.2f'), 'gross': format(gross, '.2f')}
        for (category, rate), (net, tax, gross) in sorted(groups.items(), key=lambda entry: (CATEGORIES.index(entry[0][0]), entry[0][1]))
    ]
