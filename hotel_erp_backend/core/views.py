from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.views.decorators.http import require_safe
from time import perf_counter


def database_probe():
    started = perf_counter()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            ok = cursor.fetchone() == (1,)
    except DatabaseError:
        ok = False
    return {"status": "available" if ok else "unavailable",
            "latency_ms": round((perf_counter() - started) * 1000, 1) if ok else None}


@require_safe
def health_check(request):
    response = JsonResponse({"status": "ok", "service": "hotel-management-system-backend"})
    response["Cache-Control"] = "no-store"
    return response


@require_safe
def readiness_check(request):
    # Minimal public readiness contract, no infrastructure details or errors.
    ready = database_probe()["status"] == "available"
    response = JsonResponse({"status": "ready" if ready else "not_ready"}, status=200 if ready else 503)
    response["Cache-Control"] = "no-store"
    return response
