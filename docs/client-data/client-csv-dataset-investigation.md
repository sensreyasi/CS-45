# Client CSV Dataset Investigation and Profiling

## Status

This document records the CSV-only investigation requested for the Genovah client datasets.

The investigation covers the five supplied dataset groups:

- Gene_Info
- Huge
- ldsc
- Sample_Data
- Sample_Data-2

Only CSV files are in scope. TSV/TSV.GZ, JSON, XLSX, images, videos, ingestion implementation, database migrations, and Google Drive integration are out of scope.

The supplied material contains five CSV files, all under Sample_Data-2. Archive listing checks found no CSV members in Gene_Info.zip, Huge.zip, or ldsc.zip, and no CSV was found in Sample_Data. Two files named in the task, df_table_demo_enrich.csv and geneEffect_bottom_line.csv, were not supplied in the five dataset groups and are therefore recorded as unresolved client inputs rather than inferred.

---

# 1. CSV Dataset Inventory

| File | Dataset group | Size bytes | Records | Columns | Format / quality status |
|---|---|---:|---:|---:|---|
| GENE.csv | Sample_Data-2 | 6,951 | 34 | 14 | UTF-8, comma, header, no blank/malformed-width rows |
| Gene_N_snps_15_cl_0.csv | Sample_Data-2 | 5,520 | 34 | 10 | UTF-8, comma, header, no blank/malformed-width rows |
| raw_N_snps_15_cl_0.csv | Sample_Data-2 | 146,022 | 510 | 20 | UTF-8, comma, header, no blank/malformed-width rows |
| ALL_GENES_GTEx_Proteomics.csv | Sample_Data-2 | 49,651,760 | 1,479,446 | 4 | UTF-8, comma, header, no blank/malformed-width rows; large |
| ALL_GENES_GTEx_RNAseq.csv | Sample_Data-2 | 48,203,652 | 132,904 | 56 | UTF-8, comma, header, no blank/malformed-width rows; wide |

### Availability by top-level group

| Group | CSV finding |
|---|---|
| Gene_Info | No CSV member found in supplied archive |
| Huge | No CSV member found in supplied archive |
| ldsc | No CSV member found in supplied archive |
| Sample_Data | No CSV found in supplied group |
| Sample_Data-2 | Five CSV files found and profiled |

### Named task files not supplied

- df_table_demo_enrich.csv — not found
- geneEffect_bottom_line.csv — not found

No schema, quality result, or source-to-target mapping should be invented for these two files. The client should confirm whether they were omitted, renamed, or are no longer required.

---

# 2. Attribute and Schema Investigation

## 2.1 GENE.csv

**Observed grain:** gene × trait × cluster analysis result.

**Observed records:** 34.  
**Observed genes:** ACAP3 in this sample.  
**Observed traits:** 34.  
**Observed cluster values:** 0.0.

| Attribute | Inferred source type | Nulls | Null % | Example | Available description |
|---|---|---:|---:|---|---|
| cluster | FLOAT | 0 | 0% | 0.0 | Analysis cluster identifier |
| Trait | TEXT | 0 | 0% | PEF | Phenotype/trait code |
| genes | TEXT | 0 | 0% | ACAP3 | Gene symbol |
| mean_bg | FLOAT | 0 | 0% | 0.0083124455 | Model/background mean; definition requires confirmation |
| cov_cluster | FLOAT | 0 | 0% | 0.0714724393 | Cluster/model covariance parameter; definition requires confirmation |
| beta_g | FLOAT | 0 | 0% | -0.0198796914 | Gene-level effect/model coefficient |
| StdErr | FLOAT | 0 | 0% | 0.0123443624 | Standard-error-labelled field |
| scaled_bg | FLOAT | 0 | 0% | 1.1246157991 | Scaled model/background effect; confirm |
| Log_pvalue | FLOAT | 0 | 0% | 0.8817097187 | Significance/model score; exact definition unknown |
| Zscore | FLOAT | 0 | 0% | -1.6104267450 | Standardised score |
| WES_BETA | FLOAT | 19 | 55.8824% | -0.00088374 | WES effect estimate |
| WES_SE | FLOAT | 19 | 55.8824% | 0.0036022391 | WES standard error |
| WES_zscore | FLOAT | 19 | 55.8824% | -0.2453307443 | WES z-score |
| cpu_time | FLOAT | 0 | 0% | 63.7644031048 | Analysis runtime/provenance value |

Observed ranges include:

- beta_g: approximately -0.1598 to 0.0480
- StdErr: approximately 0.000003 to 0.0993
- Log_pvalue: approximately 0.8192 to 0.8817
- Zscore: approximately -1.6104 to 1.6104
- cpu_time: one constant value in the supplied sample

