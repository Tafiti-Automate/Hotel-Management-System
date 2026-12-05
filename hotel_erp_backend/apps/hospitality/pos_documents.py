"""Outlet document preferences and explicit per-check guest count."""
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from apps.hospitality.cash_config import cash_config

def preferences(outlet_id):
    cfg=cash_config(outlet_id)
    data=cfg.get("documents",{}) if cfg else {}
    if not isinstance(data,dict):
        raise ValidationError("Invalid POS document configuration.")
    footer=data.get("footer_note","")
    presets=data.get("kot_notes",[])
    if not isinstance(footer,str) or len(footer)>500 or not isinstance(presets,list) or len(presets)>50 or any(not isinstance(x,str) or not x.strip() or len(x.strip())>250 for x in presets):
        raise ValidationError("Configure a footer of up to 500 characters and up to 50 valid KOT notes.")
    return {"footer_note":footer.strip(),"kot_notes":list(dict.fromkeys(x.strip() for x in presets))}

def valid_pax(value):
    if value is None:
        return None
    if type(value) is not int or not 1<=value<=255:
        raise ValidationError("Number of Pax must be a whole number from 1 to 255, or unset.")
    return value

def document_info(check):
    from apps.hospitality.models import POSDayClosure
    day=timezone.localdate()
    return {"pax":getattr(check,"pax",None),"footer_note":getattr(check,"footer_snapshot",""),
        "posting_date":day.isoformat(),"posting_date_locked":POSDayClosure.objects.filter(outlet_id=check.outlet_id,business_date=day).exists() if getattr(check,"outlet_id",None) else False}
