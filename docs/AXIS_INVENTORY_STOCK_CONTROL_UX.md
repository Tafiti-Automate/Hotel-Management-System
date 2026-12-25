# AXIS Inventory and Stock Control UX
This is a refinement of existing workflows, not a parallel inventory system. Keep client-approved controls and transaction boundaries intact.

| Role | What to do |
| --- | --- |
| Receiving Clerk | Count and inspect supplier deliveries blindly; save/lock. Only accepted quantities automatically post to SOH. No second posting. |
| Store Keeper | View only assigned store balances/batches, requisitions, transfer custody, signed handovers and department returns. Legacy unposted GRN verification remains available. |
| Department/Outlet Supervisor | Request stock, sign when physically received, record usage/waste as assigned. No commercial stocktake evidence. |
| Cost Controller | Review stock visibility/reconciliation, permitted expiry/batches, submitted waste/consumption and physical stocktake evidence. Record blind counts; only book an independently approved count after all evidence and fiscal/batch checks. |
| Financial Manager | Independently review submitted stock counts and variances; never approve own count. Month-end booking remains controlled by Cost Control. |

SOH uses recorded quantities per article/store and unit: physical, reserved, quarantined, available. Missing values are unknown, not zero; no summing unlike quantities. Outstanding stock issues and inter-store transfers remain distinct from signed pickup/receipt and posted departmental consumption. Posted stock is not reversed by merely reviewing or flagging waste. Supplier acknowledgement/credit documentation is not proof of cash settlement.

Regular stock counts require explicit physical zero or counted quantity for each article plus saved changes before submission; blind entry must never expose theoretical stock or values. Submitted counts lock pending Finance approval; posting/variance corrections remain server-controlled. Month-end reconciliation is not automatic certification of GL or COGS.

## Role grant
Fresh role setup includes only `inventory.view_inventorybatch` for Cost Controller. Existing tenants with older role permissions need the same narrow read-only grant in the authorized tenant after backup/deployment:
```sh
python manage.py shell -c "from django.contrib.auth.models import Group, Permission; Group.objects.get(name='Cost Controller').permissions.add(Permission.objects.get(content_type__app_label='inventory', codename='view_inventorybatch'))"
```
Do not reset all roles. Backend register scope restricts Cost Controller to authorized property/active workspace and Store Keeper to assigned stores. No batch create/update/post grant introduced. Verify after sign-in, including branch isolation.

## Acceptance
- Real browser synthetic store: physical 20, reserved 4, quarantined 2, available 14; expired/expiring batch evidence shown in base units; Store Keeper cannot reach stocktake entry.
- Cost Controller blind count of synthetic article: blank blocked, unsaved explicit zero blocked, saved zero accepted, submit only to independent Finance queue. Stock remains unchanged without independently approved booking.
- Scope/role, stock valuation, movement presentation, expiry and stocktake tests; full backend, PostgreSQL, frontend, gateway, visual and authenticated browser checks. No EFRIS or live production data touched. Physical hardware/live operational and Finance acceptance remain separate.
