# AXIS role dashboard and navigation acceptance

This refinement preserves the existing ERP workflows, backend authorization and industry boundaries. No new operational approval, stock-posting or accounting logic.

## Practical role review (all 28 configured role templates)
| Work area | First landing / first daily task |
| --- | --- |
| System Administrator | Administration overview; user access, security and audit |
| HR Manager | People & departments; register employee |
| Payroll Officer | Workforce overview; open monthly payroll register (employee profiles are read-only without change permission) |
| Department Supervisor | Department dashboard; new requisition, signed pickups, record waste |
| Department Head | Department dashboard; review requests |
| Cost Controller | Dashboard; control, SOH, expiry, losses, stocktake, catalogue and reports |
| Store Keeper | Stores dashboard; dispatch, stock availability, shortages, returns; legacy unposted receipts only |
| Procurement Manager | Dashboard; sourcing and LPO workbench |
| Financial Manager | Dashboard; decisions, invoices, payroll and closing |
| Accounts Payable Clerk | Supplier invoice/payment workbench; match and prepare, not final release |
| General Manager | Management dashboard; final approvals |
| Receiving Clerk | Receiving dashboard; blind inspection/GRN (accepted goods auto-post as before) |
| Receptionist, Reservations Agent | Reservations desk |
| Front Office Manager | Front Office Dashboard |
| Bartender, Waiter, Cashier, Bar Supervisor | Existing role-specific restaurant/bar POS; supervisors can access existing table management |
| Chef | Existing kitchen display: verify signed-in password, then assigned outlet KOT workflow |
| F&B Manager | Existing POS Management screen: tables, memberships, restaurant bookings |
| Housekeeper, Housekeeping Supervisor | Existing cleaning assignments / housekeeping |
| Engineering, Laundry, Minibar, Banquet & Events, Recreation Supervisors | Existing assigned departmental centre |

Retail cashier still lands directly on POS; General Manager, Financial Manager and Cost Controller land on retail performance. No hotel-only menu is exposed in a retail workspace.

## UX changes
The role's authorized landing is placed first, once, under Start here; search only permitted labels/routes, supports multiple words and clears at account/property/module switch. Busy users see direct tasks and work queues above analytics. Dashboard actions use the existing route access check. Finance/configuration and kitchen/retail transaction permissions remain enforced independently by the API. No new automatic purchasing, GRN approval or EFRIS action.

Chef and F&B screens existed in source but previously lacked route registration and sidebar entries. Restore them only for the existing authorized groups with matching hospitality module and named existing model permissions. Chef retains existing password verification; each screen remounts on scope/session change. Outlet assignments and role checks remain server-side. Existing Chef users need actual active outlet assignment in IT configuration. Do not reset role permissions.

## Verification
Node role-navigation/access/deep-link and workspace scope tests; synthetic browser for all 28 roles on desktop/mobile; genuine authenticated disposable browser Chef sees only assigned KOT and advances New → Seen → Processing → Ready, F&B Manager sees only assigned outlet and table, Cost Controller sees permitted home/search. Existing procurement, inventory, finance, visual and gateway checks remain. No live data or hardware claim. All visual screenshots use synthetic data.
