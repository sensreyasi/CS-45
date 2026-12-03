# GenEngine final client handover

Updated 3 December 2026. [GenEngine v1.0.0 — Final Client Handover](https://github.com/sensreyasi/CS-45/releases/tag/v1.0.0) is published and marked latest. Its tag resolves to application commit `6b3f49dcfe8849d05f312089103c7d242c958ca4` (tree `ed983e1ca41ba470840b2a0f9968676e6f4ecff9`). Always install from this tag or exact commit, not the older university submission export. The default branch may contain later documentation-only changes; the release tag must remain unchanged.

## Obtain the delivery files

Authorized GitHub collaborators can download the pinned source archive from the [official release](https://github.com/sensreyasi/CS-45/releases/tag/v1.0.0) or clone the private repository. The source ZIP alone does not contain the imported scientific catalog or the complete client deployment materials. As of this update, no manually uploaded release assets are present. The following are the expected separately delivered materials; obtain them from the CS-45 team through an approved Metasense-controlled private destination. Do not assume these are already attached to the release.

| File | Purpose and current status |
| --- | --- |
| `GenEngine_Client_Handover.zip` | Updated credential-free setup package; final assembly pending. |
| `03_Install_Client_Configurations.sql` | Original catalog export, successfully imported on the pinned release on 3 December; available in the team's original handover folder. |
| `04_Client_File_Manifest.csv` | Dataset-to-configuration mapping from the original handover; include in the updated package. |
| `06_Create_First_Admin.py` | Earlier first-admin helper; verify against the pinned release before distribution/use, or use the final reviewed bootstrap instructions. |
| `GenEngine_Client_Installation_and_Usage_Demo.pdf` | Earlier illustrated guide; final-release consistency review pending. |
| `01_Final_Test_Evidence_and_Known_Limitations.pdf` | Earlier testing/limitations supplement; pair with the fresh evidence linked below. |
| `02_Dataset_Onboarding_and_Target_Profile_Maintenance.pdf` | Dataset and profile maintenance procedures. |
| `03_Client_Ownership_Acceptance_and_Demo_Runbook.pdf` | Ownership and acceptance procedures. |
| `GenEngine_Closeout_Supplement.zip` | Earlier supplementary documents and supporting scripts; review for release consistency. |
| `GenEngine_Final_Acceptance_Evidence.pdf` | Planned consolidated 3 December evidence report; not yet published. Until then use issue #71. |
| `GenEngine_Final_Client_Delivery.zip` | Planned complete delivery archive; not yet assembled or attached. |
| `GenEngine_Final_Client_Walkthrough.mp4` (or .mov) | Recording completed as reported; share after confidentiality review through an approved private link. |

The historical `05_Client_Compose_Override.yml` belongs to the earlier package and must not be assumed compatible with v1.0.0. Use the Compose file at the release tag; if isolation is required, review a compatible override. Never use the earlier bundled application source in place of the pinned release.

## Installation

Prerequisites: Git (if cloning), Docker and Docker Compose. Run the following on a fresh installation only:

```sh
git clone https://github.com/sensreyasi/CS-45.git GenEngine
cd GenEngine
git checkout --detach 6b3f49dcfe8849d05f312089103c7d242c958ca4
cp .env.example .env
chmod 600 .env
```

Edit .env privately before starting Compose. Set unique random POSTGRES_PASSWORD, APP_POSTGRES_PASSWORD, AUTH_ADMIN_TOKEN, AUTH_VIEWER_TOKEN, AUTH_JWT_SECRET and RUSTFS_SECRET_KEY; use matching object storage credentials. Never share .env or overwrite an existing deployment's secrets. Set MAX_UPLOAD_SIZE_MB according to the deployment (default 10 MiB, demo 100 MiB). Compose uses fixed container names; isolate other deployments by reviewing name, port and project overrides. Do not remove existing volumes.

```sh
docker compose config --quiet
docker compose up -d --build --wait
docker compose ps -a
curl -fsS http://localhost:8000/health
docker compose exec -T redis redis-cli ping
docker compose exec -T celery_worker celery -A app.celery_app.celery_app inspect ping
```

Use the final reviewed first-admin bootstrap instructions, and use the catalog SQL only after obtaining the approved credential-free file. Import once into a fresh database, with a backup and error stopping enabled. For example, from the pinned source directory with the catalog file placed alongside it in the parent directory:

```sh
docker compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < ../03_Install_Client_Configurations.sql
```

Confirm 15 original source schemas, 15 original target profiles and 151 source fields. Browse http://localhost:8000 and http://localhost:8000/docs. Configure client-owned Google OAuth/Picker credentials for the deployment; generate a fresh Fernet key and reconnect using an authorized account. Do not copy old user tokens. Refer to the updated deployment guide for exact credentials and callback configuration (never actual secret values).

## Evidence

[Acceptance record #71](https://github.com/sensreyasi/CS-45/issues/71#issuecomment-7376461100) records fresh deployment and ingestion on the pinned merge. [CI #556](https://github.com/sensreyasi/CS-45/actions/runs/44070048778) recorded 1,238 passed, one warning on the equivalent final PR source tree. Mixed local ingestion processed 6, accepted 3, rejected 2, skipped 1 and reconciled to three typed rows. Single CSV processed/accepted 1 and Drive TSV processed/accepted 2 with no rejections or skips in the UI. Fresh SQL readback of the latter two and Drive provenance remain unconfirmed in supplied evidence. This is not a production-scale certification.

For the current raw Results CSV skip rule see [the release mapper](https://github.com/sensreyasi/CS-45/blob/v1.0.0/backend/app/services/results_csv_mapper.py) and [synthetic fixture manifest](https://github.com/sensreyasi/CS-45/blob/v1.0.0/backend/tests/fixtures/closeout/ravi_closeout_manifest.md). Skip only when position, standard_beta_hat, beta_hat and pval are all missing; a partially missing required field can instead cause a REQUIRED_FIELD rejection.

## Maintenance and ownership

Use immutable source schema and target-profile versions. Compatible structures may reuse typed tables; publishing new target-profile versions requires reviewed SQL/migrations; new target kinds require developer changes. Keep old version bindings. Back up PostgreSQL and object storage; never use down -v for routine shutdown. The local loopback deployment is not a hardened public service.

The archive directory contains historical proposals and a sanitized investigation summary, not current API contracts. Do not distribute client-derived scientific data or the original historical branch outside authorized private access. Use the published release source archive, not a full history export, for the application delivery.

Client-controlled private destination, continued Kayvan access, final asset delivery, video confidentiality review and final acceptance remain to be confirmed in issue #71.
