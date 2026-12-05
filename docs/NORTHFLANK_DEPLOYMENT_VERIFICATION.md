# Northflank deployment verification

Observed from service screenshot (2026-12-05): hotel-frontend tracks back$front; running commit b4f105a; latest monitored commit 830b133 has three failed builds. Feature PR #2 is deliberately separate. GitHub Actions at 9c1c361 passed backend (602 tests) and frontend typecheck/test/build; that is not a Northflank deployment.

## Before merging
1. In Northflank hotel-frontend > Builds, open a failed build and capture the first failing command and its error (redact credentials). Do not repeatedly rebuild without fixing the cause.
2. Verify Git repository Tafiti-Automate/Hotel-Management-System, branch back$front, and frontend build context /frontend for the Next.js app. Existing repository does not have a Dockerfile; do not select a missing Dockerfile.
3. Match validated GitHub Actions frontend environment: Node 22; npm ci; npm run build; npm start. Install development dependencies for build because prebuild runs tests and TypeScript tooling is needed. Build system configuration varies by buildpack. Confirm port 3000 or configured PORT is connected to the service.
4. Set BACKEND_ORIGIN at build time to the actual reachable Django backend origin (not localhost), and verify runtime/API connectivity. Keep database secrets in backend only.
5. Validate backend hosting separately, production settings, backup, migration sequence, health and rollback plan. Do not activate financial pilots automatically.
6. Keep the successful deployment running while investigating. Merge tested feature PR to back$front only after explicit release approval, then verify Northflank builds and deploys the intended commit.

Exact Northflank build failure cannot be determined from screenshot alone. No service settings modified.
