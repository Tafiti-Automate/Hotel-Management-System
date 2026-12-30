import re
from rest_framework import serializers

UGANDA_PHONE_MESSAGE = "Enter a valid Uganda phone number, for example 0701234567 or +256701234567."

def normalize_uganda_phone(value, *, allow_blank=True):
    raw = str(value or "").strip()
    if not raw:
        if allow_blank:
            return ""
        raise serializers.ValidationError(UGANDA_PHONE_MESSAGE)
    compact = re.sub(r"[\s\-().]", "", raw)
    if compact.startswith("00256"):
        compact = "+256" + compact[5:]
    if compact.startswith("+256"):
        national = compact[4:]
    elif compact.startswith("256"):
        national = compact[3:]
    elif compact.startswith("0"):
        national = compact[1:]
    else:
        national = compact
    if not re.fullmatch(r"[2347][0-9]{8}", national):
        raise serializers.ValidationError(UGANDA_PHONE_MESSAGE)
    return f"+256{national}"


CONTACT_PHONE_MESSAGE = (
    "Enter a valid phone number, for example 0701234567 or an international "
    "number such as +442079460958."
)


def normalize_contact_phone(value, *, allow_blank=True):
    """Validate telephone format; never assume a foreign national calling code.

    Uganda local numbers use the existing policy. An international number must
    include its calling code (+ or 00), have valid numbering-plan structure,
    and not contain letters or extensions. This is format validation, not proof
    of ownership or reachability.
    """
    raw = str(value or "").strip()
    if not raw:
        if allow_blank:
            return ""
        raise serializers.ValidationError(CONTACT_PHONE_MESSAGE)
    compact = re.sub(r"[\s\-().]", "", raw)
    if not re.fullmatch(r"\+?[0-9]+", compact):
        raise serializers.ValidationError(CONTACT_PHONE_MESSAGE)
    if compact.startswith("00"):
        compact = "+" + compact[2:]
    if not compact.startswith("+") or compact.startswith("+256"):
        try:
            return normalize_uganda_phone(compact, allow_blank=False)
        except serializers.ValidationError:
            raise serializers.ValidationError(CONTACT_PHONE_MESSAGE)
    if not re.fullmatch(r"\+[1-9][0-9]{6,14}", compact):
        raise serializers.ValidationError(CONTACT_PHONE_MESSAGE)
    import phonenumbers

    try:
        number = phonenumbers.parse(compact, None)
        if not phonenumbers.is_valid_number(number):
            raise ValueError("invalid numbering plan")
        return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)
    except (phonenumbers.NumberParseException, ValueError):
        raise serializers.ValidationError(CONTACT_PHONE_MESSAGE)


def normalize_contact_email(value, *, allow_blank=True):
    """Django's email syntax validation with a field-specific message."""
    from django.core.validators import validate_email
    from django.core.exceptions import ValidationError

    email = str(value or "").strip()
    if not email and allow_blank:
        return ""
    try:
        validate_email(email)
    except ValidationError:
        raise serializers.ValidationError("Enter a valid email address.")
    return email


def normalize_momo_phone(value):
    """Provider requires a Uganda mobile number in digits-only international format."""
    try:
        mobile = normalize_uganda_phone(value, allow_blank=False)
    except serializers.ValidationError:
        raise serializers.ValidationError("Enter a valid Ugandan mobile number.")
    if not re.fullmatch(r"\+2567[0-9]{8}", mobile):
        raise serializers.ValidationError("Enter a valid Ugandan mobile number.")
    return mobile[1:]
