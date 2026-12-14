import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import unittest
from unittest.mock import patch
from urllib.request import build_opener

from axis_load import NoRedirect, ROUTES, percentile, request, run, summarize, validate_target


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        status = 200
        body = {"results": [{"id": 1}]}
        if self.headers.get("Authorization") != "Token synthetic":
            status = 401
        elif self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/api/v1/items/")
            self.end_headers()
            return
        elif self.path == ROUTES["identity"]:
            body = {"id": "synthetic-user"}
        elif self.path == "/bad":
            body = {"unexpected": True}
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())


class BenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.origin = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def test_target_guard(self):
        self.assertEqual(validate_target(self.origin, False, None), self.origin)
        for value in ("https://example.com", "http://user:pass@localhost", "http://localhost/api"):
            with self.assertRaises(ValueError):
                validate_target(value, False, None)
        self.assertEqual(validate_target("https://stage.example", True, "https://stage.example/"),
                         "https://stage.example")

    def test_read_and_auth(self):
        opener = build_opener(NoRedirect())
        self.assertEqual(request(opener, self.origin, ROUTES["items"], "synthetic", 2)[0], "200")
        self.assertEqual(request(opener, self.origin, ROUTES["identity"], "synthetic", 2)[0], "200")
        self.assertEqual(request(opener, self.origin, ROUTES["items"], "bad", 2)[0], "401")

    def test_redirect_and_invalid_shape(self):
        opener = build_opener(NoRedirect())
        self.assertEqual(request(opener, self.origin, "/redirect", "synthetic", 2)[0], "302")
        self.assertEqual(request(opener, self.origin, "/bad", "synthetic", 2)[0], "invalid-shape")

    def test_metrics(self):
        self.assertEqual(percentile([1, 2, 3, 100], .95), 100)
        report = summarize([("200", 20), ("503", 5)])
        self.assertEqual(report["error_percent"], 50)
        self.assertEqual(report["p95_ms"], 20)
        self.assertIsNone(summarize([])["p95_ms"])

    def test_circuit_breaker_and_thresholds(self):
        with patch("axis_load.request", return_value=("401", 1)):
            report = run(self.origin, ["synthetic"], 1, 10, .5, 2, ["items"], 750, 1)
        self.assertFalse(report["passed"])
        self.assertEqual(report["overall"]["requests"], 1)
        self.assertIn("circuit breaker: 401", report["failures"])
        with patch("axis_load.request", return_value=("200", 1000)):
            report = run(self.origin, ["synthetic"], 1, .05, .1, 2, ["items"], 750, 1)
        self.assertFalse(report["passed"])
        self.assertIn("items: p95 above 750 ms", report["failures"])


if __name__ == "__main__":
    unittest.main()
