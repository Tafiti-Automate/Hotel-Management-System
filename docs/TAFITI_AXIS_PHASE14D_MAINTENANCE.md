# Phase 14D — scheduled maintenance foundation

The payment exception scanner is shared by the existing administrator action and a new backend management command. The scheduler writes one durable execution record per five-minute slot, including sanitized outcome and timestamps. The incident register exposes the latest 20 scheduled records, last success, and failed/overdue state. A failed run creates one deduplicated active scheduled-job incident where the database is available. An interrupted process may leave a running record; it becomes overdue after ten minutes. No financial operation, provider request, refund or payment replay is performed. Manual scans are not counted as scheduled success.

## Deployment
Apply accounts.0008_system_job_run after staging checks. Create or designate a dedicated existing active system account in the System Administrator group, non-superuser, with interactive login disabled where practical (unusable password, no token). The command does not provision or elevate accounts. Configure an authorized Northflank scheduled job in the backend environment (every five minutes, no overlapping executions where supported):
```bash
python manage.py run_payment_exception_scan --actor YOUR_APPROVED_SYSTEM_ACCOUNT
```
Use the same deployed backend revision and database configuration, not a GitHub secret or public HTTP endpoint. Set scheduler timeout and observe nonzero exits via infrastructure alerts. A same-slot repeat does not execute again; across slots the scan is safe and deduplicated by active incident source. The command does not automatically retry failed or interrupted runs. A subsequent scheduled slot may scan again. Database outages may prevent recording evidence entirely; external alerts remain essential. Retention/pruning policy needs approval before removing job evidence.

Backup status/restore, deployment version history, external alert delivery, other jobs and historical API performance remain unconnected. CI validates code, not Northflank configuration or live scheduler operation. No existing business records modified by the migration.
