from decimal import Decimal
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .services import create_window, list_folios, route_charge, statement


class WindowInput(serializers.Serializer):
    folio = serializers.UUIDField()
    request_id = serializers.UUIDField()
    kind = serializers.ChoiceField(choices=("guest", "company"))
    name = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    evidence = serializers.CharField(max_length=250, required=False, allow_blank=True, default="")


class AllocationInput(serializers.Serializer):
    window = serializers.UUIDField()
    amount = serializers.DecimalField(max_digits=15, decimal_places=2, min_value=Decimal(".01"))


class RouteInput(serializers.Serializer):
    folio = serializers.UUIDField()
    request_id = serializers.UUIDField()
    target = serializers.UUIDField()
    target_kind = serializers.ChoiceField(choices=("night", "pos"))
    allocations = AllocationInput(many=True, allow_empty=False, max_length=20)
    evidence = serializers.CharField(min_length=12, max_length=250)


class FolioWindows(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        folio = request.query_params.get("folio")
        if folio:
            folio_id = serializers.UUIDField().run_validation(folio)
            data = statement(request.user, folio_id)
        else:
            data = list_folios(request.user)
        response = Response(data)
        response["Cache-Control"] = "no-store"
        return response

    def post(self, request):
        action = request.data.get("action")
        if action == "create_window":
            serializer = WindowInput(data=request.data)
            operation = create_window
        elif action == "route_charge":
            serializer = RouteInput(data=request.data)
            operation = route_charge
        else:
            raise ValidationError("Choose create_window or route_charge.")
        serializer.is_valid(raise_exception=True)
        row, created = operation(request.user, serializer.validated_data)
        response = Response({"id": str(row.pk), "created": created}, status=201 if created else 200)
        response["Cache-Control"] = "no-store"
        return response
