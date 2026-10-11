# W10-PAL-04.6 – Typed Persistence Benchmark Evidence

## Purpose

This document records the Week 10 large-file baseline for Pallavi's typed
batch persistence work.

The benchmark validates:

- bounded batch processing;
- typed accepted-record staging;
- rejected-record staging;
- batch count reconciliation;
- transactional rollback;
- checkpoint-safe retry/resume behaviour;
- reproducible large-file processing evidence.

## Benchmark scope

This is currently a **service-layer typed persistence baseline**.

It exercises:

1. TSV streaming ingestion;
2. schema-driven typed conversion;
3. `TypedBatchRecord` and `RejectedBatchRecord`;
4. `RepositoryTypedBatchWriter`;
5. transactional batch coordination;
6. batch count reconciliation;
7. injected transaction failure;
8. rollback;
9. resume from the last committed batch.

The benchmark uses a transaction-aware in-memory repository implementation
because the final Week 10 PostgreSQL typed-target repository and physical
target schema are owned by the corresponding database integration work and
were not yet available when this baseline was produced.

Therefore, the throughput figure below should not be interpreted as final
PostgreSQL typed-table insert throughput.

## Reproduction command

Run from the `backend` directory:

```bash
PYTHONPATH=. \
PALLAVI_W10_TARGET_MB=100 \
PALLAVI_W10_BATCH_SIZE=1000 \
PALLAVI_W10_FAIL_BATCH=3 \
python ../qa/pallavi_w10_typed_persistence_benchmark.py


```

## Environment

- Benchmark format: TSV
- Target fixture size: 100 MiB
- Configured batch size: 1,000 records
- Injected failure batch: 3
- Deterministic rejection interval: every 10,000th record
- Memory measurement: Python tracemalloc

## 100 MiB baseline result

| Metric | Result |
|---|---:|
| File size | 100.08 MiB |
| Record count | 4,029,999 |
| Batch size limit | 1,000 |
| Maximum observed batch | 1,000 |
| Final batch number | 4,030 |
| Accepted / typed inserted | 4,029,597 |
| Rejected | 402 |
| Processed reconciliation | 4,029,999 |
| Processing + retry time | 132.56 seconds |
| Throughput | 0.75 MiB/s |
| Peak traced Python memory | 1.74 MiB |
| Committed batches | 4,030 |
| Rollbacks | 1 |
| Injected failure batch | 3 |
| Last committed batch before retry | 2 |
| Resume batch | 3 |
| Bounded-memory batch check | PASS |
| Retry / rollback check | PASS |

## Count reconciliation

The benchmark produced:

accepted = 4,029,597
rejected = 402
processed = 4,029,999
typed_inserted = 4,029,597

The Week 10 reconciliation rules hold:

processed = accepted + rejected
4,029,999 = 4,029,597 + 402

typed_inserted = accepted
4,029,597 = 4,029,597

## Transaction failure and retry evidence

Injected failure batch: 3
Last committed batch before retry: 2
Rollbacks: 1
Resume batch: 3
Retry/rollback check: PASS

This confirms that the failed batch was rolled back and processing resumed from the last safe checkpoint.

## Bounded-memory evidence

Batch size limit: 1,000
Maximum observed batch: 1,000
Peak traced Python memory: 1.74 MiB
Bounded-memory batch check: PASS

A 5 MiB smoke run recorded 1.73 MiB peak traced Python memory, while the 100 MiB run recorded 1.74 MiB. This supports bounded batch-processing behaviour as input size increased.

## Supporting implementation

- backend/app/services/typed_batch_writer_contract.py
- backend/app/services/typed_batch_writer_service.py
- backend/app/services/typed_batch_transaction_service.py
- backend/app/services/batch_count_reconciliation.py
- qa/pallavi_w10_typed_persistence_benchmark.py

## Regression evidence

The combined Week 10 and existing persistence/checkpoint regression suite completed successfully:

66 passed

This covered the typed writer contract, batched inserts, transactional batches, count reconciliation, existing batch persistence, checkpoint behaviour and checkpoint resume behaviour.

## Limitation and next integration step

This benchmark validates the Week 10 typed-persistence service layer and its transactional behaviour.

It does not yet measure final PostgreSQL typed-target insert throughput because the final physical typed-target repository and target schema were not integrated into this benchmark when the baseline was produced.

Once the final PostgreSQL repository is available, a separate database-backed benchmark should measure actual insert throughput, transaction cost, index and constraint overhead, physical typed-table behaviour, and database-backed retry/resume behaviour.

The current result should be retained as the reproducible service-layer baseline for comparison with the later PostgreSQL-backed run.
