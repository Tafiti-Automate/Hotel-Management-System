"""Property-scoped overnight preview and authorized draft preparation."""
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .services import prepare_completed_nights, preview, scope


class PrepareInput(serializers.Serializer):
    action = serializers.ChoiceField(choices=("prepare",))
    business_date = serializers.DateField()
    fingerprint = serializers.RegexField(r"^[a-f0-9]{64}$")


def no_store(data, status=200):
    response = Response(data, status=status)
    response["Cache-Control"] = "no-store"
    return response


class FrontOfficeDayClose(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        # Never accept client-supplied branch/date overrides for this workflow.
        branch = scope(request.user)
        if request.query_params:
            raise ValidationError("The next sequential date and assigned property are selected automatically.")
        data = preview(branch)
        data["can_prepare"] = bool(data["can_prepare"] and request.user.groups.filter(name="Financial Manager").exists())
        return no_store(data)

    def post(self, request):
        scope(request.user, prepare=True)
        form = PrepareInput(data=request.data)
        form.is_valid(raise_exception=True)
        if set(request.data) - {"action", "business_date", "fingerprint"}:
            raise ValidationError("Only the business date and preparation fingerprint are accepted.")
        values = form.validated_data
        result = prepare_completed_nights(
            actor=request.user, day=values["business_date"],
            expected_fingerprint=values["fingerprint"],
        )
        return no_store(result, status=201 if result["created"] else 200)
