import json
from unittest.mock import patch
from types import SimpleNamespace

from django.http import HttpResponse
from django.test import RequestFactory, override_settings

from core.middleware.request_telemetry import RequestTelemetryMiddleware


@override_settings(AXIS_REQUEST_TELEMETRY=True, AXIS_SLOW_REQUEST_MS=1000)
def test_metrics_use_route_names_not_sensitive_urls():
    req = RequestFactory().post("/api/v1/private-guest-id/?token=private-token",
                                {"secret": "private-body"})
    req.resolver_match = SimpleNamespace(view_name="guest-detail")
    with patch("core.middleware.request_telemetry.logger.log") as log, \
            patch("core.middleware.request_telemetry.perf_counter", side_effect=[1, 2.5]):
        response = RequestTelemetryMiddleware(lambda r: HttpResponse(status=503))(req)
    assert response.status_code == 503
    level, raw = log.call_args.args
    event = json.loads(raw)
    assert level == 40
    assert event == {"event":"axis.api.request","route":"guest-detail","method":"POST",
                     "status":503,"duration_ms":1500.0,"slow":True}
    assert "private" not in raw


@override_settings(AXIS_REQUEST_TELEMETRY=True, AXIS_SLOW_REQUEST_MS=1000)
def test_slow_success_is_warning_and_logging_failure_is_nonfatal():
    req = RequestFactory().get("/api/v1/items/")
    with patch("core.middleware.request_telemetry.logger.log", side_effect=OSError("log unavailable")) as log, \
            patch("core.middleware.request_telemetry.perf_counter", side_effect=[1, 2.1]):
        response = RequestTelemetryMiddleware(lambda r: HttpResponse("ok"))(req)
    assert response.status_code == 200
    assert log.call_args.args[0] == 30


@override_settings(AXIS_REQUEST_TELEMETRY=False)
def test_disabled_telemetry_does_not_log():
    with patch("core.middleware.request_telemetry.logger.log") as log:
        assert RequestTelemetryMiddleware(lambda r: HttpResponse())(RequestFactory().get("/api/v1/health/")).status_code == 200
    log.assert_not_called()
