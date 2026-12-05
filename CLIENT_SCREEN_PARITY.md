# Client screen parity — 2026-12-05

Source: screens.zip, photographs dated 2026-12-01. 25 photos including two duplicate views. Status is code implementation, not client acceptance. Glare and missing entries mean exact vendor behavior is not always visible. Profit or Loss Format.xls is the separate financial reporting reference.

| Photo time | Visible reference | Tafiti status / gap |
|---|---|---|
| 10.51.11 | Selling Interface, P.O.S Membership, P.O.S Tables, P.O.S Reservations, Detailed P.O.S Sales, Points of Sale Management, Kitchen Display System; Stores And Inventory; Events And Banqueting | Workspaces exist; full events/deposit flow pending |
| 10.52.51 | Password keypad, Ready Orders | Role login and KDS; dedicated keypad pending |
| 10.53.51 | Available table grid | Table grid; split-table occupancy reconciliation pending |
| 10.55.27 | Menu items and prices | Published menu search and touch-friendly item selection |
| 10.57.34 | Membership register | Membership exists; package/loyalty settlement pending |
| 10.59.31 | Tutorials 1–5: POS module, points of sale, menu items, users/passwords, footer notes on bills/receipts | Outlet/recipe/role controls; configured footer snapshots implemented |
| 10.59.49 | Tutorials 6–11: placing orders, KOT notes, print bills, splitting bill, cash, electronic payments | Ordering/notes/print/split; cash gated, electronic evidence only |
| 11.00.10 | Tutorials 12–17: post POS bills to rooms, merge bills, room service, extra charge, add items, POS discount | Room charge gated, draft merge/add/discount; room service operational workflow and extra charge controlled pilot; checkout/payment allocations pending |
| 11.00.34 | Tutorials 18–23: KDS, KOT progress, KOT summary report, delete order items, returns/reversed sale, cashier handover report | KDS/progress; pre-preparation cancellation implemented, full cash reversal controlled pilot; partial/stock recovery and complete handover pending |
| 11.00.53 | Tutorials 24–29: POS printers, close day, clear pending order, menu costing, POS reservations, reservation deposit | Browser printing/draft cancel/costing/reservations partial; browser print profiles and KOT copies implemented; physical routing pending; native outlet Close Day pilot; cash deposit and posted receivable allocation pilot |
| 11.01.29 | Tutorials 36–41: preset KOT notes, loyalty payment member, tables, auto menu pricing, order notes, credit sales | Notes/tables/credit pilot; configured KOT presets implemented; loyalty and auto pricing parity pending |
| 11.02.35 | POS Tables register | Table administration |
| 11.04.41 / 11.05.32 | POS Reservations, Deposit, reservation entry | Reservation register; cash deposit collection and receivable allocation pilot |
| 11.07.15 / 11.07.37 | Detailed POS Sales, View Order Details, Cashiers Report, order/bill/receipt filter | Combined P.O.S Sales report with Order/Bill (check reference)/cash Receipt views, date/POS/cashier/customer/table/status filters, detail drill-down, receipt copy and cashier till report. Electronic and external sales excluded; independent bill numbering and exact vendor presentation pending |
| 11.08.45 / 11.09.16 | POS Management, menu items/categories/price/currency | Dedicated Cost Controller Points of Sale Management; outlet/search/category/status register, category/description/hide, audited price updates and WAC-based pricing preview; canonical recipe creation/publish retained; currency UGX, no automatic bulk repricing |
| 11.12.23 | Kitchen Display System, chef password | Role-based chef access; reauthentication lifecycle review pending |
| 11.19.00 | Current Order, KOT, BILL, TABS, SETTLE, OPTIONS | Consolidated responsive selling layout; TABS opens order register and tables, KOT/BILL/SETTLE/OPTIONS connected to existing flows; vendor-specific TABS behavior not verified |
| 11.19.57 | Settle Payment: Cash, Credit Sale, Electronic, Charge to Room, Charge to Event, House Use, Meal Plan, Complimentary; Number of Pax | Seven gated posting pilots, electronic evidence; pax captured; modal parity pending |
| 11.21.07 | Options: Order List, Delivery, Extra Charge, View KOT Progress, Posting Date, Returns, Close Day, Deposits, Discounts, Room Service, Split/Transfer, Delete Item(s), Sales Report, KOT Report, Footer Notes, Memberships | Extra Charge pilot implemented; other remaining features partial; use these labels to guide acceptance |
| 11.22.03 | KOT progress: New, Seen, Processing, Ready; refresh/view details | KDS progression; presentation parity review pending |

Tafiti design choices: property/outlet isolation, independent finance approval, explicit tax policy, stale-bill checks, idempotency, immutable evidence, gated pilots and independent chef acknowledgement. Not confirmed vendor features. Client approval required for actual policy. Final integration: back$front.

## Touch-first POS design update
User reference dated 2026-12-05: ivory/sage menu workspace, gold active navigation, compact product cards and a sticky current-order summary. Shared BarPosWorkspace for Bartender, Waiter, Cashier and Bar Supervisor; existing permission guards remain. Dynamic category pills and price-snapshot one-tap additions, custom quantity and KOT notes preserved. New line additions remain protected; pending request references reused for identical retries, and refresh reconciles the current order. Existing order quantity modification remains subject to supervisor workflow; no new permissions or backend mutations introduced. Print Bill opens server-validated bill review. Actual browser visual verification pending. Reference branding and sample data not copied.
