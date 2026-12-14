# Phase 13B — financial and inventory integrity

The native POS cash settlement service already serializes competing requests with property, check, fiscal-period and inventory locks, and atomically creates the receipt, cash flow, stock movement and draft journal. The GL service already locks the property and journal and enforces independent approval. This increment adds evidence-oriented regression coverage rather than changing those controls.

Four scenarios:
- simultaneous identical cash settlement: one new receipt and one idempotent response;
- two checks competing for the last ingredient: one succeeds and one is rejected;
- simulated failure at stock-ledger write after earlier transaction writes: no receipt, cash flow, journal or stock change survives, and retry succeeds;
- simultaneous posting of the same independently approved journal: only one post succeeds, preserving ledger lines.

Reconciliation asserts exact UGX amounts, balanced debits/credits, one receipt, one cash flow, one stock movement, and zero remaining stock. Tests are synthetic; no production data or migrations. Three race scenarios require a row-locking database (PostgreSQL); the failure/rollback scenario can also run on SQLite. Run from hotel_erp_backend with existing test settings: pytest -q tests/test_financial_transaction_integrity.py. CI and PostgreSQL execution are still required. Electronic payment callbacks, mixed tender, concurrent refund and transfers remain separate release gates.
