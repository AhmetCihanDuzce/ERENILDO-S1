"""Verify the published unit-gap records and reconstruct Appendix Table D5."""
import argparse
import csv
import hashlib
import json
import math
from collections import Counter
from itertools import product
from pathlib import Path


HERE = Path(__file__).resolve().parent
LANES = ("sequential", "guarded", "unguarded_diagnostic")
OUTCOMES = ("LEX_MATCH", "WEIGHT_TIE_OTHER_IMAGE", "SCREEN_REJECTED", "LEX_MISMATCH_STRICT")
COLUMNS = ("W_minus_D", "seq_A", "guarded_A", "guarded_B_tie", "guarded_rejected",
           "unguarded_A", "unguarded_B_tie", "unguarded_B_loss")
FACTORS = ((10, 10**6, 10**9, 10**12), (0, 2**40, 2**51, 2**52, 2**53, 2**53+1),
           (0, 1, 2), ("A_B", "B_A"), ("none", "B"))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def projected_record(record):
    reduced = {k: v for k, v in record.items() if k != "stages"}
    final = record["stages"][-1] if record["stages"] else {}
    reduced.update(final_run_status=final.get("run_status"), final_model_status=final.get("model_status"),
                   reported_gap=final.get("mip_gap"))
    return reduced


def validate_case(case, values):
    d, c, gap, order, start = values
    a, b = c + d, c + d + gap
    fa, fb = float(a), float(b)
    expected = {"lower_range": d, "offset": c, "exact_gap": gap, "order": order,
                "initial_witness": start, "weight": d + gap, "coefficient_A": a, "coefficient_B": b,
                "binary64_A_hex": fa.hex(), "binary64_B_hex": fb.hex(), "binary64_gap": fb - fa,
                "coefficients_exact": int(fa) == a and int(fb) == b, "magnitude_ulp": math.ulp(max(fa, fb))}
    require(all(case[k] == v for k, v in expected.items()), "Incorrect planned costs or factors in " + case["case"])


def validate_record(r, case):
    key = (case["case"], r["lane"])
    require(all(r[k] == v for k, v in case.items()) and r["lex_exact"] == "A", f"Case identity {key}")
    lane = r["lane"]
    reject = lane == "guarded" and (not case["coefficients_exact"] or case["magnitude_ulp"] >= 1)
    stages, selected = r["stages"], r["selected"]
    calls = 0 if reject else (2 if lane == "sequential" else 1)
    require(r["solver_calls"] == len(stages) == calls, f"Stage count {key}")
    if reject:
        require(selected is None and r["true_objective_gap_from_A"] is None and r["solver_error"], f"Guard {key}")
        outcome = "SCREEN_REJECTED"
    else:
        require(selected in ("A", "B") and r["solver_error"] is None, f"Returned image {key}")
        require(all(s["run_status"] == "HighsStatus.kOk" and s["model_status"] == "HighsModelStatus.kOptimal"
                    and s["mip_gap"] == 0 for s in stages), f"Solver status {key}")
        image = [case["lower_range"], 0] if selected == "A" else [0, 1]
        require(stages[-1]["y"] == image, f"Objective vector {key}")
        loss = 0 if selected == "A" else case["exact_gap"]
        require(r["true_objective_gap_from_A"] == loss, f"Exact scalar loss {key}")
        outcome = "LEX_MATCH" if selected == "A" else ("LEX_MISMATCH_STRICT" if loss else "WEIGHT_TIE_OTHER_IMAGE")
        require(lane != "sequential" or selected == "A", f"Sequential control {key}")
        if outcome == "LEX_MISMATCH_STRICT":
            require(lane == "unguarded_diagnostic" and case["binary64_gap"] == 0, f"Strict loss {key}")
    require(r["outcome"] == outcome, f"Recorded outcome {key}")
    return projected_record(r)


def verify(directory):
    read = lambda n: json.loads((directory / n).read_bytes())
    manifest = read("MANIFEST_SHA256.json")
    for name, expected_hash in manifest.items():
        require(digest(directory / name) == expected_hash, "Archive checksum: " + name)
    plan, summary = read("PLAN.json"), read("summary.json")
    require(digest(directory / "PLAN.json") == summary["plan_sha256"], "Plan SHA-256")
    require(plan["fingerprint"] == summary["fingerprint"] and tuple(plan["lanes"]) == LANES, "Published design")
    require(summary["software"]["solver"] == read("source/PROTOCOL.json")["solver_version"], "Solver version")
    for name, expected in plan["source_sha256"].items():
        require(digest(directory / "source" / name) == expected, "Frozen solver source: " + name)
    cases = {}
    for i, (case, values) in enumerate(zip(plan["cases"], product(*FACTORS), strict=True), start=1):
        require(case["case"] == f"{i:03d}", "Case number")
        validate_case(case, values)
        cases[case["case"]] = case
    records = [json.loads(s) for s in (directory / "terminal.jsonl").read_text().splitlines()]
    with (directory / "stress_cases.csv").open(newline="", encoding="utf-8") as stream:
        csv_rows = list(csv.DictReader(stream))
    lookup = {(r["case"], r["lane"]): r for r in csv_rows}
    expected_keys = set(product(cases, LANES))
    keys = [(r["case"], r["lane"]) for r in records]
    require(set(keys) == set(lookup) == expected_keys and len(records) == len(csv_rows) == len(expected_keys),
            "Duplicate or missing case and lane")
    counts = Counter()
    failures = []
    for key, r in zip(keys, records, strict=True):
        reduced = validate_record(r, cases[key[0]])
        encoded = {k: ("" if v is None else str(v)) for k, v in reduced.items()}
        require(encoded == lookup[key], f"CSV and terminal differ at {key}")
        counts[r["exact_gap"], r["lane"], r["outcome"]] += 1
        if r["outcome"] == "LEX_MISMATCH_STRICT":
            failures.append(reduced)
    require(len(cases) == summary["cases"] == 288 and len(records) == summary["lane_records"] == 864, "Coverage")
    calls = sum(r["solver_calls"] for r in records)
    require(calls == summary["solver_calls"] == 1008, "Total solver calls")
    require(not summary["guard_unexpected"] and not summary["unresolved"] and
            failures == summary["strict_mismatches"], "Diagnostic exceptions")
    groups = []
    table = []
    for gap in (0, 1, 2):
        for lane in LANES:
            group = {o: counts[gap, lane, o] for o in OUTCOMES if counts[gap, lane, o]}
            groups.append(dict(margin=gap, lane=lane, n=sum(group.values()), outcomes=group))
        seq, guard, raw = LANES
        good, tie, screened, wrong = OUTCOMES
        table.append((gap, counts[gap, seq, good], counts[gap, guard, good], counts[gap, guard, tie],
                      counts[gap, guard, screened], counts[gap, raw, good], counts[gap, raw, tie],
                      counts[gap, raw, wrong]))
    require(groups == summary["counts"], "Summary groups differ")
    require(table == [(0,96,24,24,48,48,48,0), (1,96,48,0,48,88,0,8), (2,96,48,0,48,94,0,2)],
            "Counts differ from manuscript Table D5")
    return table


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--table", type=Path, help="Write D5 to a new CSV file")
    args = parser.parse_args()
    rows = verify(HERE)
    if args.table:
        with args.table.open("x", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(COLUMNS)
            writer.writerows(rows)
    print("PASS: 288 configurations, 864 terminal records, 1,008 recorded solver calls; Table D5 verified.")


if __name__ == "__main__":
    main()