**Nullability conclusion:** WES_BETA, WES_SE, and WES_zscore must be nullable. The other observed fields are populated in this file, but requiredness should ultimately be defined from the source contract rather than sample completeness alone.

---

## 2.2 Gene_N_snps_15_cl_0.csv

**Observed grain:** gene × trait × cluster result.

| Attribute | Type | Nulls | Example | Available description |
|---|---|---:|---|---|
| Trait | TEXT | 0 | eGFRcrea | Phenotype/trait code |
| cluster | FLOAT | 0 | 0.0 | Cluster identifier |
| Log_pvalue | FLOAT | 0 | 0.8816941030 | Significance/model score; exact definition unknown |
| genes | TEXT | 0 | ACAP3 | Gene symbol |
| beta_g | FLOAT | 0 | -0.0009034994 | Gene effect/model coefficient |
| scaled_bg | FLOAT | 0 | 0.0511119430 | Scaled effect; confirm definition |
| mean_cluster | FLOAT | 0 | 0.0038929702 | Cluster mean/model value |
| cov_cluster | FLOAT | 0 | 0.0003938494 | Cluster covariance/model value |
| Zscore | FLOAT | 0 | -1.6104051940 | Standardised score |
| StdErr | FLOAT | 0 | 0.0005610385 | Standard-error-labelled field |

No missing values, duplicate full rows, blank rows, or inconsistent-width rows were detected.

---

## 2.3 raw_N_snps_15_cl_0.csv

**Observed grain:** trait × SNP × cluster result within the supplied ACAP3 analysis context.

| Attribute | Type | Nulls | Null % | Example | Available description |
|---|---|---:|---:|---|---|
| Trait | TEXT | 0 | 0% | PulsePress | Phenotype/trait |
| cluster | FLOAT | 0 | 0% | 0.0 | Cluster identifier |
| pi | FLOAT | 0 | 0% | 1.0 | Model parameter; client definition required |
| SNP | TEXT | 0 | 0% | rs2649599 | SNP identifier |
| position | FLOAT source | 196 | 38.4314% | 1305493.0 | Genomic position; target should be integral when present |
| standard_beta_hat | FLOAT | 196 | 38.4314% | 0.0079229731 | Standardised estimated effect; confirm |
| beta_hat | FLOAT | 196 | 38.4314% | 0.0156 | Estimated effect |
| k | FLOAT | 0 | 0% | -1.7042883648 | Model parameter; confirm |
| scaled_k | FLOAT | 0 | 0% | 96.4134493956 | Scaled model parameter |
| psi | FLOAT | 0 | 0% | 0.1139841115 | Model/region parameter; confirm |
| k_psi_bg | FLOAT | 0 | 0% | 0.0020346222 | Derived model term; confirm |
| beta | FLOAT | 0 | 0% | 0.0466169330 | Effect/model coefficient |
| beta_std | FLOAT | 0 | 0% | 0.0046198122 | Standardised beta-related value; confirm |
| beta/K | FLOAT | 0 | 0% | -0.0273527262 | Derived beta-to-K value |
| scaled_beta | FLOAT | 0 | 0% | 149.1876184505 | Scaled beta |
| beta_hat_from_LD | FLOAT | 0 | 0% | -0.0094760403 | LD-derived estimated effect |
| StdErr | FLOAT | 0 | 0% | 0.0015 | Standard-error-labelled field |
| N | FLOAT | 0 | 0% | 1723019.9999999998 | Sample/effective sample size; decimal values occur |
| pval | FLOAT | 196 | 38.4314% | 1.134e-13 | Association p-value |
| PIP | FLOAT | 0 | 0% | 0.5457989435 | Posterior inclusion probability |

Important observed ranges:

- position when present: 1,194,804 to 1,346,703
- pval when present: 1.134e-13 to 0.0009916
- PIP: 0 to approximately 0.92683
- N: approximately 6,306.41 to 3,696,170
- StdErr: 0.0005 to 0.0493

The same 196 rows are affected by the missing position, standard_beta_hat, beta_hat, and pval pattern. This appears systematic and must be scientifically interpreted before defining rejection rules.

N must not automatically be converted to BIGINT because decimal values are present and may represent effective sample size.

---

## 2.4 ALL_GENES_GTEx_Proteomics.csv

**Observed structure:** long-form gene × tissue measurement dataset.

**Rows:** 1,479,446.  
**Columns:** 4.  
**Unique tissues:** 32.  
**Unique genes:** 11,094.

