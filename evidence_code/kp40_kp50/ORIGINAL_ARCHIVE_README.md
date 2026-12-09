# First-stage timing evidence for KP40 and KP50

Diagnostic results for Axioms manuscript 4723891. Times in the historical stage tables are solver wall durations summed over both workers. They are distinct from whole-run elapsed time and from the newly measured process CPU time.

## Archival findings

| Case, two workers | Sequential first stage, s | Aggregation first stage, s | Sequential final stages, s | Aggregated final stage, s |
| --- | ---: | ---: | ---: | ---: |
| KP40, 973 matched subproblems | 130.24 | 370.74 | 154.83 | 307.32 |
| KP50, 1,015 matched subproblems | 189.10 | 285.57 | 209.60 | 191.61 |

Each instance had the same outcome and the same first-stage branch-and-bound node count on every matched subproblem. The first stage used the same objective and bounds across methods on each key. KP40's first stage accounts for 240.51 s of the 392.99 s solver-time increase. KP50's first stage added 96.47 s while the final block saved 17.99 s. KP50's search-completion time was 203.92 s for sequential optimization and 244.32 s for final-two-stage aggregation. Its five earlier diagnostic repeats at two workers had a median elapsed ratio of 0.791 in the follow-up series. The previous KP40 replays gave elapsed ratios of 0.839 and 0.825. These ratios summarize the corresponding recorded series.

The archived calls were attributed to oracle regions using consecutive call records, exact recorded time and node totals, and consistent timestamps. The analysis approximates each first-call interval by subtracting the measured solver duration from its worker log timestamp. The log timestamp is written just after the solve and its lightweight checks. A first-stage call is flagged when its duration is at least twice that of the matched sequential call and its excess is at least 0.10 s. In each one-second window, the analysis measures the fraction of each worker's active first-stage time occupied by flagged calls. Windows enter the comparison when each worker has at least 0.25 s of first-stage activity.

For KP40 the two workers' flagged fractions had a Pearson correlation of 0.783 across 236 overlapping windows. Circularly shifting one worker's timeline while preserving its activity pattern gave a descriptive 95th-percentile reference correlation of 0.152. For KP50 the observed correlation was −0.433 across 232 overlapping windows. Circular shifts are a descriptive alignment check since the temporal series may be nonstationary. The KP40 result supports a time-local factor affecting both workers. The stage totals alone establish neither the identity of that factor nor a shared explanation for KP50.

## Controlled KP40 first-stage experiment

The experiment reused 42 archived regions from the earlier profiling design, including six infeasible controls. It compared a fresh model, a model that retained the sequential solve history, and a model that retained the aggregation solve history. It used the bundled HiGHS 1.8.0 in SciPy 1.17.0 and the original backend options, including the unchanged default seed. Six blocks balanced the order of the six settings. For each block the same two fixed streams ran serially and concurrently on distinct CPU cores, preserving each stream's antecedent regions across settings. The total was 1,512 first-stage calls. Every first-stage optimum value or infeasibility outcome agreed with the archived result. Persistent histories also reproduced the complete oracle outcome.

The primary comparison includes 206 matched feasible case-repetition units after excluding each stream's first call, which has no antecedent.

| Comparison | Median first-stage wall ratio | Median first-stage CPU ratio | Equal LP iterations and equal nodes |
| --- | ---: | ---: | ---: |
| Aggregation history / sequential history, one active worker | 1.012 | 1.011 | 206/206 |
| Aggregation history / sequential history, two active workers | 1.000 | 1.000 | 206/206 |
| Two / one active worker with aggregation history | 1.004 | 1.005 | 206/206 |

This controlled experiment gave no comparable slowdown from the tested solver histories or concurrency setting. The historical traces lack CPU-throttling counters, and the replay samples only part of the original call history. These observations leave the cause of the historical first-stage slowdown unresolved.

## Other benchmarks

Among 255 instance–worker cells in the repeated 85-instance panel, 15 had a median paired elapsed-time ratio above one. The largest median was 1.096 (KP_p-4_n-10_ins-8, two workers). The largest individual repeated ratio was 1.980 (KP_p-4_n-10_ins-5, four workers, repetition 3). This was a subsecond comparison from 0.453 to 0.897 s, and the cell median was 0.932. Among the original 255 single-run main-panel comparisons, the largest ratio was 1.972 (AP_p-3_n-5_ins-1, two workers). Its later median paired ratio was 0.956. These are overall elapsed-time observations and do not establish the first-stage mechanism for those members of the main panel.

## Reproduction and source files

Run `OPENBLAS_NUM_THREADS=1 python analyze_first_stage.py` and `OPENBLAS_NUM_THREADS=1 python compare_other_problems.py` to regenerate the tables from the included data without solving. The exact source paths and checksums for the S2 extracts are in `other_inputs/source_manifest.json`.

To collect fresh measurements, use `python measure_first_stage.py --output fresh_measurements` on Linux under Python 3.12 with NumPy 2.3.5 and SciPy 1.17.0. The controlled analysis reads `measurements/` by default. Run it on a separate working copy with the fresh measurements at that path. The archived runs in `prior/` supply the fixed KP40 sample, archived timing inputs, and checksum-matched model and solver code.
