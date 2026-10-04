# W8-01 — Sreya's Authorization Contract Handover

Status: Ready for Mayur and Diksha review; acceptance pending
Owner: Sreya
Baseline: `3dc1ba19d26681cb1040a104c507168255d7e43e`
Parent issue: https://github.com/sensreyasi/CS-45/issues/19

## Deliverables

1. `docs/week8/w8-01-authorization-contract.md`
   - Proposed JWT `sub` and `role` claims.
   - Endpoint permission matrix for upload, status, rejections, retry,
     and recovery.
   - Dataset ownership, explicit read grants, and job inheritance rules.
   - HTTP 401, 403, and 404 behavior.
   - API integration order and compatibility requirements.

2. `backend/app/auth/authorization_contract.py`
   - `Principal` model for already-verified JWT claims.
   - Mockable `DatasetScopeReader` repository interface.
   - Mockable `AuthorizationPort` resource-policy interface.
   - `load_job_after_authorization` API integration seam.

3. `backend/tests/test_w8_authorization_contract.py`
   - Contract tests using a fake authorization policy and mock job loader.
   - Tests for valid and invalid principal fields.
   - Tests for authorized reads, cross-user denial, consistent 404
     responses, and ADMIN-only mutation checks.

## Verification

Focused contract-test command, run from the repository root:

    (cd backend && python -m pytest -q tests/test_w8_authorization_contract.py)

Initial local result reported by Sreya: 20 passed in 0.22 seconds.

These are mock-based interface tests. They are not evidence of live
JWT validation, database-backed authorization, or real-service acceptance.
Additional regression and CI results must be recorded before merge.

## Integration responsibilities

Mayur (W8-02 and W8-08):
- Implement dataset ownership and explicit-read-grant persistence.
- Implement the job-to-dataset lookup behind `DatasetScopeReader`.
- Agree on migration behavior for existing datasets.
- Coordinate authorized dataset selection and duplicate reuse.
- Lead reviewed integration after the W8-01 handover.

Diksha (W8-03):
- Validate JWT signature and configured JWT claims.
- Produce `Principal` only from verified claims.
- Implement `AuthorizationPort` using Mayur's repository.
- Enforce the agreed 401, 403, and 404 behavior.
- Review the policy and principal interfaces before they are frozen.

Aditya (W8-07):
- Prepare distinct test-only ADMIN, VIEWER A, and VIEWER B identities
  using the agreed `sub` and `role` claims.
- Coordinate JWT verification settings with Diksha.
- Do not commit real signing keys, credentials, or bearer tokens.

## Remaining API integration work

The existing Week 6 routes are not yet connected to the Week 8
authorization interfaces.

During reviewed integration:
- Authenticate and authorize a job before returning status or rejection
  information.
- Apply the ADMIN action check before revealing retry/recovery job data.
- Pass the verified uploading ADMIN's subject to dataset creation.
- Keep authorization outside the Celery record-processing loop.
- Preserve existing checkpoint, validation, pagination, and storage
  behavior.

## Review decisions requiring agreement

1. JWT signing and verification configuration, coordinated by Diksha
   and Aditya.
2. Safe ownership/access migration for existing datasets, owned by Mayur.
3. Authorized dataset selection and same-name/checksum duplicate-reuse
   rules, coordinated by Mayur and Ankush.

Do not describe this contract as frozen or W8-01 as accepted until
Mayur and Diksha confirm the interfaces and record any agreed changes
in the parent issue.

## Handover point

Sreya hands the reviewed W8-01 contract and interface PR to Mayur for
Week 8 integration after Mayur and Diksha accept the contract. Any
subsequent contract change must be documented and communicated to
affected owners.
