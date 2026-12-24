# Axioms 4723891 · Supplementary S1

[Supporting notes and Tables S2/1–S2/11 in Supplementary S2](https://github.com/AhmetCihanDuzce/ERENILDO-S2)

## Scope of the evidence

Supplementary S1 contains code and Supplementary S2 contains records, results and Notes S2/1–S2/8. The main manuscript analysis uses existing measurements. This release covers only the experiments reported in the manuscript.

The manuscript compares sequential optimization with final-two-stage aggregation in the same basic PEA controller. Both solver configurations use HiGHS. The comparison isolates the oracle change within each configuration. The absolute runtimes cannot be compared directly with those of state-of-the-art PEA implementations.

Tables 6–7 and Figures 2–3 use 3,594 completed runs matching the reference sets, grouped into 1,797 matched pairs and 255 instance–worker cells. The older single-run exhibits remain in S2 under `revision_timing/archival_timing_summaries/`. The two timing series are analyzed separately. See `provenance/table_reproduction_map.csv` and Note S2/8, Table S2/11, for the current numbering and sources.

## Manuscript numbering and archived filenames

The scripts retain their original output filenames. In S2, the repeated timing files are in `revision_timing/primary_timing_results/`.

| Manuscript | File in S2 |
| --- | --- |
| Table 6 | `table5.csv` |
| Table 7 | `table6.csv` |
| Figure 2 | `Figure_1_Repeated_Timing.png` and `.pdf` |
| Figure 3 | `Figure_2_Repeated_Timing.png` and `.pdf` |

For Figure 1, `plot_tsp12_progress.py` reproduces the checkpoint series in `tables/tsp12_progress_checkpoints.csv` and writes `Figure_3_TSP3-12-1_Progress` in PNG and PDF formats. The manuscript places the label 219 slightly lower. The checkpoint values are unchanged.

## Verify both archives and reproduce the primary timing results

Use the two complete ZIP files. Extract them into a fresh parent directory as siblings named `Supplementary_S1` and `Supplementary_S2`. Alternatively, export the matching release commits from Git. In an empty parent directory on a POSIX system, substitute the clone paths below after checking out the desired revisions.

```bash
mkdir Supplementary_S1 Supplementary_S2
git -C /path/to/S1-clone archive --format=tar HEAD | tar -xf - -C Supplementary_S1
git -C /path/to/S2-clone archive --format=tar HEAD | tar -xf - -C Supplementary_S2
```

Each manifest covers every file except itself. Extra files such as Git metadata, virtual environments or Python caches will fail the coverage check. Preserve original line endings and hidden files. Keep the Python environment, caches and new outputs outside both directories. The following commands use Python 3.12 with assertions enabled. Run them from the parent directory.

```bash
python3.12 -m venv .venv
. .venv/bin/activate
cd Supplementary_S1
python -m pip install -r requirements_v18.txt
python -B reproduce_all.py manifests --results ../Supplementary_S2 --out ../manifest_check
python -B analyze_primary_repeated_timing.py --s2 ../Supplementary_S2 --out ../timing_results
python -B plot_primary_repeated_timing.py --out ../timing_results
```

These checks and analyses run locally without solving MILPs or uploading results. Use fresh output directories on each run. Compare the two tables, paired and cell summaries, and figures with S2 `revision_timing/primary_timing_results/`. The extraction CSV can differ in row order, and figure encodings can vary by platform. The v18 label in the verification report identifies the preserved verification software. The active root manifests cover this revision.

For the additional evidence, run `python -B reproduce_all.py evidence --results ../Supplementary_S2 --out ../evidence_check` from S1. For example, `derive_cutoff.py` reconstructs the DFJ/MTZ comparison in Table S2/9 as `derived_evidence/formulation_047.csv` under the output directory.

## Interpreting the archived runs

- **Historical solver statuses.** The frozen code for 510 main-panel runs and six runs of TSP (3, 12, 1) could return `None` for both infeasibility and other nonoptimal statuses. The caller discarded the status. In S2 `records/main_panel/metadata/PRIMARY_516.csv`, all 512 completed sets match their references. Each of the four time-limited sets passed the reference-membership check. No misclassification is evident. These checks cannot recover every historical status or establish completeness for unfinished runs.
- **Checked code.** The later runner for 60 fixed-budget and 36 larger-input runs, the portable S1 family runner and the validated main-panel code distinguish unresolved outcomes from proven infeasibility. See S1 `archive_code/BASE_V08/legacy_V07_primary_panel/metadata/SOLVER_STATUS_POLICY_V05_EN.md`. Configuration B separately checks option readbacks and solver outcomes, including time limits. The checked code does not retroactively certify the historical calls. Section 6.5 of Note S2/6 and `legacy_solver_source_audit.txt` distinguish the requested settings in the archived code from the verified settings in B.
- **Input provenance.** AP (4, 20, 1), AP (4, 25, 1) and AP (4, 30, 1) retain the respective three-objective benchmark matrices and add a synthetic fourth objective. The PCG64 seeds are 2026102001, 2026102101 and 2026102301, respectively. See the corresponding `*.provenance.json` files in S2 under `records/fixed_budget/inputs/` and `records/larger_inputs/AP30_w4/inputs/`. The S2 file `instance_name_crosswalk.csv` links manuscript labels to the recorded inputs.
- **Configuration B sources.** S2 `reproducibility_inputs/Axioms_V3_Problem_Bazli_Deney_Paketi.zip` preserves the original `axioms_v3/` source tree. Its historical batch launcher `drive.py` automatically attempts to upload result archives via `persistence_helpers/library_upload.py`. Leave that launcher unused for local work. The S1 commands above reproduce the exhibits directly from recorded data. For optional fresh measurements in a separate working copy with the recorded solver environment, `python runner.py --help` describes the local single-run interface, which bypasses the upload step.

The original inputs, solver code, raw results and diagnostic ZIPs are unchanged. The v18 documents and checksums are preserved in `provenance/v18_release/`. The historical material below retains its earlier numbering and scope. Use the instructions above for the current primary timing exhibits.

---

## Preserved historical v18 guide

# Integrated supplementary evidence, v18

This release is a complete, additive integration of the v16 S1/S2 distributions and all three
archives previously supplied separately in `03_Reproducibility_and_Diagnostics`.
The three original evidence ZIPs are included without any byte changes in
`Supplementary_S2/additional_evidence/archives/`. Every Python source file from those ZIPs is also
available in `Supplementary_S1/evidence_code/`. Configuration, data, expected outputs, historical
sources, measurement records and nested provenance remain in the intact S2 ZIPs.
There is no longer a need to obtain a separate third diagnostics download.

## Extract and install

Extract both release ZIPs into one parent directory, retaining the sibling names
`Supplementary_S1` and `Supplementary_S2`. Use Python 3.12. From S1:

```bash
python -m pip install -r requirements_v18.txt
python reproduce_all.py all --results ../Supplementary_S2 --out ../../axioms_v18_reproduction
```

The output directory must be new and outside both input directories. The default `all` action:

1. Verifies exact coverage and SHA-256 for both distributions, including every preserved v16 file.
2. Verifies the original 612 primary records and stages/checks the main-panel reference evidence.
3. Regenerates and compares the nine primary analysis CSVs, and runs the archived solver-state unit checks.
4. Checks all 85 repeated-timing inputs, their 3594 runs and 1797 method pairs, plus the two hard-repeat archives.
5. Recreates Figures 2 and 3; Figure 3 checkpoint values are compared with the frozen CSV.
6. Stages the three evidence archives, verifies their internal manifests and checks identical S1 code copies.
7. Regenerates the cutoff, formulation, controller and panel analyses and Figure 1 from 14 source archives.
8. Verifies all 288 unit-gap configurations, 864 terminal records and 1008 recorded calls, reconstructing Table D5.
9. Reconstructs the historical KP40/KP50 traces, prior KP40 profiles/replays and 1512-call controlled first-stage analysis.

No optimization experiment is started by these commands. Existing timings are read, not remeasured.
The output contains `verification_report.json`, individual logs, reconstructed tables and figures,
and complete staged evidence directories. Inputs are never edited.

## Smaller entry points

```bash
python reproduce_all.py manifests --results ../Supplementary_S2 --out ../../manifest_check
python reproduce_all.py evidence --results ../Supplementary_S2 --out ../../evidence_check
python reproduce_all.py stage --results ../Supplementary_S2 --out ../../staged_evidence
```

`stage` prepares complete working copies without running the analyses. The unchanged original
README in each staged archive documents its own commands, including optional fresh measurements.
Fresh measurements require the recorded solver/backend and operating-system setup described there;
they are distinct from the default read-only verification. Wall times need not match on another host.

## Coverage and interpretation

`provenance/table_reproduction_map.csv` maps manuscript outputs to their inputs and code.
`provenance/integrated_evidence.json` pins all three original ZIP hashes and all S1 code copies.
`provenance/v16_release/preservation.json` maps every original v16 member to its preserved path and hash.
Only the top-level README and manifest are superseded; their exact v16 bytes remain in that directory.
The original S2 supporting Notes 1-7 are preserved; this guide documents the additional integrated evidence.

Numbers, identifiers, categories and table order are checked exactly. Continuous quantities may
differ within relative tolerance 1e-12 and absolute tolerance 1e-15; byte agreement is reported separately.
Figure encodings/fonts can differ across platforms, so their numeric inputs are verified separately.
Some reader-facing v16 timing tables omit archival environment/source columns (`host`, `fingerprint`,
and, in the applicable source/summary table, `archive` or `environments`). The verifier allows only
these documented projections, compares every published column, and records the extra metadata.
The two historical KP timing-table extracts differ only by `host` and `fingerprint` columns;
their measured values and row order are unchanged.

The controlled first-stage experiment does not establish a definitive cause for the historical KP slowdown.
Original method labels and recorded environments are retained. No new benchmark observations or
performance claims are introduced by integrating the packages.

## Release identity and manuscript references

The current deliverables are `Axioms_4723891_Supplementary_S1_v18.zip` and
`Axioms_4723891_Supplementary_S2_v18.zip`. References to v16 ZIP names, their checksums and historical
commits inside the intact evidence archives identify the original inputs to those analyses, not this release.
Use the root-level v18 instructions for the integrated distribution. Existing v16 repository links
do not by themselves identify v18: after deposition, the manuscript should cite the deposited v18
records. This release does not assign or invent new repository identifiers.
