"""Durable bill hold and authoritative provider verification. No automatic resend."""
import re,uuid
from decimal import Decimal,InvalidOperation
from hashlib import sha256
from django.conf import settings
from django.db import transaction,IntegrityError
from django.utils import timezone
from django.utils.crypto import salted_hmac,constant_time_compare
from rest_framework.exceptions import ValidationError,PermissionDenied,NotFound
from apps.departments.models import Branch
from apps.finance.operational_mapping import approved_accounts
from .models import POSCheck,POSElectronicEvidence,POSProviderAttempt
from .cash_settlement import cashier_for_check,settle_cash
from .electronic_evidence import submit_evidence,settlement_enabled,snapshot
from .settlement_preflight import bill_fingerprint
from .extra_charges import extra_amount
from .services import require_property
from .momo_client import MTNClient,ProviderError,validate_base
def config(check,initiate=False):
    if initiate and not settings.POS_MOMO_ENABLED:raise ValidationError('MTN collection is disabled.')
    if str(check.branch_id)!=settings.POS_MOMO_BRANCH or str(check.outlet_id) not in {x.strip() for x in settings.POS_MOMO_OUTLETS.split(',')}:
        raise ValidationError('MTN merchant is not assigned to this property and outlet.')
    vals=[settings.POS_MOMO_BASE_URL,settings.POS_MOMO_API_USER,settings.POS_MOMO_API_KEY,settings.POS_MOMO_SUBSCRIPTION_KEY]
    if not all(vals):raise ValidationError('MTN merchant configuration is incomplete.')
    try:base=validate_base(vals[0])
    except ProviderError as exc:raise ValidationError(str(exc)) from exc
    if base=='https://sandbox.momodeveloper.mtn.com':raise ValidationError('Sandbox funds cannot settle UGX POS bills.')
    merchant=sha256((base+'|'+vals[1]+'|mtnuganda').encode()).hexdigest()
    return MTNClient(base,*vals[1:]),merchant
def enabled(check):
    try:
        config(check,True)
        return settlement_enabled(check.outlet_id,'mobile_money') and bool(approved_accounts(check.branch_id,'pos_mobile_money',check.outlet_id))
    except ValidationError:return False
def phone(value):
    if not isinstance(value,str):raise ValidationError('Enter a Ugandan mobile number.')
    p=value.strip().replace(' ','').replace('-','')
    if p.startswith('+'):p=p[1:]
    if re.fullmatch(r'07\d{8}',p):p='256'+p[1:]
    if not re.fullmatch(r'2567\d{8}',p):raise ValidationError('Enter a valid Ugandan mobile number.')
    return p
def digest(p):return salted_hmac('tafiti-pos-momo-payer',p,algorithm='sha256').hexdigest()
def payload(a):
    return dict(provider=a.provider,provider_status=a.status,provider_request=str(a.pk),provider_reference=a.financial_reference or '',payer_hint=a.payer_hint)
def reserve(user,check,payer,fingerprint):
    with transaction.atomic():
        cashier_for_check(user,check)
        Branch.objects.select_for_update().get(pk=check.branch_id)
        check=POSCheck.objects.select_for_update().get(pk=check.pk)
        client,merchant=config(check,True)
        if not enabled(check):raise ValidationError('Approved electronic settlement and clearing configuration required.')
        if check.reservation_id:raise ValidationError('Room service must use the guest folio.')
        lines=snapshot(check)
        if fingerprint!=bill_fingerprint(check,lines):raise ValidationError('Bill changed; refresh first.')
        total=sum((r['line_total'] for r in lines if not r['voided_at']),Decimal('0.00'))+extra_amount(check)
        settle_cash(user,check,amount=total,fingerprint=fingerprint,validate_only=True)
        key=uuid.uuid4()
        evidence,_=submit_evidence(user,check,channel='mobile_money',reference=str(key).upper(),amount=total,fingerprint=fingerprint)
        a=POSProviderAttempt.objects.create(id=key,evidence=evidence,merchant_fingerprint=merchant,payer_digest=digest(payer),payer_hint=payer[-4:])
        return a,client
