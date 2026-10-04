# W9-ADI-07 Step 2 - CI and Security Baseline

## Scope

This baseline covers the work that can begin before the integrated Week 9
release candidate is available:

- W9-ADI-07.1 synthetic TSV fixtures;
- W9-ADI-07.2 CI wiring for fixture and cross-format regression tests;
- the initial W9-ADI-07.5 security and quality checks.

Branch: `feature/aditya-w9-runtime-ci`

Baseline commit: `d53b907`

## Implemented controls

The CI workflow now runs the following checks explicitly before the full test
suite:

1. Week 9 TSV fixture-quality tests;
2. existing CSV, JSON and NDJSON cross-format validation regression;
3. Python source compilation.

The full Pytest suite remains enabled. Tests contributed later by the schema
contract, TSV processor and validation owners will therefore be collected
automatically after integration.

## Synthetic TSV fixtures

| Fixture | Purpose | Expected rows |
| --- | --- | ---: |
| `valid.tsv` | Valid rows, including UTF-8 text | 2 valid-format rows |
| `mixed.tsv` | Valid-format rows containing invalid age and missing ID cases | 3 valid-format rows |
| `malformed.tsv` | Missing and additional column cases | 1 valid-format row, 2 malformed rows |

All values are synthetic and contain no client or research data.

These fixtures remain synthetic CI inputs. Pallavi's production TSV
reader and bounded processing are now integrated. Final schema-driven reason
codes, mapping and transformation acceptance remain dependent on Ravi's
Week 9 validation work.

## Integrated results - 4 October 2026

The branch has now been integrated with the completed Week 9 contract,
TSV processing, database persistence, configuration-integrity and
authorization changes.

| Check | Result | Evidence |
| --- | --- | --- |
| Week 9 fixture and cross-format tests | PASS | 29 focused tests passed |
| Full backend suite | PASS | 580 passed, 5 skipped |
| Ruff | PASS | Alembic, application, scripts and tests passed |
| Python compilation | PASS | Application, tests and scripts compiled |
| Alembic current revision | PASS | `615641db98a8` |
| Model/schema consistency | PASS | No new upgrade operations detected |
| Docker Compose validation | PASS | `docker compose config --quiet` |
| Runtime role checks | PASS | 11 least-privilege tests passed |
| Bandit, dependency audit and Gitleaks | PENDING REFRESHED CI | Existing workflow gates remain enabled |

The single Starlette/httpx deprecation warning is pre-existing and does
not affect the Week 9 implementation.

## Integrated dependencies

| Dependency | Status |
| --- | --- |
| Sreya schema contract | Integrated |
| Pallavi TSV reader and processing | Integrated |
| Mayur Week 9 migration and repository | Integrated |
| Ankush configuration-aware integrity | Integrated |
| Diksha configuration authorization | Integrated |
| Ravi schema-driven mapping and validation | Not yet submitted |
| Yuze independent acceptance | Not yet performed |

## Evidence for Jira

- Link the pull request containing this document, the fixtures and the CI
  workflow update.
- Attach the GitHub Actions run after the branch is pushed.
- Record the test counts from the `Validate Week 9 TSV CI fixtures`,
  `Run cross-format validation regression` and `Run full Pytest suite` steps.
- Do not attach local logs containing credentials or connection strings.

## Remaining closure evidence

- Obtain the refreshed GitHub Actions results for Gitleaks, Bandit,
  dependency audit and the complete migration cycle.
- Complete the real-service Docker runtime test required by W9-ADI-07.6.
- Add Ravi's schema-driven mapping and validation regression after it is
  submitted.
- Provide the final CI and runtime evidence checklist to Yuze for independent
  acceptance.
