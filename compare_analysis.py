"""Compare regenerated primary tables with the published analysis snapshot."""

import csv
import hashlib
import math
from pathlib import Path


REL_TOL = 1e-12
ABS_TOL = 1e-15

# Only continuous quantities may differ within tolerance. All identifiers,
# counts, text, missing values, headers and row positions must match exactly.
FLOAT_COLUMNS = {
    "01_PRIMARY_258_PAIRS.csv": (
        "standard_wall_s block2_wall_s standard_solver_s block2_solver_s wall_ratio "
        "solver_ratio lexwall_ratio cpu_ratio call_reduction_percent infeasible_share "
        "mean_call_solver_time_ratio"
    ).split(),
    "02_TIMING_STRATIFIED.csv": ["standard_median_s", "block2_median_s"] + [
        f"{measure}_{stat}"
        for measure in ("wall", "solver", "lexwall", "cpu", "mean_call_solver_time")
        for stat in ("geomean_ratio", "bootstrap_low", "bootstrap_high")
    ],
    "03_HOST_SENSITIVITY.csv": (
        "all_ratio all_low all_high same_host_ratio same_host_low same_host_high"
    ).split(),
    "04_JOINT_INSTANCE_CLUSTERS.csv": [
        f"{measure}_{stat}" for measure in ("wall", "solver")
        for stat in ("geomean_ratio", "bootstrap_low", "bootstrap_high")
    ],
    "05_JOINT_ELIGIBILITY.csv": [],
    "06_WORKER_DEMAND_DISTRIBUTION.csv": (
        "solver_max_over_mean solver_cv tasks_max_over_mean"
    ).split(),
    "07_WORKER_COUNTERS.csv": "solver_time_sum_s worker_cpu_sum_s worker_lexwall_sum_s".split(),
    "08_LATER_REPEAT_SENSITIVITY.csv": ["geomean_wall_ratio"],
    "09_STRUCTURAL_COUNTS.csv": ["reduction_percent", "infeasible_share"],
}


def read_table(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        return next(reader), list(reader)


def compare_table(expected, observed):
    header, baseline = read_table(expected)
    new_header, rows = read_table(observed)
    floats = set(FLOAT_COLUMNS[expected.name])
    if (header != new_header or len(header) != len(set(header))
            or not floats.issubset(header) or len(baseline) != len(rows)):
        raise ValueError(f"{expected.name}: column headers, schema or row count differ")
    changes = 0
    maximum = 0.0
    for line, (old, new) in enumerate(zip(baseline, rows, strict=True), start=2):
        if len(old) != len(header) or len(new) != len(header):
            raise ValueError(f"{expected.name}, row {line}: wrong number of fields")
        for column, a, b in zip(header, old, new, strict=True):
            location = f"{expected.name}, row {line}, column {column}"
            if column not in floats or not a or not b:
                if a != b:
                    raise ValueError(f"{location}: expected {a!r}, observed {b!r}")
                continue
            x, y = float(a), float(b)
            if not (math.isfinite(x) and math.isfinite(y)
                    and math.isclose(x, y, rel_tol=REL_TOL, abs_tol=ABS_TOL)):
                raise ValueError(f"{location}: expected {a}, observed {b}")
            if a != b:
                changes += 1
                maximum = max(maximum, abs(x - y))
    old_hash = hashlib.sha256(expected.read_bytes()).hexdigest()
    new_hash = hashlib.sha256(observed.read_bytes()).hexdigest()
    return {"rows": len(rows), "byte_identical": old_hash == new_hash,
            "reference_sha256": old_hash, "generated_sha256": new_hash,
            "different_numeric_fields": changes, "max_absolute_difference": maximum}


def compare_tables(expected_dir: Path, generated_dir: Path):
    for directory in (expected_dir, generated_dir):
        if {p.name for p in directory.glob("*.csv")} != set(FLOAT_COLUMNS):
            raise ValueError(f"Expected the nine primary CSV files in {directory.name}")
    return {"status": "PASS", "relative_tolerance": REL_TOL, "absolute_tolerance": ABS_TOL,
            "files": {name: compare_table(expected_dir / name, generated_dir / name)
                      for name in sorted(FLOAT_COLUMNS)}}
