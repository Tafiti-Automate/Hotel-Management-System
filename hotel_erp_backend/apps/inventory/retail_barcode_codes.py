"""Private barcode namespace and Code 128 geometry for retail labels."""
import re
from reportlab.graphics.barcode.code128 import Code128

FORMATS = {'50x30': (50, 30), '60x40': (60, 40), '80x50': (80, 50)}
MAX_LABELS = 200
INTERNAL_PATTERN = re.compile(r'AX-[0-9]{10}', re.IGNORECASE | re.ASCII)


def reserved_code(code):
    return INTERNAL_PATTERN.fullmatch(code) is not None


def label_geometry(code, label_width):
    """Encode exact scanner payload; include ten quiet-zone modules on each side."""
    if not re.fullmatch(r'[!-~]{1,100}', code, re.ASCII):
        raise ValueError('This barcode contains unsupported characters.')
    barcode = Code128(code)
    if barcode.validate() != code:
        raise ValueError('This barcode cannot be encoded exactly.')
    barcode.encode()
    pattern = barcode.decompose()
    x = 10
    bars = []
    for symbol in pattern:
        width = ord(symbol.lower()) - ord('a') + 1
        if width not in (1, 2, 3, 4):
            raise ValueError('Invalid barcode pattern.')
        if symbol.isupper():
            bars.append({'x': x, 'width': width})
        x += width
    modules = x + 10
    # 0.254 mm is two dots on common 203 dpi thermal hardware.
    # Use wider modules where the selected label permits them.
    usable = label_width - 4
    module_mm = next((w for w in (0.381, 0.254) if modules * w <= usable), None)
    if module_mm is None:
        raise ValueError('Barcode is too long for this label. Select a larger label or generate an internal barcode.')
    return dict(modules=modules, bars=bars, width_mm=round(modules * module_mm, 3))
