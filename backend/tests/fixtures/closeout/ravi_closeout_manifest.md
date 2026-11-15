# Ravi Closeout Fixture Manifest

## Results CSV
File: ravi_results_closeout.csv
Format: CSV
Target kind: cluster_variant_trait
SQL table: target_cluster_variant_trait
Schema version: TO_FILL_FROM_INTEGRATED_RUN
Target profile version: TO_FILL_FROM_INTEGRATED_RUN

### Target Profile Extraction Context
The raw Results CSV does not contain `gene_symbol` or `chromosome` columns. These values are supplied by the selected target profile's `extraction_config` and passed by the worker to the Results CSV processor.

Required fixture context:
- gene_symbol: GENE_TEST
- chromosome: "1"

Processing requirements:
- `cluster_variant_trait` requires an explicit non-empty `gene_symbol`.
- `chromosome` may be text or `None`; this fixture uses `"1"`.
- The worker reads both values from `version.extraction_config`.
- These context values must be present when reproducing the integrated PostgreSQL verification for this fixture.

Expected counts:
- Processed: 3
- Accepted: 1
- Rejected: 1
- Skipped: 1
- Error count: 1

Row 1: ACCEPTED
- gene_symbol: GENE_TEST
- chromosome: 1
- position: 123456789
- pi: 0.12345678901234567890
- standard_beta_hat: 0.00123456789012345678
- beta_hat: -0.00234567890123456789
- sample_size: 12345.6789
- pval: 0.00000001234567890123
- pip: 0.98765432109876543210

Row 2: SKIPPED
- Reason: MISSING_GWAS_FIELDS
- position, standard_beta_hat, beta_hat and pval are all missing

Row 3: REJECTED
- reason_code: REQUIRED_FIELD
- field_path: standard_beta_hat

## GWAS TSV
File: ravi_gwas_closeout.tsv
Format: TSV
Target kind: gwas_summary
SQL table: target_gwas_summary
Schema version: TO_FILL_FROM_INTEGRATED_RUN
Target profile version: TO_FILL_FROM_INTEGRATED_RUN

Expected counts:
- Processed: 3
- Accepted: 2
- Rejected: 1
- Skipped: 0
- Error count: 1

Row 1: ACCEPTED
- variant_id: rs200001
- beta: 0.12345678901234567890
- sample_size: 25000.5
- pvalue: 0.00000001234567890123
- position: 123456789

Row 2: ACCEPTED
- variant_id: rs200002
- beta: NULL
- sample_size: 18000
- pvalue: 0.0005
- position: 234567890

Row 3: REJECTED
- reason_code: INVALID_DECIMAL
- field_path: pValue

## Verification
Direct Results CSV mapper test: PASS
Direct GWAS TSV mapper test: PASS
High-precision Decimal values preserved: PASS
Integrated PostgreSQL verification: PENDING

## Handoff
Share with Pallavi and Yuze:
- ravi_results_closeout.csv
- ravi_gwas_closeout.tsv
- ravi_closeout_manifest.md

## Additional Closeout Verification
Bounded cross-format processing: PASS - 8 tests passed
Results CSV source-format detection: PASS - csv
GWAS TSV source-format detection: PASS - tsv
Schema/profile format compatibility validation: PRESENT
Automatic schema detection from file contents: NOT PRESENT IN INSPECTED UPLOAD PATH

The upload path requires an explicit `schema_configuration_version_id` and validates its format against the selected target profile.
