# RP6 — single-authority retail LAN pilot and fiscal readiness gate

## Local authority (not cloud synchronization)
This package runs the existing Next.js UI, Django API and PostgreSQL on one dedicated local server. Internet interruption does not require a second sales database or browser-only sales. The LAN server remains authoritative; client tills need working LAN, power, server, local DNS and trusted TLS. No direct exposure to the Internet, no cloud database replication, no multi-store offline synchronization, no offline electronic confirmation. All pilot gates default off. Do not connect this database to the hotel service.

1. On a dedicated Linux server with Docker Engine and Compose v2, assign a static RFC1918 address and local DNS for a .test hostname. Build and pull images while connected. From repository root, run:
   ```sh
   cd deploy/retail-lan
   python3 init_env.py --host axis-retail.test --bind YOUR_PRIVATE_SERVER_IPV4
   docker compose config --quiet
   docker compose build
   docker compose up -d
   docker compose ps
   bash smoke.sh
   docker compose exec backend python manage.py createsuperuser
   ```
   Replace the address with the server's actual private interface. The script refuses public addresses, generates secrets and never overwrites an existing .env. Do not disclose the resolved compose configuration because it contains secrets. Only gateway port 443 is published, bound to the selected private interface. Restrict via local firewall to checkout network.
2. Configure local DNS or hosts entries on each till. Export only the Caddy public root CA (never its private key):
   ```sh
   docker compose cp gateway:/data/caddy/pki/authorities/local/root.crt axis-retail-root.crt
   ```
   Verify its fingerprint through the administrator and install the public CA on managed tills using OS/browser trust policy. Do not bypass TLS warnings. Keep CA private storage protected. Navigate to https://axis-retail.test. Browser Web Locks and crypto require trusted HTTPS. Do not use a production public DNS domain.
3. Provision retail staff, product master, outlet assignments, fiscal periods, opening ledger, approved account mappings, cash payment method and reconciled stock. Run test transactions in an isolated fictional-data environment before any activation. Set AXIS_RETAIL_CASH_PILOT=1 only for approved internal test or independently confirmed non-fiscal operations; optional FEFO/refund/recovery flags require separate acceptance. Restart backend after configuration change.
4. Backup PostgreSQL via `docker compose exec -T db pg_dump -U axis -Fc axis > axis-retail.dump` and securely back up local config and Caddy CA volume separately. Encrypt and protect backups, verify restore on an isolated stack before live use. Never run `docker compose down -v` on operational data. UPS and local network monitoring required.
5. Disconnect WAN (not LAN), verify login, price quote, two authorized tills, one synthetic cash sale, retry recovery, stock and journal reconciliation; reconnect and verify no duplicate. This is a field acceptance test, not completed here.

Current package does not implement cloud synchronization, local media delivery, SMTP, provider payment or fiscal submission. Email delivery is disabled in this local pilot; use controlled local administrative account recovery. LAN database plaintext is confined to an internal container network; TLS for users is mandatory. Build/runtime on target hardware not yet verified because this environment has no Docker engine.

## EFRIS — external integration blocker
URA publishes a system-to-system integration process requiring login, an official UAT readiness checklist and a list of accredited integrators. No API endpoint, signature, tax identifier, fiscal number, credit note or QR code is fabricated. Cash pilot startup now requires explicit AXIS_RETAIL_FISCAL_POLICY=internal_test or non_fiscal_confirmed. If EFRIS is required, live cash pilot activation is blocked until a real certified integration is completed. Internal test means fictional or authorized test data only, not permission to issue non-fiscal live receipts. The client must provide taxpayer registration and authorized URA integration access, current interface specification, product/unit codes, UAT credentials and approved offline procedure. Do not send taxpayer secrets through chat.
Official resources:
- https://ura.go.ug/en/efris/system-integration/
- https://ura.go.ug/en/download/efris-system-to-system-integration-uat-readiness-checklist/
- https://ura.go.ug/en/efris/list-of-accredited-efris-software-integrators/