| Attribute | Type | Nulls | Null % | Examples | Observed range / description |
|---|---|---:|---:|---|---|
| value | FLOAT | 0 | 0% | -1.52; -1.22; -1.98 | -8.99 to 8.79; protein-related value, exact unit/normalisation unknown |
| tissue_specificity | FLOAT | 65,407 | 4.4210% | -1.39; 0.35; 1.03 | -10 to 10 observed; exact scoring method unknown |
| tissue | TEXT | 0 | 0% | Adrenal Gland; Artery - Aorta; Artery - Coronary | Tissue name |
| gene | TEXT | 0 | 0% | A1BG; A1CF; A2M | Gene symbol |

**Duplicate full rows:** 128,549.

The duplicates are a major data-quality finding. They must not be silently discarded until the client confirms whether they are source errors, replicates, repeated observations, or expected duplication.

Because duplicate rows exist across all four supplied fields, the source business fields cannot safely be given a unique constraint. Source lineage should use source_file_id + source_row_number.

The presence of negative and positive values means the file should not be treated as raw non-negative protein abundance without client confirmation.

---

## 2.5 ALL_GENES_GTEx_RNAseq.csv

**Observed structure:** wide gene-expression summary matrix.

**Rows:** 132,904.  
**Columns:** 56.  
**Unique genes:** 16,613.  
**Duplicate full rows:** 0.  
**Nulls:** none detected.

The first column is named tissue but contains eight statistic-like labels; observed examples include count, mean, and std. Therefore the source name appears misleading. For target design this field should be treated as a proposed statistic_type pending client confirmation.

The remaining 54 tissue columns are numeric and contain no nulls.

