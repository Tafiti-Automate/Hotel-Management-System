# MT4 — Private Platform Administration Centre

A separate browser-based provider console operates on the existing tenant registry. It does not import Django client models, query client databases, reuse tenant passwords or create a cross-client superuser. The console uses a dedicated scrypt password hash file, short-lived in-memory sessions (15-minute idle / 8-hour absolute), HTTP-only SameSite Strict host cookie, strict loopback host and origin checks, CSRF tokens for mutations, bounded forms and login throttling. It is designed for trusted provider operators on a protected administration host, not a public web service. Use a local browser or encrypted SSH tunnel; do not reverse-proxy it publicly. A host administrator with filesystem access is trusted. One operator per credential file; no multi-user delegation or MFA in this increment.

## Access
On the secure administration host, from repository root:
```sh
install -d -m 700 "$HOME/.axis-platform"
python tools/tenant_platform/console.py init-operator --file "$HOME/.axis-platform/operator.json" --name platform-admin
python tools/tenant_platform/console.py serve --registry "$HOME/.axis-platform/registry.sqlite3" --operator-file "$HOME/.axis-platform/operator.json" --releases "$HOME/.axis-platform/releases" --port 8765
```
The first command prompts for a unique password without storing plaintext. Existing operator files are never overwritten. If using a remote administration host, forward the exact loopback port with SSH (using your actual authorized host):
```sh
ssh -N -L 127.0.0.1:8765:127.0.0.1:8765 your-admin-host
```
Open http://127.0.0.1:8765/ on the operator workstation. Use the literal loopback address, not localhost or a public hostname. Keep the browser and local workstation trusted; the HTTP connection is confined to loopback, with SSH encryption for remote use. Stop the console when not needed.

## What is implemented
Dashboard with real registry counts, search, industry and status filtering and pagination; Register New Business form for hotel, supermarket and retail shop, with direct initial module selection and full industry suite by default; unique business slug, exact hostname and opaque database reference validation; per-business identity and non-secret worker configuration; activation/suspension with evidence, explicit acknowledgement and stale-state rejection; latest audit events; private versioned routing bundle generation. The operator identity is bound to the authenticated session. The navy UI is responsive and contains no fake billing or health metrics.

Registration remains pending until independent infrastructure checks. Activation is an operator's recorded registry decision, not automatic provisioning or proof of readiness. Suspension changes registry state only. To suspend actual access, revoke gateway route/worker connectivity and update shared frontend mapping. Generated bundles must be reviewed and deployed by the release operator; if all businesses are suspended, the existing generator refuses an empty release, so remove the corresponding routes at the gateway manually. No subscription management is required or available. Existing historical provider billing records are preserved without affecting access; see [retirement notes](TAFITI_AXIS_MT7_SUBSCRIPTIONS.md). No mixed-industry workspace or live provider URL yet; private provisioning is a separate operator workflow. No changes to current hotel deployment or operational databases. Registry backup and access control remain provider responsibility. The Python stdlib development WSGI server is deliberately loopback-only for a small trusted administrative workflow; do not expose it as an Internet-facing production service.

## Validation
Provider console tests exercise sign-in, unauthorized requests, CSRF/origin/host checks, throttling, session expiry, escaping, duplicate registration, stale lifecycle decisions, release generation and logout. Existing CI discovers these tests with the registry suite. Real provider deployment, gateway rollout and two-client operational acceptance remain pending.
