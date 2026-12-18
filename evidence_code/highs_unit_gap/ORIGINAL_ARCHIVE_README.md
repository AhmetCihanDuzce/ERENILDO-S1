# HiGHS unit-gap stress test

Two feasible images, A = (0, D) and B = (1, 0), give exact scalar scores C + D and C + W. A is the unique lexicographic optimum. Four range widths, six common offsets, three margins, two column orders and two initial-witness settings give 288 configurations. Each has a sequential control, a guarded aggregate and an unguarded diagnostic. The 864 recorded outcomes and 1,008 solver calls support Appendix Table D5.

## Verify Table D5 from existing records

Extract this archive into its own directory. Run either command there with standard Python 3.12. The verifier needs no solver, S2 download or access to the original machine. The second command writes a new CSV to the specified path.

```bash
python archive.py
python archive.py --table ../table_D5.csv
```

The check verifies the published file hashes, reconstructs both exact scores and their binary64 encodings, checks all case and lane identities, and compares the stored image, solver status and guard decisions with the terminal records. It recomputes the nine outcome groups and the three published rows of D5. At margins one and two, the unguarded aggregate selected the wrong exact image in eight and two cases, respectively. Exact scalar ties and screen rejections are reported separately.

## Independent measurement

The bundled HiGHS 1.16.0 extension requires x86-64 Linux and CPython 3.12. Install NumPy 2.3.5 and SciPy 1.17.0. The frozen V3 source ZIP in S2 supplies the native extension. The diagnostic archive supplies the exact source and solver options used in this study. With the extracted Supplementary S2 beside this directory, check the local runtime without solving:

```bash
python replay.py --bundle ../Supplementary_S2/reproducibility_inputs/Axioms_V3_Problem_Bazli_Deney_Paketi.zip --check-only
```

For a fresh measurement, replace `--check-only` with `--out ../independent_unit_gap`. The replay uses the design and solver options specified in PLAN.json and writes measurements and execution metadata to a new directory. The original execution script is stress.py. The published timing tables use the archived measurements.