| Attribute | Type | Null % | Example values | Description |
|---|---|---:|---|---|
| tissue | TEXT | 0% | count; mean; std | Appears to be summary-statistic type, not tissue; confirm all eight values |
| Adipose - Subcutaneous | FLOAT | 0% | 663.0; 218.317; 117.992 | Tissue-specific numeric summary value |
| Adipose - Visceral (Omentum) | FLOAT | 0% | 541.0; 258.043; 158.106 | Tissue-specific numeric summary value |
| Adrenal Gland | FLOAT | 0% | 258.0; 127.45; 68.4262 | Tissue-specific numeric summary value |
| Artery - Aorta | FLOAT | 0% | 432.0; 198.718; 104.327 | Tissue-specific numeric summary value |
| Artery - Coronary | FLOAT | 0% | 240.0; 457.083; 254.185 | Tissue-specific numeric summary value |
| Artery - Tibial | FLOAT | 0% | 663.0; 379.594; 228.451 | Tissue-specific numeric summary value |
| Bladder | FLOAT | 0% | 21.0; 130.476; 66.5557 | Tissue-specific numeric summary value |
| Brain - Amygdala | FLOAT | 0% | 152.0; 419.605; 233.245 | Tissue-specific numeric summary value |
| Brain - Anterior cingulate cortex (BA24) | FLOAT | 0% | 176.0; 336.023; 196.918 | Tissue-specific numeric summary value |
| Brain - Caudate (basal ganglia) | FLOAT | 0% | 246.0; 408.313; 188.081 | Tissue-specific numeric summary value |
| Brain - Cerebellar Hemisphere | FLOAT | 0% | 215.0; 481.512; 153.114 | Tissue-specific numeric summary value |
| Brain - Cerebellum | FLOAT | 0% | 241.0; 404.095; 121.338 | Tissue-specific numeric summary value |
| Brain - Cortex | FLOAT | 0% | 255.0; 276.941; 112.683 | Tissue-specific numeric summary value |
| Brain - Frontal Cortex (BA9) | FLOAT | 0% | 209.0; 283.421; 103.766 | Tissue-specific numeric summary value |
| Brain - Hippocampus | FLOAT | 0% | 197.0; 398.487; 208.96 | Tissue-specific numeric summary value |
| Brain - Hypothalamus | FLOAT | 0% | 202.0; 341.733; 189.532 | Tissue-specific numeric summary value |
| Brain - Nucleus accumbens (basal ganglia) | FLOAT | 0% | 246.0; 487.402; 223.641 | Tissue-specific numeric summary value |
| Brain - Putamen (basal ganglia) | FLOAT | 0% | 205.0; 430.585; 237.126 | Tissue-specific numeric summary value |
| Brain - Spinal cord (cervical c-1) | FLOAT | 0% | 159.0; 675.239; 282.992 | Tissue-specific numeric summary value |
| Brain - Substantia nigra | FLOAT | 0% | 139.0; 329.115; 199.737 | Tissue-specific numeric summary value |
| Breast - Mammary Tissue | FLOAT | 0% | 459.0; 351.547; 230.435 | Tissue-specific numeric summary value |
| Cells - Cultured fibroblasts | FLOAT | 0% | 504.0; 691.657; 303.308 | Tissue-specific numeric summary value |
| Cells - EBV-transformed lymphocytes | FLOAT | 0% | 174.0; 515.431; 246.257 | Tissue-specific numeric summary value |
| Cervix - Ectocervix | FLOAT | 0% | 9.0; 598.889; 329.445 | Tissue-specific numeric summary value |
| Cervix - Endocervix | FLOAT | 0% | 10.0; 543.4; 131.012 | Tissue-specific numeric summary value |
| Colon - Sigmoid | FLOAT | 0% | 373.0; 122.946; 67.2606 | Tissue-specific numeric summary value |
| Colon - Transverse | FLOAT | 0% | 406.0; 165.387; 102.121 | Tissue-specific numeric summary value |
| Esophagus - Gastroesophageal Junction | FLOAT | 0% | 375.0; 144.637; 82.2935 | Tissue-specific numeric summary value |
| Esophagus - Mucosa | FLOAT | 0% | 555.0; 124.294; 74.2092 | Tissue-specific numeric summary value |
| Esophagus - Muscularis | FLOAT | 0% | 515.0; 115.089; 73.2067 | Tissue-specific numeric summary value |
| Fallopian Tube | FLOAT | 0% | 9.0; 382.778; 113.17 | Tissue-specific numeric summary value |
| Heart - Atrial Appendage | FLOAT | 0% | 429.0; 406.783; 188.342 | Tissue-specific numeric summary value |
| Heart - Left Ventricle | FLOAT | 0% | 432.0; 73.706; 54.339 | Tissue-specific numeric summary value |
| Kidney - Cortex | FLOAT | 0% | 85.0; 187.765; 126.103 | Tissue-specific numeric summary value |
| Kidney - Medulla | FLOAT | 0% | 4.0; 166.25; 43.3849 | Tissue-specific numeric summary value |
| Liver | FLOAT | 0% | 226.0; 36146.9; 16803.2 | Tissue-specific numeric summary value |
| Lung | FLOAT | 0% | 578.0; 281.588; 142.87 | Tissue-specific numeric summary value |
| Minor Salivary Gland | FLOAT | 0% | 162.0; 226.698; 152.041 | Tissue-specific numeric summary value |
| Muscle - Skeletal | FLOAT | 0% | 803.0; 51.2341; 42.2802 | Tissue-specific numeric summary value |
| Nerve - Tibial | FLOAT | 0% | 619.0; 441.918; 200.138 | Tissue-specific numeric summary value |
| Ovary | FLOAT | 0% | 180.0; 169.394; 88.5274 | Tissue-specific numeric summary value |
| Pancreas | FLOAT | 0% | 328.0; 154.936; 113.549 | Tissue-specific numeric summary value |
| Pituitary | FLOAT | 0% | 283.0; 1006.09; 397.438 | Tissue-specific numeric summary value |
| Prostate | FLOAT | 0% | 245.0; 305.943; 192.551 | Tissue-specific numeric summary value |
| Skin - Not Sun Exposed (Suprapubic) | FLOAT | 0% | 604.0; 164.447; 87.1641 | Tissue-specific numeric summary value |
| Skin - Sun Exposed (Lower leg) | FLOAT | 0% | 701.0; 150.951; 73.9518 | Tissue-specific numeric summary value |
| Small Intestine - Terminal Ileum | FLOAT | 0% | 187.0; 254.775; 156.841 | Tissue-specific numeric summary value |
| Spleen | FLOAT | 0% | 241.0; 461.822; 592.813 | Tissue-specific numeric summary value |
| Stomach | FLOAT | 0% | 359.0; 103.532; 54.9343 | Tissue-specific numeric summary value |
| Testis | FLOAT | 0% | 361.0; 106.668; 45.7995 | Tissue-specific numeric summary value |
| Thyroid | FLOAT | 0% | 653.0; 275.07; 135.945 | Tissue-specific numeric summary value |
| Uterus | FLOAT | 0% | 142.0; 435.528; 192.626 | Tissue-specific numeric summary value |
| Vagina | FLOAT | 0% | 156.0; 344.532; 194.595 | Tissue-specific numeric summary value |
| Whole Blood | FLOAT | 0% | 755.0; 151.348; 119.277 | Tissue-specific numeric summary value |
| gene | TEXT | 0% | A1BG; A1CF; A2M | Gene symbol |

Because each row is a statistic for a gene and each tissue is currently a column, the preferred relational target is long form: gene + tissue + statistic_type + value.

The exact RNA-seq expression unit and all eight statistic_type values are not available from the supplied profiling evidence and require client confirmation.

---

# 3. Scientific and Business Meaning

## Gene-level association files

GENE.csv and Gene_N_snps_15_cl_0.csv contain gene-level model results across traits. They share the same central concepts: gene, trait, cluster, effect, significance score, z-score, and standard error.

The supplied GENE.csv adds WES-related measurements and cpu_time, indicating that it is an enriched or later-stage result relative to the smaller Gene_N_snps_15_cl_0.csv. This is a data-supported structural interpretation, not a confirmed client workflow definition.