def start(user,check,number,fingerprint,confirmed):
    if confirmed is not True:raise ValidationError('Confirm customer consent before requesting payment.')
    payer=phone(number)
    if transaction.get_connection().in_atomic_block:raise ValidationError('Payment dispatch requires a non-atomic request.')
    a,client=reserve(user,check,payer,fingerprint)
    try:client.request(a.pk,a.evidence.amount,payer,a.pk)
    except ProviderError:
        a.refresh_from_db();return a
    POSProviderAttempt.objects.filter(pk=a.pk,status='unknown').update(status='pending')
    a.refresh_from_db();return a
def refresh(user,check,attempt_id,finance=False):
    with transaction.atomic():
        if finance:
            require_property(user,check.branch_id)
            if not user.groups.filter(name='Financial Manager').exists():raise PermissionDenied('Finance role required.')
        else:employee=cashier_for_check(user,check)
        Branch.objects.select_for_update().get(pk=check.branch_id)
        a=POSProviderAttempt.objects.select_for_update().filter(pk=attempt_id,evidence__pos_check=check).first()
        if not a or (not finance and a.evidence.session.cashier_id!=employee.pk):raise NotFound('Payment request not found.')
        if a.status in ('successful','failed'):return a
        client,merchant=config(check)
        if merchant!=a.merchant_fingerprint:raise ValidationError('Original merchant configuration required.')
        now=timezone.now()
        if a.last_checked_at and (now-a.last_checked_at).total_seconds()<5:return a
        a.last_checked_at=now;a.save(update_fields=['last_checked_at'])
    try:data=client.status(a.pk)
    except ProviderError:
        # A different status poll may have completed while this call failed.
        # Return persisted state, never the stale pre-network snapshot.
        a.refresh_from_db()
        return a
    with transaction.atomic():
        Branch.objects.select_for_update().get(pk=check.branch_id)
        a=POSProviderAttempt.objects.select_for_update().get(pk=a.pk)
        if a.status in ('successful','failed'):return a
        evidence=POSElectronicEvidence.objects.select_for_update().get(pk=a.evidence_id)
        if evidence.status!='pending':raise ValidationError('Unexpected evidence state; investigate.')
        try:
            payer=data.get('payer') or {}
            match=(str(data.get('externalId'))==str(a.pk) and data.get('currency')=='UGX' and Decimal(str(data.get('amount')))==evidence.amount and payer.get('partyIdType')=='MSISDN' and constant_time_compare(digest(phone(payer.get('partyId'))),a.payer_digest))
        except (InvalidOperation,ValueError,TypeError,AttributeError,ValidationError):match=False
        state=data.get('status')
        if state not in ('PENDING','SUCCESSFUL','FAILED') or not match:a.status='mismatch'
        elif state=='PENDING':a.status='pending'
        elif state=='FAILED':
            a.status='failed';evidence.status='rejected';evidence.review_note='Authenticated MTN status confirmed failed; no settlement.'
            evidence.save(update_fields=['status','review_note'])
        else:
            ref=data.get('financialTransactionId')
            if not isinstance(ref,str) or not re.fullmatch(r'[A-Z0-9][A-Z0-9._/-]{2,99}',ref.strip().upper()):a.status='mismatch'
            else:
                ref=ref.strip().upper()
                if POSProviderAttempt.objects.filter(financial_reference=ref).exclude(pk=a.pk).exists() or POSElectronicEvidence.objects.filter(channel='mobile_money',reference=ref).exclude(pk=evidence.pk).exists():a.status='mismatch'
                else:
                    try:
                        with transaction.atomic():
                            evidence.reference=ref;evidence.save(update_fields=['reference'])
                            a.status='successful';a.financial_reference=ref;a.save(update_fields=['status','financial_reference'])
                    except IntegrityError:a.status='mismatch';a.financial_reference=None
        a.save(update_fields=['status','financial_reference'])
        return a
