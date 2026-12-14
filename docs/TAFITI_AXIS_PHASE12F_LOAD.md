# Phase 12F — bounded staging load benchmark

## Scope and safeguards
This is a closed-loop HTTP read benchmark, not proof of concurrent sale or accounting correctness.
It uses six existing endpoints: identity, items, balances, vendors, purchase orders and requisitions.
It never invokes write endpoints, but authentication middleware can update session metadata and logs.
Only use a disposable local or dedicated staging deployment with synthetic users and data.
Remote access requires an explicitly configured HTTPS staging origin and opt-in; this is a guard against mistakes, not an automatic detector of production.
Never aim it at the active hotel client. A trusted operator must confirm environment isolation.
Tokens are read from the environment, never printed or written to reports; use dedicated accounts with read permissions for the selected endpoints, revoke them after testing.
Redirects are rejected and responses bounded. The circuit breaker stops new requests on 401/403/429 or five consecutive failures; in-flight requests may still finish.

## Run
From the repository root (Python 3.10+):
```bash
python -m unittest discover -s tools/load -p 'test_*.py'
# Set AXIS_LOAD_TOKENS securely in your shell/secret manager (whitespace-separated).
# Start with one account and a local staging server:
python tools/load/axis_load.py --origin http://127.0.0.1:8000 --users 1 --seconds 60
# Remote: set AXIS_LOAD_STAGING_ORIGIN to the exact dedicated HTTPS staging origin.
python tools/load/axis_load.py --origin "$AXIS_LOAD_STAGING_ORIGIN" --allow-remote-staging --users 5 --seconds 120
```
Capture stdout in a report file if desired. Exit 1 indicates failed thresholds; exit 2 invalid configuration. Use --routes to select only endpoints authorized for the fixture role. Shared-token mode requires an explicit flag and is not evidence of independent concurrent employee sessions.

## Progression
1. Smoke 1, then 5 and 10 users.
2. Increase to 50, 100, 250 and 500 users in separate runs only if previous gates pass and staging infrastructure has headroom.
3. Repeat with verified synthetic datasets (target 100k inventory records and 1m historical transactions). These volumes are proposed, not seeded by this script.
4. Default gates: successful-response p95 <= 750ms and error rate <= 1%, globally and per endpoint; any circuit breaker fails the run. Record request counts, p50/p95/p99, errors, throughput, actual elapsed time, and distinct credentials. Small samples are smoke evidence only.
5. Record database CPU, connections, slow queries, memory, app CPU and browser metrics separately. Socket timeouts are not a strict total run deadline; allow for in-flight requests. Closed-loop throughput is not a fixed arrival-rate benchmark.
6. Separate transaction integrity phase: isolated POS sale/void/refund, check-in/out, GRN/stock issue, ledger postings; verify idempotency, balanced journals, no oversell, no cross-property leakage, and reconcile records after concurrency. No live writes or fault injection.

## Evidence
No real staging load run, dataset capacity, concurrency limit or production certification is claimed by this change.