## SNP/region file

raw_N_snps_15_cl_0.csv contains SNP-level results for the same analysis context. SNP identifiers and trait/cluster values provide the natural relationship back to a gene-region analysis.

PIP is consistent with a probability-like field because observed values fall between 0 and 1, but the exact modelling definitions of pi, k, scaled_k, psi, k_psi_bg, beta_std, beta/K, scaled_beta, and beta_hat_from_LD require the client or generating code.

## Proteomics

ALL_GENES_GTEx_Proteomics.csv is structurally a long-form gene/tissue measurement dataset. The exact biological measurement represented by value and the calculation of tissue_specificity are not supplied and must not be assumed from the filename alone.

## RNA-seq

ALL_GENES_GTEx_RNAseq.csv contains gene-level numeric summaries across named tissues. The source column named tissue appears to identify summary-statistic type rather than biological tissue. Exact units, normalization, and the full statistic catalogue require client clarification.

---

# 4. Data Quality Assessment

## Summary

| File | Missing data | Full-row duplicates | Malformed-width rows | Main issue |
|---|---|---:|---:|---|
| GENE.csv | WES_BETA/WES_SE/WES_zscore: 19 rows each | 0 | 0 | Optional WES fields |
| Gene_N_snps_15_cl_0.csv | None detected | 0 | 0 | Scientific definitions needed |
| raw_N_snps_15_cl_0.csv | position/standard_beta_hat/beta_hat/pval: 196 rows each | 0 | 0 | Systematic missing-value pattern |
| ALL_GENES_GTEx_Proteomics.csv | tissue_specificity: 65,407 rows | 128,549 | 0 | Large duplicate population |
| ALL_GENES_GTEx_RNAseq.csv | None detected | 0 | 0 | Wide structure; misleading source column name |

## Conversion risks

- position is represented as FLOAT in the CSV but should become BIGINT only when present and mathematically integral.
- N contains decimal values and should not be forced to BIGINT.
- blanks in numeric columns must map to SQL NULL.
- beta/K should be renamed beta_over_k in PostgreSQL.
- source column names should be normalized to snake_case target names.
- RNA-seq numeric values must retain floating-point precision and be interpreted with statistic_type.
- no permanent min/max constraint should be derived solely from observed file minima/maxima unless scientifically defined.

## Duplicate handling

Proteomics contains 128,549 exact duplicate rows. Initial ingestion should preserve source-lineage identity. Deduplication must be a client-approved transformation rather than an implicit loader behavior.

---

# 5. Unique Identifiers and Cross-Dataset Relationships

## Candidate source/business keys

### GENE.csv
Candidate logical key:

- gene
- trait
- cluster
- dataset version
- analysis stage/source

### Gene_N_snps_15_cl_0.csv
Candidate logical key:

- gene
- trait
- cluster
- dataset version
- analysis stage/source

### raw_N_snps_15_cl_0.csv
SNP alone is not unique.

Candidate logical key:

- gene/region analysis
- trait
- cluster
- SNP
- dataset version

### Proteomics
No safe natural unique key is currently proven because exact duplicate rows exist.

Use:

- technical PK
- source_file_id + source_row_number for immutable source identity

### RNA-seq
Proposed normalized key, pending confirmation of statistic_type semantics:

- dataset_version_id
- gene_id
- tissue_id
- statistic_type

## Relationships

Central reusable entities:

- gene
- phenotype/trait
- tissue
- variant/SNP
- dataset version
- source file

Relationship model:

gene
- has RNA-seq expression summaries by tissue
- has proteomics measurements by tissue
- has gene-trait analysis results
- participates in gene-region/SNP analysis

GENE.csv and Gene_N_snps_15_cl_0.csv share:
- Trait
- cluster
- genes
- beta_g
- scaled_bg
- cov_cluster
- Zscore
- StdErr
- Log_pvalue

raw_N_snps_15_cl_0.csv relates through trait, cluster, analysis context, and SNP.

RNA-seq and Proteomics can be bridged through gene and tissue after controlled identifier normalization.

Gene symbols are usable source join candidates but should not automatically be assumed to be globally stable canonical identifiers without a client-approved gene reference policy.

---

# 6. Proposed Target PostgreSQL Schema

This is a logical target design recommendation based on the supplied CSVs. It is not an Alembic migration and does not implement the database.

## Reference and provenance

### dataset
- dataset_id BIGINT/UUID PK
- name TEXT NOT NULL

### dataset_version
- dataset_version_id BIGINT/UUID PK
- dataset_id FK
- checksum/version metadata

