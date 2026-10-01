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

These are CI inputs and fixture-integrity checks. Production TSV parsing,
validation reason codes and accepted/rejected counts remain dependent on the
TSV reader and schema-validation work owned by Pallavi and Ravi.

## Baseline results - 1 October 2026

| Check | Result | Evidence or limitation |
| --- | --- | --- |
| Week 9 fixture and existing cross-format tests | PASS | 18 passed |
| Ruff on the new fixture test | PASS | No issues found |
| Python compilation | PASS | Application and test sources compiled |
| Bandit (`-ll`) | PASS | No medium or high severity issues found |
| Dependency vulnerability audit | PASS | No known vulnerabilities found |
| Gitleaks | PENDING CI | The local executable is unavailable; the existing GitHub Actions Gitleaks step remains enabled |
| Full local Pytest suite | ENVIRONMENT BLOCKED | 338 passed, 5 skipped and 58 database-dependent failures; local PostgreSQL access was unavailable in the execution sandbox |

The database-dependent failures must be rerun in GitHub Actions or the approved
Docker environment before the task can be closed. This baseline does not treat
those failures as passed.

## Integration dependencies

| Needed work | Owner | Effect on this task |
| --- | --- | --- |
| Frozen schema configuration contract and contract tests | Sreya | Required for final W9-ADI-07.2 evidence |
| Production TSV reader and processing tests | Pallavi | Required for TSV end-to-end assertions |
| Cross-format schema validation tests | Ravi | Required for final accepted/rejected and reason-code evidence |
| Final Week 9 migration and database objects | Mayur | Required for migration-cycle and grant checks |

## Evidence for Jira

- Link the pull request containing this document, the fixtures and the CI
  workflow update.
- Attach the GitHub Actions run after the branch is pushed.
- Record the test counts from the `Validate Week 9 TSV CI fixtures`,
  `Run cross-format validation regression` and `Run full Pytest suite` steps.
- Do not attach local logs containing credentials or connection strings.

## Remaining Step 2 work after integration

- Add Sreya's schema contract tests to the named CI evidence set.
- Extend the cross-format assertion to TSV after Pallavi's reader is merged.
- Rerun the full suite with PostgreSQL available.
- Record the Gitleaks result from GitHub Actions.
