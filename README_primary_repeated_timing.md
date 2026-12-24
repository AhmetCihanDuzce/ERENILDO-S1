# Reproduce manuscript Tables 6–7 and Figures 2–3 without solver execution

Requires Python, NumPy, pandas and matplotlib. Given the extracted, unchanged Supplementary_S2 directory (or original ZIP), run:

    python analyze_primary_repeated_timing.py --s2 /path/to/Supplementary_S2 --out /path/to/output
    python plot_primary_repeated_timing.py --out /path/to/output

The analysis verifies the repeated timing pairs and raw completed terminal-record counters, and writes the two tables, the cell-level and pair-level data, and the extracted record-level provenance. The plotting script writes the two figures in PNG and PDF formats. Compare the results with Supplementary_S2/revision_timing/primary_timing_results/. The archived original figures and tables can be found in Supplementary_S2/revision_timing/archival_timing_summaries/. No MILP model is solved.

The scripts retain their original output filenames. In S2, the repeated timing files are in `revision_timing/primary_timing_results/`.

| Manuscript | File in S2 |
| --- | --- |
| Table 6 | `table5.csv` |
| Table 7 | `table6.csv` |
| Figure 2 | `Figure_1_Repeated_Timing.png` and `.pdf` |
| Figure 3 | `Figure_2_Repeated_Timing.png` and `.pdf` |
