#!/usr/bin/env python3
"""Bounded, read-only staging benchmark. No external Python dependencies."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

ROUTES = {
    "identity": "/api/v1/auth/me/",
    "items": "/api/v1/items/?page=1&page_size=50",
    "balances": "/api/v1/inventory-balances/?page=1&page_size=50",
    "vendors": "/api/v1/vendors/?page=1&page_size=50",
    "orders": "/api/v1/purchase-orders/?page=1&page_size=50",
    "requisitions": "/api/v1/requisitions/?page=1&page_size=50",
}
MAX_BODY = 4 * 1024 * 1024


def origin(value):
    p = urlsplit(value)
    if (p.scheme not in ("http", "https") or not p.hostname or
            p.username or p.password or p.path not in ("", "/") or
            p.query or p.fragment):
        raise ValueError("Use a bare HTTP(S) origin without credentials or path.")
    # Access port to validate it.
    p.port
    return f"{p.scheme}://{p.netloc}"


def validate_target(value, allow_remote, staging):
    target = origin(value)
    p = urlsplit(target)
    if p.hostname in ("localhost", "127.0.0.1", "::1"):
        return target
    if not allow_remote or p.scheme != "https" or not staging or origin(staging) != target:
        raise ValueError("Remote runs require HTTPS, --allow-remote-staging and an exact AXIS_LOAD_STAGING_ORIGIN match.")
    return target


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request(opener, target, path, token, timeout):
    started = time.perf_counter()
    status = "transport"
    try:
        req = Request(target + path, headers={
            "Accept": "application/json", "Authorization": "Token " + token,
            "Cache-Control": "no-cache", "User-Agent": "TafitiAxis-StagingBenchmark/1",
        }, method="GET")
        with opener.open(req, timeout=timeout) as response:
            status = str(response.status)
            body = response.read(MAX_BODY + 1)
            if len(body) > MAX_BODY:
                status = "oversize"
            elif not response.headers.get("Content-Type", "").lower().startswith("application/json"):
                status = "invalid-content"
            else:
                payload = json.loads(body)
                if path == ROUTES["identity"]:
                    if not isinstance(payload, dict) or not (payload.get("id") or payload.get("user_id")):
                        status = "invalid-shape"
                elif not (isinstance(payload, list) or
                          isinstance(payload, dict) and isinstance(payload.get("results"), list)):
                    status = "invalid-shape"
    except HTTPError as error:
        status = str(error.code)
        error.close()
    except (URLError, TimeoutError, OSError):
        status = "transport"
    except (ValueError, UnicodeError):
        status = "invalid-json"
    return status, (time.perf_counter() - started) * 1000


def percentile(values, q):
    if not values:
        return None
    return round(sorted(values)[max(0, math.ceil(q * len(values)) - 1)], 2)


def summarize(samples):
    success = [ms for status, ms in samples if status == "200"]
    return {
        "requests": len(samples), "success": len(success),
        "errors": len(samples) - len(success),
        "error_percent": round(100 * (len(samples) - len(success)) / len(samples), 3) if samples else None,
        "p50_ms": percentile(success, .5), "p95_ms": percentile(success, .95),
        "p99_ms": percentile(success, .99), "statuses": dict(Counter(s for s, _ in samples)),
    }


def run(target, tokens, users, seconds, pause, timeout, routes, p95_limit, error_limit):
    stop = threading.Event()
    lock = threading.Lock()
    samples = defaultdict(list)
    failure_streak = 0
    stop_reason = None
    started = time.monotonic()
    deadline = started + seconds

    def worker(index):
        nonlocal failure_streak, stop_reason
        opener = build_opener(NoRedirect())
        token = tokens[index % len(tokens)]
        # Spread starts over the first second to avoid a synchronized burst.
        if stop.wait(min(index / users, .99)):
            return
        i = index
        while not stop.is_set() and time.monotonic() < deadline:
            label = routes[i % len(routes)]
            status, ms = request(opener, target, ROUTES[label], token, timeout)
            with lock:
                samples[label].append((status, ms))
                failure_streak = 0 if status == "200" else failure_streak + 1
                if status in ("401", "403", "429") or failure_streak >= 5:
                    if stop_reason is None:
                        stop_reason = f"circuit breaker: {status}"
                    stop.set()
            i += 1
            stop.wait(pause)

    with ThreadPoolExecutor(max_workers=users) as pool:
        list(pool.map(worker, range(users)))
    elapsed = time.monotonic() - started
    overall = summarize([sample for rows in samples.values() for sample in rows])
    endpoints = {label: summarize(samples[label]) for label in routes}
    failures = []
    if stop_reason:
        failures.append(stop_reason)
    for label, result in [("overall", overall), *endpoints.items()]:
        if not result["requests"] or result["p95_ms"] is None:
            failures.append(f"{label}: no successful samples")
        elif result["p95_ms"] > p95_limit:
            failures.append(f"{label}: p95 above {p95_limit} ms")
        if result["error_percent"] is not None and result["error_percent"] > error_limit:
            failures.append(f"{label}: error rate above {error_limit}%")
    return {
        "passed": not failures, "failures": failures, "users": users,
        "distinct_credentials": len(set(tokens)), "duration_seconds": round(elapsed, 2),
        "requests_per_second": round(overall["requests"] / elapsed, 2),
        "thresholds": {"p95_ms": p95_limit, "error_percent": error_limit},
        "overall": overall, "endpoints": endpoints,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--allow-remote-staging", action="store_true")
    parser.add_argument("--allow-shared-token", action="store_true")
    parser.add_argument("--users", type=int, choices=(1, 5, 10, 50, 100, 250, 500), default=1)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--pause", type=float, default=1.0)
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--p95-ms", type=float, default=750)
    parser.add_argument("--error-percent", type=float, default=1)
    parser.add_argument("--routes", nargs="+", choices=tuple(ROUTES), default=list(ROUTES))
    args = parser.parse_args()
    try:
        target = validate_target(args.origin, args.allow_remote_staging, os.getenv("AXIS_LOAD_STAGING_ORIGIN"))
        tokens = list(dict.fromkeys(os.getenv("AXIS_LOAD_TOKENS", "").split()))
        if not tokens or (len(tokens) < args.users and not args.allow_shared_token):
            raise ValueError("Supply one dedicated test token per worker via AXIS_LOAD_TOKENS, or explicitly opt into shared-token mode.")
        if not (10 <= args.seconds <= 600 and .5 <= args.pause <= 60 and 1 <= args.timeout <= 30
                and 0 < args.p95_ms <= 30000 and 0 <= args.error_percent <= 100):
            raise ValueError("Invalid duration, pacing, timeout or thresholds.")
    except ValueError as exc:
        parser.error(str(exc))
    report = run(target, tokens[:args.users], args.users, args.seconds, args.pause, args.timeout,
                 list(dict.fromkeys(args.routes)), args.p95_ms, args.error_percent)
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
