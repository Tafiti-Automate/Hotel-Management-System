"""Approved fixed non-inventory POS fee snapshots."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from rest_framework.exceptions import ValidationError
from apps.hospitality.cash_config import cash_config

ZERO=Decimal("0.00")

def extra_snapshot(check):
    data=getattr(check,"extra_charge",{})
    if not data:
        return {}
    if not isinstance(data,dict) or set(data)!={"code","label","amount","tax","revenue_account"}:
        raise ValidationError("Invalid extra charge snapshot; contact Finance.")
    from apps.hospitality.settlement_preflight import money_amount
    amount,tax=money_amount(data["amount"]),money_amount(data["tax"])
    if amount<=ZERO or tax>=amount or not all(isinstance(data[k],str) and data[k].strip() for k in ("code","label","revenue_account")):
        raise ValidationError("Invalid extra charge snapshot; contact Finance.")
    return {"code":data["code"],"label":data["label"],"amount":format(amount,".2f"),"tax":format(tax,".2f"),"revenue_account":data["revenue_account"]}

def extra_amount(check):
    return Decimal(extra_snapshot(check).get("amount","0.00"))

def approved_options(check):
    cfg=cash_config(check.outlet_id)
    policy=cfg.get("extra_charges") if cfg else None
    if not isinstance(policy,dict) or policy.get("enabled") is not True or policy.get("tax_and_revenue_approved") is not True:
        return []
    types=policy.get("types")
    if not isinstance(types,dict):
        raise ValidationError("Invalid extra-charge configuration.")
    from apps.finance.ledger_models import LedgerAccount
    from apps.hospitality.settlement_preflight import money_amount
    result=[]
    for code,item in types.items():
        if not isinstance(code,str) or not 1<=len(code)<=50 or not isinstance(item,dict):
            raise ValidationError("Invalid extra-charge code or policy.")
        label,account=item.get("label"),item.get("revenue_account")
        if not isinstance(label,str) or not label.strip() or len(label)>150 or not isinstance(account,str) or not account.strip():
            raise ValidationError("Configure the fee label and approved revenue account.")
        amount=money_amount(item.get("amount"))
        try:
            rate=Decimal(str(item.get("tax_rate")))
        except (InvalidOperation,ValueError,TypeError):
            raise ValidationError("Invalid extra-charge tax rate.")
        if not rate.is_finite() or rate<0 or rate>100 or amount<=ZERO:
            raise ValidationError("Positive fee and valid approved tax rate required.")
        if not LedgerAccount.objects.filter(branch_id=check.branch_id,code=account,is_active=True,kind="revenue",is_cash=False).exists():
            raise ValidationError("Extra-charge revenue account is not active in this property.")
        tax=(amount*rate/(100+rate)).quantize(Decimal(".01"),rounding=ROUND_HALF_UP)
        result.append({"code":code,"label":label.strip(),"amount":format(amount,".2f"),"tax":format(tax,".2f"),"revenue_account":account})
    return sorted(result,key=lambda row:row["label"])

def approved_fee(check,code):
    if not isinstance(code,str):
        raise ValidationError("Select an approved extra charge.")
    fee=next((row for row in approved_options(check) if row["code"]==code),None)
    if not fee:
        raise ValidationError("Extra charge is not approved for this outlet.")
    return fee

def validate_fee_for_settlement(check):
    snapshot=extra_snapshot(check)
    if snapshot and approved_fee(check,snapshot["code"])!=snapshot:
        raise ValidationError("Extra charge policy changed; remove and reapply before settlement.")
    return snapshot
