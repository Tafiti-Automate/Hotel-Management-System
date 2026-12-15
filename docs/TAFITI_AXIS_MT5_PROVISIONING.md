# MT5 — Automated new client provisioning (provider-managed Docker)

A pending registry record can now produce a private, immutable Compose bundle, create an independent PostgreSQL container/volume and backend worker, apply migrations, initialize the organization, main branch and Administration department, synchronize existing roles, create a non-superuser System Administrator employee account with an expiring temporary password, and verify startup readiness. Each new database has an immutable tenant UUID/hostname/profile binding. Startup refuses mismatched or missing binding. A non-empty operational database without a marker is rejected for bootstrap. Repeated bootstrap does not change existing passwords. Legacy hotel deployments do not use the new command or settings. Migration organization.0006 adds a marker table only.

## Run on a trusted provider Docker host
Prepare the shared **internal** network once (inspect if it already exists):
```sh
docker network create --internal axis-platform-private
```
Build one versioned backend image from the approved repository checkout:
```sh
REV=$(git rev-parse HEAD)
docker build -t "axis-backend:$REV" -f deploy/retail-lan/Dockerfile.backend hotel_erp_backend
install -d -m 700 "$HOME/.axis-platform/workers"
```
Register a pending client in the provider console. Use its actual slug below:
```sh
python3 tools/tenant_platform/provision.py --registry "$HOME/.axis-platform/registry.sqlite3" --root "$HOME/.axis-platform/workers" --operator platform-admin prepare retail-demo --image "axis-backend:$REV"
python3 tools/tenant_platform/provision.py --registry "$HOME/.axis-platform/registry.sqlite3" --root "$HOME/.axis-platform/workers" --operator platform-admin start retail-demo --admin tenant-admin
```
The second command prompts for a unique temporary password. Deliver it securely to the authorized administrator within 24 hours; first login requires password change. Do not share it in chat. No password is written to the registry or manifest. Database credentials are generated into the private 0600 Compose file; protect that file and Docker daemon access. Do not print resolved Compose configuration. The database network is isolated per project; backend uses the shared private platform network with registry-defined alias. Nothing publishes a host port. Shared frontend/gateway must be connected separately. No SMTP, external storage, electronic payment or shared Redis configured. Local DB transport is confined to its private network.

The command records prepared/verified infrastructure state, visible in the provider console. Verified means migrations, binding and worker readiness succeeded, not full operational acceptance. Registry remains pending until operator approves activation, generates routing release and deploys the shared frontend/gateway. No public DNS/TLS provisioning, actual Northflank API automation, subscriptions or existing hotel migration in this phase. The local Docker backend adapter does not require Northflank access. Existing Northflank hosting can continue unchanged.

Failure preserves volumes and generated credentials. Inspect private logs, fix the issue and retry the same prepared bundle; never delete volumes to repair a real client. If bootstrap already succeeded, retry with the same admin username; original password is not reset. If registry write failed after bundle creation, inspect the orphaned bundle with an infrastructure administrator; never generate substitute secrets. Backup/restore and target-host two-client isolation acceptance are mandatory before use.

## Tests
Provider unit tests cover bundle separation, no public ports, tamper rejection, verified state and failure preservation. Django tests cover first-time bootstrap, no password reset, marker mismatch. CI covers code; a Docker-host multi-client test remains required. No client infrastructure has been created by committing these files.

A dedicated GitHub Actions workflow now exercises two disposable Docker workers and databases using the actual provisioning command, verifies company isolation and foreign-host rejection, and tears down only its own synthetic test volumes. It does not verify production gateway/token isolation or real Northflank deployment. The workflow result must pass before the capability is considered verified.