### source_file
- source_file_id BIGINT/UUID PK
- dataset_version_id FK
- filename TEXT
- checksum TEXT
- size_bytes BIGINT
- source_record_count BIGINT

### gene
- gene_id BIGINT/UUID PK
- gene_symbol TEXT
- optional canonical external_gene_id when client policy is available

### phenotype
- phenotype_id BIGINT/UUID PK
- trait_code TEXT
- description TEXT NULL

### tissue
- tissue_id BIGINT/UUID PK
- tissue_name TEXT

### variant
- variant_id BIGINT/UUID PK
- snp_identifier TEXT
- genomic_position BIGINT NULL
- genome_build TEXT NULL until confirmed

## gene_trait_association

Recommended shared logical target for GENE.csv and Gene_N_snps_15_cl_0.csv while preserving source/analysis stage.

- gene_trait_association_id BIGINT PK
- gene_id FK
- phenotype_id FK
- cluster DOUBLE PRECISION
- mean_effect DOUBLE PRECISION NULL
- cov_cluster DOUBLE PRECISION
- beta_g DOUBLE PRECISION
- std_error DOUBLE PRECISION
- scaled_bg DOUBLE PRECISION
- log_pvalue DOUBLE PRECISION
- z_score DOUBLE PRECISION
- wes_beta DOUBLE PRECISION NULL
- wes_se DOUBLE PRECISION NULL
- wes_zscore DOUBLE PRECISION NULL
- cpu_time DOUBLE PRECISION NULL
- analysis_stage TEXT
- source_file_id FK
- dataset_version_id FK
- source_row_number BIGINT

Recommended provenance uniqueness:
- source_file_id + source_row_number

Do not collapse records from the two source files solely because their gene/trait/cluster values overlap.

## gene_region_variant_result

- region_variant_result_id BIGINT PK
- gene_id or region_analysis_id FK
- phenotype_id FK
- variant_id FK
- cluster DOUBLE PRECISION
- pi DOUBLE PRECISION
- genomic_position BIGINT NULL
- standard_beta_hat DOUBLE PRECISION NULL
- beta_hat DOUBLE PRECISION NULL
- k DOUBLE PRECISION
- scaled_k DOUBLE PRECISION
- psi DOUBLE PRECISION
- k_psi_bg DOUBLE PRECISION
- beta DOUBLE PRECISION
- beta_std DOUBLE PRECISION
- beta_over_k DOUBLE PRECISION
- scaled_beta DOUBLE PRECISION
- beta_hat_from_ld DOUBLE PRECISION
- std_error DOUBLE PRECISION
- effective_n DOUBLE PRECISION
- p_value DOUBLE PRECISION NULL
- pip DOUBLE PRECISION
- source_file_id FK
- dataset_version_id FK
- source_row_number BIGINT

## gene_proteomics_expression

- proteomics_expression_id BIGINT PK
- gene_id FK
- tissue_id FK
- value DOUBLE PRECISION
- tissue_specificity DOUBLE PRECISION NULL
- source_file_id FK
- dataset_version_id FK
- source_row_number BIGINT

Do not currently enforce uniqueness on gene + tissue + value + tissue_specificity.

## gene_rnaseq_expression_summary

Normalize the 54 tissue columns into long form:

- rnaseq_summary_id BIGINT PK
- gene_id FK
- tissue_id FK
- statistic_type TEXT
- value DOUBLE PRECISION
- source_file_id FK
- dataset_version_id FK
- source_row_number BIGINT

Proposed unique business constraint only after source semantics are confirmed:
- dataset_version_id + gene_id + tissue_id + statistic_type

## Index recommendations

- gene(gene_symbol)
- phenotype(trait_code)
- tissue(tissue_name)
- variant(snp_identifier)
- gene_trait_association(gene_id, phenotype_id)
- gene_trait_association(phenotype_id, gene_id)
- gene_region_variant_result(phenotype_id, variant_id)
- gene_region_variant_result(gene_id, phenotype_id)
- gene_rnaseq_expression_summary(gene_id, tissue_id)
- gene_rnaseq_expression_summary(tissue_id, gene_id)
- gene_proteomics_expression(gene_id, tissue_id)
- gene_proteomics_expression(tissue_id, gene_id)
- indexes on source_file_id and dataset_version_id for provenance queries

---

# 7. Validation and Transformation Requirements

## General
- enforce expected source column count
- trim incidental surrounding whitespace
- preserve original source value/record for traceability where supported
- normalize blank numeric fields to SQL NULL
- reject values that cannot be converted to the approved target type
- retain source_file_id, dataset_version_id, and source_row_number
- do not silently round scientific values
- normalize target column names to snake_case

## Gene
- require non-empty gene when source contract requires it
- preserve supplied symbol
- do not automatically uppercase/rewrite scientific identifiers without approved rule

