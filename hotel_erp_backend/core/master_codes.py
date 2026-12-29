"""Name-based master-data codes, allocated inside the owning scope's lock."""
from django.utils.text import slugify


def allocate_master_code(rows, *, name, prefix, max_length):
    """Return a readable unused code; the caller must lock the parent scope.

    Keep the suffix within the model field length. Case-insensitive lookup also
    protects older manually configured lowercase codes. Never rewrite a record.
    """
    base = slugify(name or "").upper().replace("_", "-").strip("-") or prefix
    base = base[:max_length].rstrip("-") or prefix
    candidate = base
    suffix = 2
    while rows.filter(code__iexact=candidate).exists():
        tail = f"-{suffix}"
        candidate = base[:max_length - len(tail)].rstrip("-") + tail
        suffix += 1
    return candidate
