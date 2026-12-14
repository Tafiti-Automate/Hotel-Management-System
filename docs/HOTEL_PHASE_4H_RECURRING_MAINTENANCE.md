# Phase 4H — increment 1: recurring preventive maintenance

- Front Office Manager can specify a 1–365 day interval for normal/urgent preventive work; zero preserves existing one-off behavior.
- Independent GM repair verification creates one next work order in the same property, linked to its predecessor by a unique relationship. Next date is the later of the original due date or local verification date, plus the interval. No cron process is required; overdue unverified orders do not silently create more tasks.
- New work starts unassigned with zero cost. Cancellation of a non-critical unstarted successor stops the chain. Critical defects remain a separate corrective workflow and keep their existing room safety gates.
- Existing work orders default to non-recurring. No finance posting, stock movement, role escalation or production data reset is performed.
- Acceptance: create, assign, complete, independently verify, confirm one successor, reject duplicate verification and cross-property access, cancel successor; verify live dates, role UI, and audit history.
- Remaining Phase 4H and 6 work: minibar replenishment, linen inventory and costing, banquet settlement, recreation billing/membership, policy-approved lost property disposal, dedicated role matrix, transaction-level bank reconciliation and further finance closeout. Client policy and verified source mappings are required before enabling new posting flows.
