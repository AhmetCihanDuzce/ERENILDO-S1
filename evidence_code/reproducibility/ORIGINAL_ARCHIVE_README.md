# Reproducibility evidence for Axioms 4723891

This supplement reconstructs the fixed-budget comparisons, formulation check, controller traces, ablations and Figure 1 from the published inputs. The scripts read recorded results without running an optimization solver.

The plots and manuscript tables compare sequential optimization with final-two-stage aggregation. The archived method names `Standard` and `EREN-ILDO` identify those two configurations in the input records.

## Reproduce the analyses

Extract Supplementary S2. Unpack this supplement into its own directory. From the directory containing `reproduce_tables.py`, run the following command with Python 3.12 and Matplotlib 3.10.8. Here the extracted data and the analysis directory are siblings.

```bash
python reproduce_tables.py --results ../Supplementary_S2 --out ../recreated_tables
```

The command checks all 14 source ZIPs against `source_archives.json`, including the original case 047 formulation comparison. Eight ZIPs are in `Supplementary_S2/reproducibility_inputs/`. The remaining six are in `revision_timing/archives/` or `revision_timing/hard_repeat_archives/`. The file map gives the relative path and SHA-256 of every input. Historical S1 and S2 in that map are archived inputs to the cutoff analysis. Use the current top-level distributions for running the publication commands.

The new output directory receives the tables, JSON records, Figure 1 in PNG and PDF, and `comparison.json`. The comparison checks numerical and categorical results against `derived/`. It reports the SHA-256 of each generated file and whether its bytes are identical. Figure encoding and font rendering can vary by environment. The underlying plot data are checked in `figure_1_points.csv`.

## Table and figure sources

`table_provenance.csv` maps each analysis to the input and script. The archived S1 `verify` and `analyze` reports in `verification/` record the original checks. The nine frozen CSVs matched byte for byte in the original analysis environment. The current S1 README documents numerical comparison across installations. Historical code and data snapshots are identified by commits `e684405c46658123c208aec34c5d8b75c3f8a1b7` (AhmetCihanDuzce/ERENILDO-S1) and `9408955569b725a714318b64d5c1b51193b07baf` (AhmetCihanDuzce/ERENILDO-S2).

The 51 fixed-budget pairs compare exact objective vectors. For the family runner, the cutoff analysis uses each recorded acceptance time. The TSP12 analysis uses the verified terminal snapshot or the corresponding final journal and an independent complete reference. The AP20 checkpoints use individual acceptance timestamps. The formulation table reports raw elapsed seconds from the original case 047 comparison. The ablation and exact-bound experiments on case 047 have separate input identities. The binary64 controller probe and the measured HiGHS unit-gap study are reported separately.

## Code and data distributions

SHA-256 digests of the two distributions accompanying the manuscript are listed below. They identify the exact ZIP files used to verify the results.

| Distribution | SHA-256 |
| --- | --- |
| `Axioms_4723891_Supplementary_S1_v16.zip` | `fb3e9edae1d86ad8fc52d1fa911dbd6095cf38273822f2de93e4849367d91867` |
| `Axioms_4723891_Supplementary_S2_v16.zip` | `54f402e936036677ed1291fbbc1f81658f98a052b1d623f32eaf1e683de5f8ff` |
