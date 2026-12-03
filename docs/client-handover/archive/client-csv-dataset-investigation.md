# Client CSV dataset investigation — sanitized historical summary

This document preserves the contribution and design decisions from [PR #53](https://github.com/sensreyasi/CS-45/pull/53), not the raw investigation or the current runtime contract. Client-derived numerical examples, dataset inventory statistics, exact client file paths and individual scientific identifiers have been omitted. The original investigation remains in the existing private historical PR/branch for authorized reviewers only; do not distribute it without permission. For external delivery use this sanitized summary and synthetic repository fixtures rather than exporting Git history.

## Historical scope and scientific decisions

- Investigated CSV inputs in the client-approved Results dataset family (GWAS-derived soft clustering gene–phenotype analysis).
- The client identified tissue-expression datasets and expired V001-only references as outside the current scope.
- Preserve scientific algorithm outputs and their source-field identity; re-deriving the algorithms is outside ingestion scope.
- Clusters are gene-specific, not globally identified by a cluster label alone.
- Cluster–phenotype, cluster–variant and variant–phenotype relationships are many-to-many.
- The source field `N` means sample size; preserve fractional values and decimal precision without rounding or conversion to integers.
- No additional genome-build field was requested for the original approved Results dataset scope.

## Source-to-target concepts

| Input family | Scientific meaning |
| --- | --- |
| Gene/cluster Results CSV | Gene-specific cluster and phenotype results; preserve nullable scientific fields when permitted by the selected schema. |
| Raw Results CSV | Gene-specific cluster, variant and phenotype associations; gene/chromosome context can be supplied by the selected target profile. |
| Scientific algorithm output fields | Preserve supplied field names through mapping metadata and preserve values in typed storage; do not recompute the statistics. |

## Current v1.0.0 raw Results CSV classification (clarification)

The historical investigation referred generally to missing relevant SNP values. The implemented raw Results CSV mapper distinguishes the all-missing pattern from partially missing required fields.

- **Skipped:** all four fields (`position`, `standard_beta_hat`, `beta_hat`, `pval`) are missing. Reason: `MISSING_GWAS_FIELDS`.
- **Rejected:** if the all-four-missing condition is not met and a required field is missing, normal validation can produce `REQUIRED_FIELD`. Other invalid values may also cause rejection.
- **Accepted:** the row satisfies the selected mapping and validation rules; preserve exact scientific values.

This is a target-specific rule, not a blanket rule for every CSV or GWAS dataset. Required headers must exist; missing columns are different from missing cell values.

See the pinned [Results CSV mapper](https://github.com/sensreyasi/CS-45/blob/v1.0.0/backend/app/services/results_csv_mapper.py) and [synthetic closeout fixture manifest](https://github.com/sensreyasi/CS-45/blob/v1.0.0/backend/tests/fixtures/closeout/ravi_closeout_manifest.md). The fixture includes an accepted row, an all-four-missing skipped row, and a partially missing required field rejected row. No actual client scientific records are reproduced here.

## Maintenance

Use the approved dataset-to-configuration catalog and immutable source-schema/target-profile versions for actual ingestion. Validate new datasets against the current release rather than assuming that the historical logical design is the final physical schema. See [the final handover guide](../START_HERE.md) and [acceptance issue #71](https://github.com/sensreyasi/CS-45/issues/71).
