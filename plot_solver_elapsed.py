"""Draw manuscript Figure 2 from the paired measurements in Supplementary S2."""

import argparse
import csv
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator


def plot(results, out, language="en"):
    with (results / "tables" / "01_PRIMARY_258_PAIRS.csv").open(encoding="utf-8-sig", newline="") as source:
        rows = [row for row in csv.DictReader(source) if row["panel"] == "main"]
    workers = (1, 2, 4)
    families = {"AP": ("#2377A4", "o"), "KP": ("#D17B26", "s"), "TSP": ("#238B68", "^")}
    keys = {(row["instance"], int(row["workers"])) for row in rows}
    instances = {instance for instance, _ in keys}
    expected = {(instance, count) for instance in instances for count in workers}
    if len(instances) != 85 or len(rows) != 255 or keys != expected:
        raise ValueError("Expected measurements on 85 instances at all three worker counts.")
    if {row["family"] for row in rows} != set(families):
        raise ValueError("Unexpected problem family.")
    ratios = [float(row[field]) for row in rows for field in ("solver_ratio", "wall_ratio")]
    if any(not math.isfinite(value) or value <= 0 for value in ratios):
        raise ValueError("All measured ratios must be positive and finite.")
    low, high = min(ratios) * 0.9, max(ratios) * 1.1
    labels_tr = language == "tr"
    fig, axes = plt.subplots(1, 3, figsize=(9.93, 4.38), sharex=True, sharey=True)
    for axis, count in zip(axes, workers):
        for family, (color, marker) in families.items():
            group = [r for r in rows if r["family"] == family and int(r["workers"]) == count]
            axis.scatter([float(r["solver_ratio"]) for r in group], [float(r["wall_ratio"]) for r in group],
                         s=36, color=color, marker=marker, alpha=0.8,
                         edgecolors="white", linewidths=0.4, label=family, zorder=3)
        axis.set_xscale("log")
        axis.set_yscale("log")
        axis.set_xlim(low, high)
        axis.set_ylim(low, high)
        for dimension in (axis.xaxis, axis.yaxis):
            dimension.set_major_locator(FixedLocator([0.25, 0.5, 1, 2, 3]))
            dimension.set_major_formatter(FuncFormatter(lambda value, _: f"{value:g}"))
            dimension.set_minor_locator(NullLocator())
        axis.spines[["top", "right"]].set_visible(False)
        axis.grid(alpha=0.12)
        axis.axhline(1, color="#555555", ls="--", lw=0.9)
        axis.axvline(1, color="#555555", ls="--", lw=0.9)
        axis.plot([low, high], [low, high], color="#999999", lw=0.8)
        axis.set_title(f"{count} işçi" if labels_tr else f"{count} worker" + ("s" if count > 1 else ""))
        axis.set_xlabel("Çözücü süresi oranı" if labels_tr else "Solver-time ratio")
    axes[0].set_ylabel("Geçen süre oranı" if labels_tr else "Elapsed-time ratio")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, ncol=3, loc="lower center", frameon=False)
    fig.subplots_adjust(left=0.076, right=0.991, top=0.91, bottom=0.24, wspace=0.13)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=600, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", required=True, type=Path, help="Extracted Supplementary_S2 directory")
    parser.add_argument("--out", required=True, type=Path, help="Output PNG filename")
    parser.add_argument("--language", choices=["en", "tr"], default="en")
    args = parser.parse_args()
    plot(args.results, args.out, args.language)
