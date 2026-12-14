# Phase 13 — transaction integrity (increment 1)

Existing reservation allocation, POS order entry and cash settlement use property-level locks and atomic transactions. Do not weaken those locks to increase throughput before measuring contention and proving invariants.

This increment makes normalized kitchen notes part of POS order-line retry identity: a repeated reference with the same recipe, quantity and note reuses the original line; a changed note is rejected instead of silently ignored. This does not change stock, payments or ledger posting logic.

Added three simultaneous API regression scenarios using separate threads, database connections and a barrier: competing room reservations, identical POS retry and conflicting POS retry. These use committed synthetic fixtures and require SELECT FOR UPDATE. SQLite skips these cases; use PostgreSQL with a disposable test database. A fourth sequential test checks note normalization and rejection and can run on SQLite.

Run with the repository's existing pytest/Django settings against a PostgreSQL test database:
```
pytest -q tests/test_transaction_concurrency.py
```
Run from hotel_erp_backend and configure the test settings/database as required by the project. Never point test settings at client production data. No load or test execution is asserted by this commit.

Remaining release gates: concurrent cash and electronic settlement with receipt/journal reconciliation; competition for final stock with nonnegative balance and stock-ledger checks; concurrent financial posting; duplicate provider callbacks; cross-property isolation under load; interrupted response recovery; PostgreSQL CI execution and staging validation. No migration or role changes in this increment.
