# Supplementary S1, v18: Reproducibility code

For **Reducing MILP Calls in Exact Pareto Enumeration through Lexicographic Objective Aggregation**,
Axioms manuscript 4723891.

This is the integrated release: it preserves v16 and includes all three formerly separate verification
and diagnostics archives. Start with [INTEGRATED_EVIDENCE_GUIDE.md](INTEGRATED_EVIDENCE_GUIDE.md).
The other half of this release is [Supplementary S2](../Supplementary_S2/README.md).

From the sibling `Supplementary_S1` directory:

```bash
python -m pip install -r requirements_v18.txt
python reproduce_all.py all --results ../Supplementary_S2 --out ../../axioms_v18_reproduction
```

All three intact evidence archives are in S2 at `additional_evidence/archives/`; their complete Python
sources are also in S1 at `evidence_code/`. No separate diagnostics package is needed.
The original experiments and results are preserved. This command verifies/reconstructs existing
results without running optimization. The output directory must be new and outside S1 and S2.

See `provenance/table_reproduction_map.csv` for coverage and `provenance/integrated_evidence.json`
for source identities. The original Notes 1-7 and historical instructions follow unchanged in scope.

---

## Original study instructions, retained for context

# Supplementary S1 Reproducibility code

Code accompanying *Reducing MILP Calls in Exact Pareto Enumeration through Lexicographic Objective Aggregation*.

This repository contains code and execution instructions. Inputs, complete reference sets where available, run results, checkpoint records, supporting notes, and audit outputs are in [Supplementary S2](../Supplementary_S2/README.md). Extract the two distributions as sibling directories named `Supplementary_S1` and `Supplementary_S2`, or supply `--results /path/to/Supplementary_S2` explicitly. The root README and `reproduce.py` are the publication entry points; older instructions under `archive_code/` document their original snapshots.

## Method names

In the manuscript, **Sequential** solves the lexicographic stages in order. **Final-two-stage aggregation** combines the last two stages in one MILP. The command-line options for these configurations are `standard` and `eren-ildo`, respectively. The stored keys `standard` or `seq` denote sequential optimization. The keys `block2` or `pair` denote final-two-stage aggregation. Section 3.3 of the article gives the two implementation steps.

## Installation

Use Linux for solver execution and CPU-affinity controls. The original publication checks used Python 3.12.14. The record verification and numerical analysis also run with Python 3.12.16. An isolated environment is recommended:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

NumPy 2.3.5 and SciPy 1.17.0 match the recorded software versions. SciPy supplies the HiGHS backend used by the code; standalone `highspy` is not required. Matplotlib 3.10.8 is used for optional figure regeneration.

## Verify the archived results

From this directory, use a **new output directory outside both repositories** for each command:

```bash
python reproduce.py verify --results ../Supplementary_S2 --out ../../verify_output
```

This checks both publication manifests, restores source-byte identities after decompression, verifies the 510 main-panel terminals against 85 reference sets, and audits all 612 primary records. The complete-record audit also checks 41,614 binary witnesses in the fixed-budget and larger-input cohorts, call identities, the four time-limited twelve-city TSP journals, and all 265 fully completed method pairs. It reads archived results without running optimization.

## Reproduce the primary statistical analysis

```bash
python reproduce.py analyze --results ../Supplementary_S2 --out ../../analysis_output
python reproduce.py analyze --results ../Supplementary_S2 --out ../../analysis_with_figures --figures
```

The original verification reproduced all nine CSVs byte for byte. The publication command compares regenerated tables with those frozen outputs. It checks file and column names, row order, identifiers, counts, categories and missing values exactly. Continuous quantities must be finite and satisfy `math.isclose` with relative tolerance 1e-12 and absolute tolerance 1e-15. The report `analysis_comparison.json` gives both file hashes, byte identity and the largest absolute numerical discrepancy in each table. A difference outside these rules stops verification. The bootstrap uses 50,000 resamples and master seed 20261018. Both commands read archived data without optimization.

The optional plots include the solver-time coordinates for Figure 2 (`Figure_solver_EN.png`). To draw the 600 dpi manuscript Figure 2 from the paired measurements, run `python plot_solver_elapsed.py --results ../Supplementary_S2 --out Figure_2.png`. The three manuscript images are in S2 under `figures/manuscript/`. The reproducibility supplement generates the published Figure 1, and `plot_tsp12_progress.py` generates Figure 3. The archived plotting script also writes two historical visualizations.

## Validate solver-state handling

```bash
python reproduce.py test --results ../Supplementary_S2 --out ../../status_tests
python reproduce.py test --results ../Supplementary_S2 --out ../../status_and_regression_tests --smoke
```

The unit suite covers 99 solver-state scenarios in ten test methods. `--smoke` additionally runs eight small regression executions and two injected worker failures. Validation results remain separate from primary benchmark timings.

## Prepare or execute an original main-panel instance

