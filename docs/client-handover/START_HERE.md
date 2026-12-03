# GenEngine final client handover

Updated 3 December 2026. The application release is commit `6b3f49dcfe8849d05f312089103c7d242c958ca4` (tree `ed983e1ca41ba470840b2a0f9968676e6f4ecff9`), available on main and integration/final-closeout. Do not use the older university submission export. This documentation branch adds no runtime changes.

## Installation
Clone the private repo with an authorized account and check out the pinned commit. Copy .env.example to .env on a fresh installation only; set unique random POSTGRES_PASSWORD, APP_POSTGRES_PASSWORD, AUTH_ADMIN_TOKEN, AUTH_VIEWER_TOKEN, AUTH_JWT_SECRET, RUSTFS_SECRET_KEY and matching storage settings. Never share .env. Set MAX_UPLOAD_SIZE_MB for the deployment (default 10 MiB, demo 100 MiB). Docker Compose uses fixed container names; isolate other installations by overriding names, ports and project if needed.

```sh
git clone https://github.com/sensreyasi/CS-45.git GenEngine
cd GenEngine
git checkout --detach 6b3f49dcfe8849d05f312089103c7d242c958ca4
docker compose config --quiet
docker compose up -d --build --wait
docker compose ps -a
curl -fsS http://localhost:8000/health
docker compose exec -T redis redis-cli ping
docker compose exec -T celery_worker celery -A app.celery_app.celery_app inspect ping
```

Configure credentials before running Compose. Use the reviewed first-admin bootstrap and credential-free SQL export/catalog supplied in the handover package. Import into a fresh database with psql ON_ERROR_STOP. Verify 15 source schemas, 15 target profiles, 151 fields. Browse localhost:8000 and /docs. Configure client-owned Google OAuth/Picker credentials per deployment; generate a fresh Fernet key; reconnect using an authorized account. Do not copy old user tokens.

## Evidence
[Acceptance record #71](https://github.com/sensreyasi/CS-45/issues/71#issuecomment-7376461100) records fresh deployment and ingestion on the pinned merge. [CI #556](https://github.com/sensreyasi/CS-45/actions/runs/44070048778) recorded 1,238 passed, one warning on the equivalent final PR source tree. This is not a production-scale certification. Mixed local 6/3/2/1 reconciled to three typed rows; single CSV 1/1/0/0 and Drive TSV 2/2/0/0 completed in UI. Fresh SQL readback of the latter two and Drive provenance remain unconfirmed in supplied evidence.

## Maintenance and ownership
Use immutable source schema and target-profile versions. Compatible structures may reuse typed tables; new target profile publication requires reviewed SQL/migrations; new target kinds require developer changes. Keep old version bindings. Back up PostgreSQL and object storage; never use down -v for normal shutdown. Local loopback deployment is not a hardened public service. See handover PDFs for evidence, scope and maintenance. The archived files in this branch are historical proposals/investigation, not a current API contract.

Client-owned private destination, continued Kayvan access and final acceptance still require confirmation. Do not publish source publicly or transfer confidential data/credentials. The final recorded walkthrough is complete as reported, pending confidentiality review and delivery. A proposed GitHub tag v1.0.0 should point to the pinned application commit, not this documentation branch.
