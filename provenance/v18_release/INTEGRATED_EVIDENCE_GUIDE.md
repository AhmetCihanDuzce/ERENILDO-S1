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