```bash
python reproduce.py prepare --instance AP_p-3_n-5_ins-1 --method eren-ildo --workers 1 --out ../../prepared_ap
```

Choose the exact identifier from `Supplementary_S2/archive_code_data/BASE_V08/legacy_V07_primary_panel/metadata/BENCHMARK_MANIFEST_85.csv`. Preparation stages the recorded runner, validated core, original input, reference, and schedule. Add `--execute` to run the prepared instance. The checked implementation is used for new runs; historical terminal records and primary tables remain frozen. The preparation report lists the recorded versions and timing protocol. The archived general-purpose reproduction scripts are retained for provenance; use this entry point for publication analysis.

## Run a JSON-format instance

`Supplementary_S2/tables/input_registry.csv` identifies the JSON input files. Use `run` for the additional fixed-budget and larger cases; use `prepare` for the original 85-input main panel, whose recorded models and schedules are staged together.

```bash
python reproduce.py run --instance KP_p3_n50_ins1 --method eren-ildo --workers 1 --budget 1200 --checkpoints 300,600,900,1200 --out ../../kp50_run
python reproduce.py run --instance TSP3-40-1 --method standard --workers 1 --budget 1800 --checkpoints 600,1200,1800 --out ../../tsp40_run
```

Alternatively provide `--input /path/to/input.json`. Methods are `standard` and `eren-ildo`; `block2` is an accepted archival alias for final-two-stage aggregation. Use 1, 2, or 4 workers and at least one additional allowed CPU for coordination. Registered performance schedules are 1200 s with 300/600/900/1200 s checkpoints and 1800 s with 600/1200/1800 s checkpoints. A custom budget requires `--qa` and is marked as a software test.

The runner requires an optimal solver status at every optimization stage before accepting an oracle solution. Only proven first-stage infeasibility closes an empty region. Worker errors propagate as `ERROR`. `SEARCH_COMPLETED` means enumeration completed; `RIGHT_CENSORED` means the overall cap was reached. In the latter case, reported images are accepted solutions found by the deadline, while complete-front enumeration remains unproved.

## Source provenance

`src/` contains the portable checked core and family runner. `provenance/portable_source_mapping.csv` records the original and distributed source hashes. Adaptations concern the local import root, acceptance of both registered checkpoint schedules, and the publication protocol label; search and model logic are preserved. `archive_code/` and `archive_support_tools/` retain historical code and software-test sources. Development-version strings in these archives identify provenance rather than additional methods.

`provenance/code_snapshot_index.csv` maps the distributed source files to S1 and S2 for verification and reproduction. New publication hashes are in `MANIFEST_SHA256.json`. Original input and terminal bytes are preserved; large records in S2 use lossless gzip compression. Supporting scope and measurement details are in S2, Notes 1–6. Third-party full-text articles are not redistributed.

## Supplementary timing-series audit

`revision_timing.py` validates the completed V3 timing ZIPs supplied in S2. It uses the hash-pinned 40/32/13 protocol, base plan and priority file in `revision_timing/`. It reads archives and produces CSV files without running optimization. It requires Python 3.12 and uses only the standard library.

```bash
python revision_timing.py ../Supplementary_S2/revision_timing/archives/*.zip \
  --hard-archives ../Supplementary_S2/revision_timing/hard_repeat_archives/*.zip \
  --out ../../revision_timing_output
```

Select one complete archive per instance. The two methods are compared at the same worker level and repetition within each instance. The program checks the exact primary schedule, completed status, source identity, both reference checks and matched method settings. The resulting CSVs include the source identifiers used by the verifier. The S2 timing tables present the analytical fields and retain the original measurements and ratios. The two optional hard-repeat examples use agreement on recorded response maps and objective sets and have a separate output table.

The complete S2 distribution verifies 85 instances, 3,594 runs and 1,797 matched pairs. The coverage CSV identifies the 40 ten-repeat, 32 five-repeat and 13 three-repeat cases. The verifier checks observed method order using recorded start timestamps. The group-outcome CSV reports method-first counts and counts of median ratios below one and observed ratio ranges that straddle one, by repetition group and worker level. The historical analysis can still be checked with the original `reproduce.py verify` and `reproduce.py analyze` commands.

## Figure 3 and software license

From the S1 directory, use the S2 versioned archive to recreate the TSP3-12-1 figure.

```bash
python plot_tsp12_progress.py --results ../Supplementary_S2 --out ../../figure_3
```

The script reads four measured journals and saves the checkpoint CSV, PNG and PDF. The authors’ software is available under the MIT license. See `LICENSE` and `LICENSE_SCOPE.md`.


## Integrated release validation

The completed v18 verification report and logs are in `Supplementary_S2/provenance/v18_validation/`. The primary records, nine primary analysis CSVs, 85-instance repeated-timing series and all three integrated evidence archives were checked. No optimization runs were started.
