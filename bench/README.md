# Benchmarks

Every benchmark reports the machine (`os.cpu_count()`), the base each speedup is
measured against, and the median of 3 runs.

| Stage | Question | Script | Status |
| --- | --- | --- | --- |
| Ingest | Sequential vs. threads vs. async downloads | `bench_ingest.py` | week 2 |
| Morphology | Python loop vs. vectorized shapely | `bench_morphology.py` | week 2 |
| Segmentation | T(1), T(2), T(4), T(8) with a process pool | `bench_segment.py` | week 3 |
| API | Requests/s at K = 1, 2, 4 prefork workers | `bench_api.py` | week 4 |

`python -m sitio ingest ...` already writes a Gantt trace of every download to
`bench/traces/` (one JSON event per task: start, end, status).

Results go in `results.md`.
