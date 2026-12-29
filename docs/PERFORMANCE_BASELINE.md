# Performance baseline

Date: December 28, 2026.

These numbers come from this machine only. They are not a result for an 8 GB
laptop or any other machine.

## Machine

- CPU: Intel Core i5-14450HX
- Logical CPUs: 16
- Memory: 24 GB installed (23.6 GiB reported by Windows)
- Operating system: Windows 11 (AMD64)
- Python: 3.12.10
- Benchmark script: `scripts/benchmark.py`
- Database: SQLite, local file, WAL mode enabled by the application

## Method

Each timing was run 3 times. Each run used a fresh database file. The script
used `time.perf_counter()` and reported the middle value and the range
(maximum minus minimum). The benchmark:

1. Removed any old database files.
2. Measured the time to call `create_server(..., port=0)`, which opens the
   database and starts the service.
3. Seeded one user and one project, then raised the plan limit to 1,000,000
   operations per month so the bulk run was not blocked.
4. Measured one simple operation end to end: create one execution and run it.
5. Measured writing 1,000 operations: create and run 1,000 executions.
6. Measured reading 1,000 operations: list 1,000 executions.
7. Recorded the database file size after the 1,000 operations.
8. Measured `inqoris doctor --db <path>` as a subprocess, 3 times.

Peak memory is the peak working set of the benchmark process, read with
PowerShell `Get-Process ... PeakWorkingSet64`.

## Results

| Measurement | Middle | Range (min to max) |
| --- | ---: | ---: |
| Open database and service | 0.336966 s | 0.030477 s (0.331070 to 0.361547) |
| Single simple operation end to end | 0.005797 s | 0.001228 s (0.005703 to 0.006930) |
| Write 1,000 operations | 6.017142 s | 0.031973 s (5.987499 to 6.019472) |
| Read 1,000 operations | 0.023546 s | 0.011565 s (0.022666 to 0.034231) |
| Write plus read 1,000 operations | 6.040688 s | 0.043538 s (6.010166 to 6.053703) |
| Database file size after 1,000 operations | 8,114,176 bytes (7.74 MiB) | 49,152 bytes (8,093,696 to 8,142,848) |
| `inqoris doctor` | 0.470299 s | 0.050997 s (0.451501 to 0.502498) |
| Peak memory of benchmark process | 57,589,760 bytes (54.9 MiB) | not repeated separately |

## Notes

- The bulk write time is dominated by running 1,000 executions, not by the
  database write alone.
- Reading 1,000 executions is much faster than writing them.
- The database file size includes the effects of 1,000 execution rows and
  their results.
- `inqoris doctor` returned "ready" on all 3 runs.
PY
## Round 138 measurements

- Idle CPU over 60 seconds: 0.026 percent of one core, 0.0016 percent of all cores.
- Throughput, 2 concurrent operations: 0.022 to 0.026 seconds wall time, about 78 to 90 operations per second.
- Throughput, 4 concurrent operations: 0.064 to 0.200 seconds wall time, about 20 to 62 operations per second.
- Clean shutdown duration: 0.515 to 0.520 seconds.
- Worker pickup latency: not measured; workflow executions run synchronously.
