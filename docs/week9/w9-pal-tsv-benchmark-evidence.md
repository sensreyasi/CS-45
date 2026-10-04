# W9-PAL — TSV Large-File Processing Evidence

## Owner

Pallavi

## Purpose

This benchmark verifies that TSV files can be processed using the
existing bounded-batch ingestion pipeline without loading the complete
dataset into one in-memory record collection.

The benchmark uses the same processing path as the application:

`process_file(..., source_format="tsv")`

with a configured batch size of 1,000 records.

## Test dataset

A synthetic TSV dataset was generated outside the repository in the
system temporary directory.

- File size: 100.08 MB
- Data rows: 4,029,999
- Columns:
  - variant_id
  - chromosome
  - position
  - p_value
- Batch-size limit: 1,000 records

The generated benchmark dataset is not committed to Git.

## Performance run

The performance run was executed without Python allocation tracing.

Results:

- File size: 100.08 MB
- Processed rows: 4,029,999
- Accepted rows: 4,029,999
- Rejected rows: 0
- Completed batches: 4,030
- Maximum observed batch: 1,000 records
- Processing time: 10.94 seconds
- Throughput: 9.15 MB/s
- Bounded batch check: PASS

The maximum observed batch did not exceed the configured limit of
1,000 records.

## Memory-instrumented run

A separate run was performed with Python `tracemalloc` enabled to
observe Python allocation behaviour during processing.

Results:

- File size: 100.08 MB
- Processed rows: 4,029,999
- Maximum observed batch: 1,000 records
- Peak traced Python memory: 1.51 MB
- Bounded batch check: PASS

`tracemalloc` measures traced Python allocations and is not a
measurement of total operating-system process memory.

The tracing run took substantially longer than the normal performance
run, so its elapsed time is not used as the representative processing
performance result.

## Conclusion

The benchmark processed more than four million TSV records from a
100 MB file while maintaining the configured 1,000-record batch
boundary.

This provides evidence that TSV processing follows the existing
bounded-processing architecture rather than materialising the entire
dataset as one record list.

The normal performance run completed in 10.94 seconds at approximately
9.15 MB/s on the test machine.
