# Retail till closing and reconciliation

The supermarket POS now separates the trading deadline from physical cash
custody. It does not generate a count from expected cash, create an adjustment
journal, clear a shortage, change inventory, or advance a hotel business day.

## Configuration and normal close
- An assigned General Manager opens **Sales dashboard → Till closing &
  reconciliation → Outlet trading hours**, selects the outlet, enables hours and
  sets its opening and closing times (Kampala local time). Example: 08:00–22:00.
  These are examples, not a live tenant configuration. No new schedules are
  activated by migration. An enabled window must be within one calendar day;
  disable it for the existing midnight business-date cutoff.
- A newly opened till snapshots its cutoff; a schedule change does not silently
  extend or shorten an existing cash session. Close/reopen after a real count to
  use an updated schedule. Historical open tills without a deadline retain the
  original midnight cutoff.
- Thirty minutes before cutoff, the POS shows a closing reminder. At cutoff, it
  shows **Awaiting reconciliation**; both browser and server reject new cash
  sales. An already recorded request remains recoverable by its original key.
  The till remains open for actual custody: clear/finish unsaved baskets before
  cutoff, investigate any pending checkout, and complete or resolve returns.
- The cashier counts and confirms the physical money. The expected amount is
  opening float plus recorded gross cash receipts less paid refunds. The system
  stores the actual count, exact difference, actor and timestamp. A nonzero
  variance requires independent manager review before another till can be opened.
- General Manager or Financial Manager can close another employee's overdue
  till after actual cash is counted and investigative/custody evidence entered.
  A separate eligible reviewer must review any variance if the manager counted
  the cash. Review acknowledges evidence and follow-up; it does not post or
  erase the difference. Recent closures and audit events preserve the record.
- New returns and approvals stop at the deadline; previously approved same-day
  payout remains possible only in the original open till. If an approved return
  remains overdue and no cash was paid, an independent General Manager can
  cancel it in Retail returns with explicit unpaid confirmation and reason.
  Never cancel when cash payment is uncertain; investigate with Finance.
- Hotel cashier sessions and hotel night audit retain their own workflows.

## Release and unattended alerts
1. Back up/test the tenant database, deploy the new backend and frontend together,
   run `python manage.py migrate` (sales migration 0009), verify readiness.
2. Verify the real outlet hours with the client; configure them in the dashboard
   and perform a synthetic closing rehearsal before using real cash.
3. Signed-in notification inboxes produce deduplicated alerts (minute-throttled).
   For alerts when nobody is signed in, schedule a Northflank job every five
   minutes inside **each enabled retail tenant's backend**, with the same
   environment/database/secrets as that worker:
   `python manage.py sync_retail_till_notifications`.
   Do not run this on a shared gateway or against another tenant's database.
   This job never closes or posts a till. Server-side cutoff enforcement is
   immediate regardless of whether the scheduled reminder job is running.
4. Test a late sale refusal, stale till closure, actual shortage review, receipt
   lookup, a pending refund, and independent role/property scope. External cash
   counting and reconciliation remain a staff responsibility.
