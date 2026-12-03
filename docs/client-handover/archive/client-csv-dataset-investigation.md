> Historical team document; retained for traceability, not the current runtime contract. See the pinned release and Swagger for implemented behavior.

# Client CSV Dataset Investigation and Profiling

## Status

This document records the CSV-only investigation for the current Genovah ingestion scope and has been updated following client clarification from Kayvan.

## Current scope after client clarification

### Include
Current valid CSVs under the Results directory, including the supplied Sample_Data-2 result files:

- \`Sample_Data-2/Results/chr1/ACAP3/N_snps_1000/GENE.csv\`
- \`Sample_Data-2/Results/chr1/ACAP3/N_snps_1000/Gene_N_snps_15_cl_0.csv\`
- \`Sample_Data-2/Results/chr1/ACAP3/N_snps_1000/raw_N_snps_15_cl_0.csv\`

The client describes these Results files generally as **GWAS-Derived Soft Clustering Gene–Phenotype Analysis data**.

### Explicitly exclude

- the entire \`GTX_Tissue_Expression\` directory;
- \`ALL_GENES_GTEx_RNAseq.csv\`;
- \`ALL_GENES_GTEx_Proteomics.csv\`;
- all V001 information/file references;
- datasets referenced only by expired V001 material;
- ingestion-pipeline implementation;
- database migrations;
- Google Drive integration.

The GTEx RNA-seq and Proteomics files were profiled during investigation, but the client has confirmed that the data currently in \`GTX_Tissue_Expression\` is not correct and **must not be included in the current ingestion implementation or target-schema design**.

References such as \`df_table_demo_enrich.csv\` and \`geneEffect_bottom_line.csv\` must not drive current requirements when they originate only from expired V001 material.

---

# 1. Active CSV Dataset Inventory

| File | Dataset group | Size bytes | Records | Columns | Current status |
|---|---|---:|---:|---:|---|
| \`GENE.csv\` | Sample_Data-2 / Results | 6,951 | 34 | 14 | ACTIVE |
| \`Gene_N_snps_15_cl_0.csv\` | Sample_Data-2 / Results | 5,520 | 34 | 10 | ACTIVE |
| \`raw_N_snps_15_cl_0.csv\` | Sample_Data-2 / Results | 146,022 | 510 | 20 | ACTIVE |
| \`ALL_GENES_GTEx_Proteomics.csv\` | Sample_Data-2 / GTX_Tissue_Expression | 49,651,760 | 1,479,446 | 4 | EXCLUDED BY CLIENT |
| \`ALL_GENES_GTEx_RNAseq.csv\` | Sample_Data-2 / GTX_Tissue_Expression | 48,203,652 | 132,904 | 56 | EXCLUDED BY CLIENT |

All three active Results CSVs are UTF-8 comma-delimited files with headers, zero blank rows, and zero inconsistent-column-count rows in the supplied sample.

---

# 2. Active Attribute / Data Dictionary

The client has clarified that scientific result fields are outputs of underlying genetics/statistical algorithms. For this ingestion project, the system does **not** need to reproduce or scientifically reinterpret those calculations.

**Implementation requirement:** preserve the original field names and source values accurately.

## 2.1 GENE.csv

Observed grain: gene × trait × gene-specific cluster analysis result.

| Source field | Inferred source type | Nulls | Null % | Example |
|---|---|---:|---:|---|
| \`cluster\` | FLOAT | 0 | 0% | 0.0 |
| \`Trait\` | TEXT | 0 | 0% | PEF |
| \`genes\` | TEXT | 0 | 0% | ACAP3 |
| \`mean_bg\` | FLOAT | 0 | 0% | 0.0083124455 |
| \`cov_cluster\` | FLOAT | 0 | 0% | 0.0714724393 |
| \`beta_g\` | FLOAT | 0 | 0% | -0.0198796914 |
| \`StdErr\` | FLOAT | 0 | 0% | 0.0123443624 |
| \`scaled_bg\` | FLOAT | 0 | 0% | 1.1246157991 |
| \`Log_pvalue\` | FLOAT | 0 | 0% | 0.8817097187 |
| \`Zscore\` | FLOAT | 0 | 0% | -1.6104267450 |
| \`WES_BETA\` | FLOAT | 19 | 55.8824% | -0.00088374 |
| \`WES_SE\` | FLOAT | 19 | 55.8824% | 0.0036022391 |
| \`WES_zscore\` | FLOAT | 19 | 55.8824% | -0.2453307443 |
| \`cpu_time\` | FLOAT | 0 | 0% | 63.7644031048 |

Client clarification:
- \`Log_pvalue\` and the other scientific result fields are calculated by the genetics/statistical algorithms.
- The ingestion system should preserve them rather than reproduce their mathematics.

## 2.2 Gene_N_snps_15_cl_0.csv

Observed grain: gene × trait × gene-specific cluster result.

| Source field | Inferred source type | Nulls | Example |
|---|---|---:|---|
| \`Trait\` | TEXT | 0 | eGFRcrea |
| \`cluster\` | FLOAT | 0 | 0.0 |
| \`Log_pvalue\` | FLOAT | 0 | 0.8816941030 |
| \`genes\` | TEXT | 0 | ACAP3 |
| \`beta_g\` | FLOAT | 0 | -0.0009034994 |
| \`scaled_bg\` | FLOAT | 0 | 0.0511119430 |
| \`mean_cluster\` | FLOAT | 0 | 0.0038929702 |
| \`cov_cluster\` | FLOAT | 0 | 0.0003938494 |
| \`Zscore\` | FLOAT | 0 | -1.6104051940 |
| \`StdErr\` | FLOAT | 0 | 0.0005610385 |

No missing values, duplicate full rows, blank rows, or malformed-width rows were detected in the supplied file.

## 2.3 raw_N_snps_15_cl_0.csv

Observed grain: phenotype/trait × variant/SNP × gene-specific cluster within the supplied ACAP3 analysis.

| Source field | Type | Nulls | Null % | Example |
|---|---|---:|---:|---|
| \`Trait\` | TEXT | 0 | 0% | PulsePress |
| \`cluster\` | FLOAT | 0 | 0% | 0.0 |
| \`pi\` | FLOAT | 0 | 0% | 1.0 |
| \`SNP\` | TEXT | 0 | 0% | rs2649599 |
| \`position\` | FLOAT | 196 | 38.4314% | 1305493.0 |
| \`standard_beta_hat\` | FLOAT | 196 | 38.4314% | 0.0079229731 |
| \`beta_hat\` | FLOAT | 196 | 38.4314% | 0.0156 |
| \`k\` | FLOAT | 0 | 0% | -1.7042883648 |
| \`scaled_k\` | FLOAT | 0 | 0% | 96.4134493956 |
| \`psi\` | FLOAT | 0 | 0% | 0.1139841115 |
| \`k_psi_bg\` | FLOAT | 0 | 0% | 0.0020346222 |
| \`beta\` | FLOAT | 0 | 0% | 0.0466169330 |
| \`beta_std\` | FLOAT | 0 | 0% | 0.0046198122 |
| \`beta/K\` | FLOAT | 0 | 0% | -0.0273527262 |
| \`scaled_beta\` | FLOAT | 0 | 0% | 149.1876184505 |
| \`beta_hat_from_LD\` | FLOAT | 0 | 0% | -0.0094760403 |
| \`StdErr\` | FLOAT | 0 | 0% | 0.0015 |
| \`N\` | FLOAT | 0 | 0% | 1723019.9999999998 |
| \`pval\` | FLOAT | 196 | 38.4314% | 1.134e-13 |
| \`PIP\` | FLOAT | 0 | 0% | 0.5457989435 |

Client clarification:
- \`pi\`, \`k\`, \`scaled_k\`, \`psi\`, \`k_psi_bg\`, \`beta/K\`, \`scaled_beta\`, and \`beta_hat_from_LD\` are outputs from integrated genetics/statistical algorithms.
- Their mathematical derivation is outside the ingestion requirement.
- Preserve their original field names and values.
- Records with missing relevant SNP fields such as \`position\`, \`standard_beta_hat\`, \`beta_hat\`, and \`pval\` should be **skipped during ingestion**.

In this supplied file, 196 of 510 rows (38.4314%) match that missing-field pattern.

The client has confirmed that \`N\` in \`Results/Results/chr1/ACAP3/N_snps_1000/raw_N_snps_15_cl_0.csv\` represents **sample size**. Decimal values such as \`98032.2999999999\` must be preserved exactly as they appear in the source data and must not be rounded or converted to integers.

---

# 3. Client-Confirmed Scientific / Business Relationships

The Results directory represents **GWAS-Derived Soft Clustering Gene–Phenotype Analysis**.

The database design must model the following client-confirmed relationships:

- One gene can be associated with multiple clusters.
- Cluster identifiers are **gene-specific**.
- A cluster number/name may repeat for different genes, but those are different cluster entities.
- Cluster ↔ Phenotype = many-to-many.
- Cluster ↔ Variant = many-to-many.
- Variant ↔ Phenotype = many-to-many.
- Consequently, Gene ↔ Phenotype = many-to-many.
- Consequently, Gene ↔ Variant = many-to-many.

## Critical key implication

\`cluster\` by itself is **not a globally unique identifier**.

For example:

- Gene X / cluster 1
- Gene Y / cluster 1

represent different clusters.

Therefore a cluster entity should be identified using the owning gene plus the source cluster identifier, and dataset/version/provenance where needed.

---

# 4. Data Quality and Ingestion Rules

## GENE.csv
- 34 records.
- No malformed-width rows.
- \`WES_BETA\`, \`WES_SE\`, and \`WES_zscore\` are blank in 19 rows each (55.8824%).
- Preserve populated scientific values exactly.
- Nullable WES fields are permitted based on the supplied data.

## Gene_N_snps_15_cl_0.csv
- 34 records.
- No detected missing values.
- No duplicate full rows.
- No malformed-width rows.

## raw_N_snps_15_cl_0.csv
- 510 records total.
- 196 records have the client-identified missing SNP-field pattern.
- Those records should be skipped during ingestion.
- Remaining records should preserve original scientific field names and values.
- \`N\` is the client-confirmed **sample size** field.
- Decimal \`N\` values must be preserved exactly as supplied, including values such as \`98032.2999999999\`; do not round or convert them to integers.

## GTX_Tissue_Expression
- Entire directory excluded by client.
- No current ingestion.
- No deduplication work required.
- No RNA-seq normalization investigation required.
- No Proteomics schema/design required.

---

# 5. Proposed Relational Structure

This is a logical design based on the client's confirmed relationships. It is not a migration.

## gene

- \`gene_id\` PK
- source gene identifier/symbol
- provenance/version fields as required by the wider platform

## cluster

- \`cluster_id\` PK
- \`gene_id\` FK
- source \`cluster\` value
- source/dataset provenance

Recommended uniqueness concept:
- owning gene + source cluster value + dataset/version context

This prevents cluster 1 for two different genes from being treated as the same cluster.

## phenotype

- \`phenotype_id\` PK
- source \`Trait\` value

## variant

- \`variant_id\` PK
- source \`SNP\` identifier
- source \`position\` where available for accepted rows

The client confirmed that the current implementation does **not** need an additional genome-build database field.

## cluster_phenotype

Many-to-many association between cluster and phenotype.

Possible fields:
- \`cluster_id\` FK
- \`phenotype_id\` FK
- source-file / row provenance
- relevant scientific result fields from the corresponding source record

## cluster_variant

Many-to-many association between cluster and variant.

Possible fields:
- \`cluster_id\` FK
- \`variant_id\` FK
- source-file / row provenance
- relevant scientific result fields

## variant_phenotype

Many-to-many association between variant and phenotype.

Possible fields:
- \`variant_id\` FK
- \`phenotype_id\` FK
- source-file / row provenance
- scientific outputs from \`raw_N_snps_15_cl_0.csv\`

## Result-field storage

Scientific fields from the Results CSVs should be stored without attempting to reproduce their statistical calculations.

Where physical database naming rules make direct characters such as \`/\` inconvenient, the implementation must still preserve the original source field name in the mapping/provenance metadata and preserve the value exactly. The client requirement is source fidelity, not scientific reinterpretation.

---

# 6. Source-to-Target Relationship Mapping

## GENE.csv

Core relationship:
- \`genes\` → gene
- \`cluster\` → gene-specific cluster
- \`Trait\` → phenotype
- remaining scientific fields → stored result attributes linked to the gene/cluster/phenotype record

Fields to preserve:
- \`mean_bg\`
- \`cov_cluster\`
- \`beta_g\`
- \`StdErr\`
- \`scaled_bg\`
- \`Log_pvalue\`
- \`Zscore\`
- \`WES_BETA\`
- \`WES_SE\`
- \`WES_zscore\`
- \`cpu_time\`

## Gene_N_snps_15_cl_0.csv

Core relationship:
- \`genes\` → gene
- \`cluster\` → gene-specific cluster
- \`Trait\` → phenotype
- scientific fields preserved as result attributes

Fields to preserve:
- \`Log_pvalue\`
- \`beta_g\`
- \`scaled_bg\`
- \`mean_cluster\`
- \`cov_cluster\`
- \`Zscore\`
- \`StdErr\`

## raw_N_snps_15_cl_0.csv

Core relationship:
- analysis context/gene → owning gene
- \`cluster\` → gene-specific cluster
- \`Trait\` → phenotype
- \`SNP\` → variant

Preserve all accepted-row source fields:
- \`pi\`
- \`position\`
- \`standard_beta_hat\`
- \`beta_hat\`
- \`k\`
- \`scaled_k\`
- \`psi\`
- \`k_psi_bg\`
- \`beta\`
- \`beta_std\`
- \`beta/K\`
- \`scaled_beta\`
- \`beta_hat_from_LD\`
- \`StdErr\`
- \`N\`
- \`pval\`
- \`PIP\`

Skip rows where the relevant SNP fields are missing as specified by the client.

---

# 7. Validation and Transformation Rules

## General
- Preserve original source values.
- Preserve original source-field identity in mapping/provenance.
- Enforce expected CSV width/header structure.
- Retain source file and row-level provenance.
- Do not derive or recalculate genetics/statistical output fields.
- Do not apply scientific interpretations that have not been supplied by the client.
- Do not use expired V001 definitions or datasets.

## Cluster
- Must always be interpreted in the context of its owning gene.
- Never use cluster number alone as a global key.

## Variant/SNP records
For \`raw_N_snps_15_cl_0.csv\`:
- skip records with missing relevant SNP values such as \`position\`, \`standard_beta_hat\`, \`beta_hat\`, and \`pval\`;
- preserve accepted rows without re-deriving scientific values.

## Genome build
- Current datasets use the same genome build.
- No additional genome-build field is required for the current implementation.

## N
Client-confirmed meaning for:
\`Results/Results/chr1/ACAP3/N_snps_1000/raw_N_snps_15_cl_0.csv\`.

- \`N\` represents **sample size**.
- Preserve the exact source value.
- Decimal values such as \`98032.2999999999\` are valid and must be retained exactly.
- Do not round.
- Do not convert to an integer type.
- Use a decimal-capable PostgreSQL type that preserves the supplied precision (for example, \`NUMERIC\`/\`DECIMAL\` rather than \`BIGINT\`).

---

# 8. Large-File Considerations

The previously profiled GTEx files are excluded, so their large-file handling requirements are not part of the current implementation scope.

The three active supplied Results CSVs are small:
- 34 rows
- 34 rows
- 510 rows

The wider GenEngine platform may still support chunked/batched processing for other valid large datasets, but no GTEx-specific batching or normalization design should be implemented from the excluded \`GTX_Tissue_Expression\` files.

---

# 9. Client Clarification Status

All dataset clarification questions raised from this investigation are now resolved.

For \`Results/Results/chr1/ACAP3/N_snps_1000/raw_N_snps_15_cl_0.csv\`, the client confirmed:
- \`N\` means **sample size**;
- decimal values are expected;
- decimal values must be preserved exactly as they appear in the source data;
- values must not be rounded or converted to integers.

All previously raised questions about GTEx RNA-seq, GTEx Proteomics, duplicate Proteomics rows, genome-build storage, and the mathematical meaning of the result-algorithm fields are resolved or made unnecessary by the client's clarification.

---

# 10. Acceptance Status

| Requirement | Status |
|---|---|
| Current valid Results CSVs profiled | COMPLETE |
| Active source attributes documented | COMPLETE |
| Data quality issues documented | COMPLETE |
| Client-confirmed relationships documented | COMPLETE |
| Gene-specific cluster identity captured | COMPLETE |
| Many-to-many relationships captured | COMPLETE |
| SNP missing-row skip rule documented | COMPLETE |
| Scientific output preservation rule documented | COMPLETE |
| GTX_Tissue_Expression excluded | COMPLETE |
| V001 excluded | COMPLETE |
| Genome-build storage removed from current requirement | COMPLETE |
| Current logical relational design updated | COMPLETE |
| \`N\` meaning/type confirmation | COMPLETE — sample size; preserve decimal values exactly |

## Final conclusion

Following Kayvan's clarification, the current ingestion/database design should focus on the valid **GWAS-Derived Soft Clustering Gene–Phenotype Analysis Results** data and preserve the original scientific outputs rather than attempting to interpret or reproduce their algorithms.

The key schema requirement is to model clusters as **gene-specific entities** and represent cluster–phenotype, cluster–variant, and variant–phenotype relationships as many-to-many relationships.

The entire \`GTX_Tissue_Expression\` directory and all expired V001-only references must be ignored for the current implementation.

All client clarification questions from this CSV investigation are now resolved.