## Trait
- map Trait to phenotype.trait_code
- unknown codes require a controlled policy rather than silently inventing canonical definitions

## SNP
- store as TEXT
- preserve supplied SNP identifier
- rs-style pattern can be checked as a warning/format rule, but non-rs values should not be rejected globally unless the client contract requires it

## Position
When present:
- must be numeric
- must be mathematically integral
- must be positive
- transform to BIGINT

Genome build must be recorded before cross-dataset coordinate joins are considered scientifically reliable.

## pval
When present:
- numeric
- 0 <= value <= 1

Missing pval currently occurs systematically and may be valid; missingness is not itself a rejection condition until clarified.

## PIP
- numeric
- expected range 0 to 1
- observed values satisfy this range

## N
- numeric
- positive
- decimals allowed
- target DOUBLE PRECISION or suitable NUMERIC

## WES fields
- nullable
- if one of WES_BETA/WES_SE/WES_zscore is present, consider a cross-field completeness rule only after confirming the source contract

## Proteomics
value:
- required numeric in the supplied file
- do not impose an assumed biological unit or non-negative constraint

tissue_specificity:
- nullable numeric
- observed -10 to 10 range should not become a permanent database check without scientific definition

duplicates:
- retain initially
- deduplicate only by explicit approved rule

## RNA-seq
- unpivot 54 tissue columns into tissue_id + statistic_type + value
- treat source tissue column as proposed statistic_type until confirmed
- preserve all numeric precision
- do not impose TPM/count-specific range rules until units are known

---

# 8. Large Dataset and Processing Considerations

## ALL_GENES_GTEx_Proteomics.csv

- approximately 49.7 MB
- 1,479,446 records
- long format
- should be streamed/chunked
- bulk/batched inserts required
- duplicate checks must not require loading the complete file in memory

A starting benchmark of approximately 10k-50k source rows per batch is reasonable for testing, but the production value should be determined empirically.

## ALL_GENES_GTEx_RNAseq.csv

- approximately 48.2 MB
- 132,904 source rows
- 56 columns
- wide structure
- normalizing 54 tissue measurement columns expands the target volume to roughly 7.18 million values

Required approach:
- stream/chunk source records
- unpivot one batch at a time
- avoid constructing the complete normalized dataset in memory
- batch PostgreSQL writes
- index according to actual query patterns

## Other CSVs

The three ACAP3 CSVs are small but should use the same mapping, validation, provenance, and rejection contract as the larger files.

---

# 9. Source-to-Target Mapping

## GENE.csv

| Source | Target |
|---|---|
| cluster | gene_trait_association.cluster |
| Trait | phenotype.trait_code / gene_trait_association.phenotype_id |
| genes | gene.gene_symbol / gene_trait_association.gene_id |
| mean_bg | gene_trait_association.mean_effect |
| cov_cluster | gene_trait_association.cov_cluster |
| beta_g | gene_trait_association.beta_g |
| StdErr | gene_trait_association.std_error |
| scaled_bg | gene_trait_association.scaled_bg |
| Log_pvalue | gene_trait_association.log_pvalue |
| Zscore | gene_trait_association.z_score |
| WES_BETA | gene_trait_association.wes_beta |
| WES_SE | gene_trait_association.wes_se |
| WES_zscore | gene_trait_association.wes_zscore |
| cpu_time | gene_trait_association.cpu_time or analysis-run provenance |

## Gene_N_snps_15_cl_0.csv

| Source | Target |
|---|---|
| Trait | phenotype.trait_code |
| cluster | gene_trait_association.cluster |
| Log_pvalue | gene_trait_association.log_pvalue |
| genes | gene.gene_symbol |
| beta_g | gene_trait_association.beta_g |
| scaled_bg | gene_trait_association.scaled_bg |
| mean_cluster | gene_trait_association.mean_effect |
| cov_cluster | gene_trait_association.cov_cluster |
| Zscore | gene_trait_association.z_score |
| StdErr | gene_trait_association.std_error |

## raw_N_snps_15_cl_0.csv

| Source | Target |
|---|---|
| Trait | phenotype.trait_code |
| cluster | gene_region_variant_result.cluster |
| pi | gene_region_variant_result.pi |
| SNP | variant.snp_identifier |
| position | variant.genomic_position / result genomic_position |
| standard_beta_hat | gene_region_variant_result.standard_beta_hat |
| beta_hat | gene_region_variant_result.beta_hat |
| k | gene_region_variant_result.k |
| scaled_k | gene_region_variant_result.scaled_k |
| psi | gene_region_variant_result.psi |
| k_psi_bg | gene_region_variant_result.k_psi_bg |
| beta | gene_region_variant_result.beta |
| beta_std | gene_region_variant_result.beta_std |
| beta/K | gene_region_variant_result.beta_over_k |
| scaled_beta | gene_region_variant_result.scaled_beta |
| beta_hat_from_LD | gene_region_variant_result.beta_hat_from_ld |
| StdErr | gene_region_variant_result.std_error |
| N | gene_region_variant_result.effective_n |
| pval | gene_region_variant_result.p_value |
| PIP | gene_region_variant_result.pip |

