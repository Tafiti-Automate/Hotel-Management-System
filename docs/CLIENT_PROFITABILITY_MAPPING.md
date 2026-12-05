# Client profitability statement — mapping and acceptance

Source: client-provided **Profit or Loss Format.xls**, visible sheet **Format**, header rows 2–7 and summary rows 8–57. The workbook has 36 sheets; the visible Format sheet provides the report layout, not an approved production trial balance. The extracted source formulas include SUM of rows 16–23 for gross operating revenue and SUM of rows 26–30 for total department profit. Remaining calculations in this first implementation are explicit provisional accounting policies.

## Layout
Six MTD columns (Actual, %, Budget, %, LY Actual, %), description, six YTD columns with the same ordering. Rows retain the source spelling and numbering. Detailed departmental schedules (rows 59 onward) are separate future work.

## Configuration
HOTEL_PROFITABILITY_MAPPING is a JSON object keyed by property UUID. Example structure (illustrative codes only):
```json
{"PROPERTY_UUID":{"approved":true,"accounts":{"ROOM_REVENUE":{"row":16,"department":26},"FOOD_REVENUE":{"row":17,"department":27},"FOOD_COST":{"row":27},"ADMIN_EXPENSE":{"row":33}}}}
```
All posted P&L accounts must be explicitly mapped. Revenue groups 16–23 need a department 26–30; normal group pairs are validated. Finance must decide which department receives gift-shop and administration revenue, because the source summary does not have separate profit rows for them. Department expenses map to 26–30; undistributed expenses 33–36, taxes/insurance 42, directors fees 45, other expenses 49–54. Exchange gains, interest income and insurance claims can be mapped as negative expenses in rows 50, 51, 54. Never map a balance-sheet account. No actual client GL codes or budgets are assumed.

Actual and LY figures are provisional posted-only values, subject to verified opening history and reconciliation; no posted journals, invalid mapping or incomplete opening history result in unavailable values. Missing budgets and room metrics are null, not zeros. Calendar-year YTD and percentages against gross operating revenue require client approval. The original workbook's percentage calculations and full detailed schedules are not certified equivalent.

## Release gates
Finance verifies mapping against a signed trial balance, verifies departmental allocation and calendar year, imports approved monthly budgets (not procurement spending caps), verifies prior-year completeness, validates room inventory and occupancy/ARR/FX/RevPAR, implements detailed rows and checks workbook formula/print parity. No changes to journal posting or production configuration in this phase.

## Phase 5.2: Rooms and F&B schedules and budgets
Source Format rows 59–125 and 127–195, original labels transcribed from the legacy workbook. Set `detail_row` on each existing summary account rule for departmental revenue/expenses, e.g. room revenue row 16/department 26/detail_row 61, food revenue row 17/department 27/detail_row 129, food COGS row 27/detail_row 139. Summary and detail must reconcile; missing or invalid detail mappings for nonzero accounts make that department/period unavailable, not zero. Other departments (row 197 onward) remain pending. Detailed subtotals are provisional and require client verification; departmental percentages use departmental revenue. Do not assign gift-shop activity to an unrelated detailed line merely to force parity.

Financial Reports > Monthly Profitability Budgets: select month in From, load template, enter a signed natural balance for every mapped account (explicit zeros), submit evidence. General Manager independently approves or rejects. Budgets are immutable through this workflow; rejected budgets may be replaced, approved revisions are not yet supported. Each snapshot includes current mapping and account kinds. The report uses approved budgets only, with every month present and identical current mapping. Partial months have no budget comparison until an approved phasing policy exists. No production budgets assumed or imported; no GL or procurement effects.
