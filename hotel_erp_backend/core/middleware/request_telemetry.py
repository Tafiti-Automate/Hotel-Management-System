"""Privacy-minimal API request telemetry; external log retention is required."""
import json
import logging
from time import perf_counter

from django.conf import settings

logger = logging.getLogger("axis.request_metrics")


class RequestTelemetryMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not settings.AXIS_REQUEST_TELEMETRY or not request.path.startswith("/api/v1/"):
            return self.get_response(request)
        started = perf_counter()
        response = self.get_response(request)
        elapsed = round((perf_counter() - started) * 1000, 2)
        match = getattr(request, "resolver_match", None)
        # Resolver names are static; never log the URL, query, IP, user or payload.
        route = (getattr(match, "view_name", None) or "unresolved")
        method = request.method if request.method in ("GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE") else "OTHER"
        status = response.status_code
        level = logging.ERROR if status >= 500 else logging.WARNING if elapsed >= settings.AXIS_SLOW_REQUEST_MS else logging.INFO
        event = {
            "event": "axis.api.request",
            "route": route, "method": method, "status": status,
            "duration_ms": elapsed, "slow": elapsed >= settings.AXIS_SLOW_REQUEST_MS,
        }
        # Telemetry is observational, not part of the financial transaction.
        try:
            logger.log(level, json.dumps(event, separators=(",", ":")))
        except Exception:
            pass
        return response
