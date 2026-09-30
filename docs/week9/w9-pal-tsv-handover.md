# W9-PAL — TSV Processing Handover

## Owner

Pallavi

## Week 9 objective

Extend the ingestion pipeline to support TSV as a first-class input
format while preserving the existing streaming, bounded-processing,
checkpoint, security, provenance, and cross-format behaviour.

## Completed work

TSV support was implemented across the ingestion path.

The work includes:

- streaming TSV record reading
- UTF-8 TSV handling
- tab-delimited parsing
- malformed-row rejection
- quoted-tab handling
- blank-line handling
- bounded batch processing
- checkpoint-compatible processing
- CSV/JSON/NDJSON/TSV cross-format regression coverage
- reusable TSV fixtures
- secure TSV upload recognition
- TSV MIME-type validation
- secure raw storage support
- async upload source-format detection
- TSV provenance support
- API-level TSV upload coverage
- large-file TSV processing benchmark

## Processing behaviour

TSV files use the existing bounded processing architecture.

The reader yields records incrementally rather than returning the
entire file as a list.

TSV records are passed through the same `process_file` pipeline used by
the other supported formats.

The configured batch-size boundary remains enforced, and checkpoint
progress continues to use processed batch/record positions.

## Secure upload behaviour

The upload pipeline now recognises `.tsv` files as source format
`tsv`.

Accepted TSV content types include:

- `text/tab-separated-values`
- `text/tsv`
- `text/plain`

`application/octet-stream` is not generally accepted for TSV.

This keeps TSV intake narrower than the guarded NDJSON octet-stream
fallback introduced separately in Week 8.

## Provenance

TSV is now accepted by the provenance layer as:

`source_format = "tsv"`

The API-level upload flow therefore preserves TSV format information
through upload, storage, job creation and provenance attachment.

## Regression evidence

The combined Week 9/API/upload/provenance regression run completed
successfully:

`137 passed`

The complete API suite after TSV integration completed successfully:

`22 passed`

The dedicated Week 9 TSV processing suite completed successfully:

`33 passed`

The provenance suite including TSV coverage completed successfully:

`5 passed`

Ruff checks also passed for the modified implementation and test files.

## Large-file benchmark

A synthetic TSV file was generated outside the Git repository and
processed through the real bounded `process_file` path.

Benchmark dataset:

- File size: 100.08 MB
- Data rows: 4,029,999
- Batch-size limit: 1,000

Performance-only run:

- Processed rows: 4,029,999
- Accepted rows: 4,029,999
- Rejected rows: 0
- Completed batches: 4,030
- Maximum observed batch: 1,000
- Processing time: 10.94 seconds
- Throughput: 9.15 MB/s
- Bounded batch check: PASS

A separate memory-instrumented run recorded:

- Peak traced Python memory: 1.51 MB
- Maximum observed batch: 1,000
- Bounded batch check: PASS

The memory figure represents Python allocations observed by
`tracemalloc`; it is not total operating-system process memory.

## Key commits

- `f1a5e8e` — W9-PAL-03.1: add streaming TSV reader
- `0f4f377` — W9-PAL-03.2: integrate TSV bounded processing
- `3f03e70` — W9-PAL-03.5: add TSV fixture and cross-format regression coverage
- `552bb69` — W9-PAL-03.3: integrate TSV secure upload and provenance
- `09149c0` — W9-PAL-03.4: add TSV large-file benchmark evidence

## Integration notes

The branch was updated with current `main` during development before
the final TSV integration work.

Existing CSV, JSON and NDJSON behaviour remained covered by regression
tests after the TSV changes.

The TSV work does not introduce a separate processing architecture.
It extends the existing ingestion pipeline so TSV follows the same
bounded-processing and checkpoint model as the other supported
formats.

## Handover status

The Pallavi Week 9 TSV processing scope is ready for code review and
integration.

The generated 100 MB benchmark dataset is intentionally not committed
to Git. The reproducible benchmark script and benchmark evidence are
included in the repository.
