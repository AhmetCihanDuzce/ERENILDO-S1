# Reproduce manuscript Tables 5–6 and Figures 1–2 without solver execution

Requires Python, NumPy, pandas and matplotlib. Given the extracted, unchanged Supplementary_S2 directory (or original ZIP), run:

    python analyze_primary_repeated_timing.py --s2 /path/to/Supplementary_S2 --out /path/to/output
    python plot_primary_repeated_timing.py --out /path/to/output

The analysis verifies the repeated timing pairs and raw completed terminal-record counters, and writes the two tables, the cell-level and pair-level data, and the extracted record-level provenance. The plotting script writes the two figures in PNG and PDF formats. Compare the results with Supplementary_S2/revision_timing/primary_timing_results/. The archived original figures and tables can be found in Supplementary_S2/revision_timing/archival_timing_summaries/. No MILP model is solved.
