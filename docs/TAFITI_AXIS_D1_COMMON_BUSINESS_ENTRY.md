# D1 — common business entry on the existing Tafiti AXIS login

The central entry preserves the existing hotel authentication form. On an explicitly configured public frontend hostname, it exposes an "Access another business" form. A public business code resolves through a private server-side allowlist to the registered HTTPS login hostname, before entering credentials. It does not receive passwords, tokens or account details. Existing hotel authentication and password recovery continue unchanged. This is a shared entry link, not a same-origin multi-tenant session; after selection the browser moves to the isolated workspace hostname. Do not use a user-supplied backend URL, forward credentials through the central portal or store a tenant selector as a substitute for tenant authorization.

## Existing Northflank frontend
Keep current BACKEND_ORIGIN and hotel settings unchanged. After verifying the public retail worker, frontend, DNS/TLS and gateway, render the registry routing bundle. On the existing frontend runtime configure:
- AXIS_BUSINESS_PORTAL_HOST=http--hotel-frontend--cjk6g5l2c79y.code.run
- AXIS_BUSINESS_DIRECTORY=<exact contents of business-directory.json from reviewed release>
Do not enable AXIS_SHARED_FRONTEND on the existing legacy hotel frontend: that would remove its current operational API rewrite. The optional portal only resolves active registry business codes and does not replace existing hotel requests. Never populate the directory with unverified destinations. For example a registered retail-demo code may point to an actual verified retail hostname; example.test is not usable. Do not share credentials until a real cashier login is verified.

## Shared frontend correction
The shared Next.js session endpoint now uses a bounded node:http transport for the private worker verification request. Native Fetch may rewrite Host to the upstream authority, which fails the exact public hostname guard. Explicit Host/X-Forwarded-Host/X-Forwarded-Proto preserve the worker contract; no redirects, bounded response, 8-second deadline, identity/tenant/profile check retained. Existing legacy session verification uses its previous Fetch path.

Registry releases now include active-only business-directory.json. Suspended and pending businesses are excluded from new releases. The directory must be redeployed together with routing changes; it is not a live registry API. Real HTTPS smoke covers both workspaces, session registration, common entry code resolution, unknown code, foreign origin and credential-body rejection. Existing public hotel URL is user-provided, not verified or changed by this commit. Actual retail infrastructure, DNS, cashier creation, inventory seed, and production login verification remain necessary; no live credentials created.

Tenant workspace gateway routes deny the directory endpoint; only the central portal frontend serves it. Legacy login clients safely hide the optional form when its capability request is unavailable.
