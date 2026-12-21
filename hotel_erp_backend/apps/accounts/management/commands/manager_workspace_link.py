"""Create or revoke a reviewed pair of already-provisioned manager identities."""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from rest_framework.authtoken.models import Token

from apps.accounts.models import User, WorkspaceManagerLink
from apps.accounts.workspace_access import combined_enabled, manager_identity
from apps.audit_logs.services import record_audit


class Command(BaseCommand):
    help = "Authorize one named manager's existing hotel and supermarket accounts, or revoke that authorization."

    def add_arguments(self, parser):
        parser.add_argument("--hotel", required=True, help="Existing hotel manager username")
        parser.add_argument("--retail", help="Existing supermarket manager username")
        parser.add_argument("--confirm-same-person", action="store_true",
                            help="Attest that authorized administrators verified both accounts belong to the same person")
        parser.add_argument("--revoke", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        if not combined_enabled():
            raise CommandError("Workspace links are only supported in combined installations.")
        if options["revoke"]:
            link = WorkspaceManagerLink.objects.select_for_update().filter(hotel_account__username=options["hotel"]).first()
            if not link:
                raise CommandError("No link found for that hotel account.")
            Token.objects.filter(workspace_switch_session__link=link).delete()
            link.is_active = False
            link.save(update_fields=["is_active"])
            record_audit(action="manager_workspace_link_revoked", entity_type="accounts.WorkspaceManagerLink", entity_id=str(link.pk))
            self.stdout.write(self.style.SUCCESS("Workspace switching revoked. Switched sessions invalidated."))
            return
        if not options["retail"] or not options["confirm_same_person"]:
            raise CommandError("Supply --retail and --confirm-same-person after verifying both account owners.")
        accounts = {u.username: u for u in User.objects.select_for_update().filter(
            username__in=(options["hotel"], options["retail"]),
        ).order_by("pk")}
        hotel, retail = accounts.get(options["hotel"]), accounts.get(options["retail"])
        if not hotel or not retail or hotel.pk == retail.pk:
            raise CommandError("Two existing distinct accounts are required.")
        h, r = manager_identity(hotel, "hospitality"), manager_identity(retail, "retail")
        if not h or not r or h[0] != r[0] or h[2] != r[2]:
            raise CommandError("Both accounts must be active employees with the same supported managerial role and full name, in opposite classified branches.")
        existing = list(WorkspaceManagerLink.objects.select_for_update().filter(
            Q(hotel_account_id__in=(hotel.pk, retail.pk)) | Q(retail_account_id__in=(hotel.pk, retail.pk)),
        ))
        if existing and (len(existing) != 1 or existing[0].hotel_account_id != hotel.pk or existing[0].retail_account_id != retail.pk):
            raise CommandError("An account is already bound to a different reviewed pair. Do not reuse manager identities.")
        if existing and existing[0].is_active:
            raise CommandError("This link already exists. Revoke it before reviewing changes to assignments.")
        link = existing[0] if existing else WorkspaceManagerLink(hotel_account=hotel, retail_account=retail)
        link.hotel_branch_id, link.retail_branch_id, link.role, link.is_active = h[1], r[1], h[0], True
        link.save()
        record_audit(action="manager_workspace_link_approved", entity_type="accounts.WorkspaceManagerLink",
                     entity_id=str(link.pk), metadata={"hotel_account": str(hotel.pk), "retail_account": str(retail.pk),
                     "hotel_branch": h[1], "retail_branch": r[1], "role": h[0], "same_person_verified": True})
        self.stdout.write(self.style.SUCCESS("Manager workspace link approved. Both accounts can now switch."))