## ALL_GENES_GTEx_Proteomics.csv

| Source | Target |
|---|---|
| gene | gene.gene_symbol / gene_proteomics_expression.gene_id |
| tissue | tissue.tissue_name / gene_proteomics_expression.tissue_id |
| value | gene_proteomics_expression.value |
| tissue_specificity | gene_proteomics_expression.tissue_specificity |

## ALL_GENES_GTEx_RNAseq.csv

Source:
- gene
- statistic-like source tissue field
- 54 tissue columns

Target:
- gene.gene_symbol / gene_id
- tissue.tissue_name / tissue_id
- gene_rnaseq_expression_summary.statistic_type
- gene_rnaseq_expression_summary.value

Each wide tissue value becomes one long-form target record associated with its source row and dataset version.

---

# 10. Client Clarification Questions

The following questions should be resolved before final physical schema/migration approval:

1. What exactly does Log_pvalue represent?
2. What are the definitions of pi, k, scaled_k, psi, k_psi_bg, beta/K, scaled_beta, and beta_hat_from_LD?
3. Is N an effective sample size, and are decimal values expected?
4. Why are position, standard_beta_hat, beta_hat, and pval missing together for 196 SNP/trait records?
5. Which genome build applies to genomic position?
6. What units and normalization are used in ALL_GENES_GTEx_RNAseq.csv?
7. Does the RNA-seq source column named tissue actually represent summary-statistic type?
8. What are all eight values and definitions for that RNA-seq statistic column?
9. What exactly does Proteomics value represent and how is it normalized?
10. How is tissue_specificity calculated?
11. Should the 128,549 exact duplicate Proteomics rows be retained, grouped, or deduplicated?
12. Are df_table_demo_enrich.csv and geneEffect_bottom_line.csv still expected, or were they omitted/renamed?
13. What canonical gene identifier policy should be used for cross-dataset joins if symbols differ or change?

---

# 11. Investigation Summary and Recommendations

## Key findings

- Five CSV files were actually supplied and all five were profiled.
- Gene_Info, Huge, ldsc, and Sample_Data do not contribute CSV files in the supplied package.
- GENE.csv and Gene_N_snps_15_cl_0.csv are closely related gene/trait result structures.
- raw_N_snps_15_cl_0.csv contains SNP/trait result data and a systematic four-field missing-value pattern.
- Proteomics is the largest CSV by row count and contains 128,549 exact duplicate rows.
- RNA-seq is wide and should preferably be normalized to long gene/tissue/statistic form for PostgreSQL.
- Scientific definitions, not basic parsing, are now the major unresolved items.
- The final database should use typed scientific domain tables rather than one generic record table.
- All result tables should retain source_file_id, dataset_version_id, and source_row_number.

## Recommended handoff to implementation

1. Confirm the client questions above.
2. Freeze the approved source-to-target data dictionary.
3. Mayur/database owner can use the confirmed design to implement physical models and migrations.
4. Mapping/validation owner can implement deterministic conversions and reason codes.
5. Batch-persistence owner can use the large-file requirements for bounded-memory writing.
6. QA should verify row counts, duplicate behavior, null handling, cross-file provenance, and normalized RNA-seq output.

---

# 12. Acceptance Criteria Status

| Acceptance criterion | Status |
|---|---|
| All available client CSVs inspected and documented | COMPLETE |
| Every available CSV attribute has inferred type/descriptive information | COMPLETE |
| Missing/null/duplicate/type-conversion risks identified | COMPLETE |
| Candidate identifiers and relationships documented | COMPLETE |
| Proposed typed PostgreSQL logical schema prepared | COMPLETE |
| Validation/transformation requirements prepared | COMPLETE |
| Source-to-target mapping prepared | COMPLETE |
| Large CSV processing considerations documented | COMPLETE |
| Scientific uncertainties/client questions documented | COMPLETE |
| Findings prepared for team handoff | COMPLETE |
| df_table_demo_enrich.csv investigated | NOT POSSIBLE — NOT SUPPLIED |
| geneEffect_bottom_line.csv investigated | NOT POSSIBLE — NOT SUPPLIED |

## Final outcome

For the CSV files actually supplied across the five client dataset groups, the investigation is complete and provides sufficient evidence for the team to proceed to client clarification and subsequent typed-schema implementation.

No ingestion-pipeline code, Alembic migration, database implementation, or Google Drive integration is included in this investigation.
