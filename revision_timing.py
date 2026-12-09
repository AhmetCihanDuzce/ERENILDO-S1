#!/usr/bin/env python3
"""Validate complete V3 timing archives and summarize matched comparisons."""

import argparse
from collections import Counter
from copy import deepcopy
import csv
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
from statistics import median
from zipfile import ZipFile


PROTOCOL = "Axioms_V3_40_32_13_Protocol.json"
PROTOCOL_SHA = "ba2206b2f8b9b449e7a28387be46c7a1a7fd02c48ed2ec5a55f5f475ccdbf9f8"
METHODS = ("seq", "pair")
WORKERS = (1, 2, 4)
GROUPS = ((10, "ten_repeats"), (5, "five_repeats"), (3, "three_repeats"))
PAIR_FIELDS = (
    "cohort_id", "input_sha256", "source_sha256", "engine", "warm", "profile",
    "formulation", "budget_s", "worker_cpus", "coordinator_cpu",
)
ENV_FIELDS = ("hostname", "platform", "python", "scipy", "numpy", "allowed_cpus")
HARD_ARCHIVES = {
    "Axioms_V3_048_KP_n40_p3_i1.zip": (
        48, "KP_n40_p3_i1", "07d85e4a780474f8c6ca8cb5bde7917915d08b3329bb85815319b3a00c54c3a8"
    ),
    "Axioms_V3_049_KP_p3_n50_ins1.zip": (
        49, "KP_p3_n50_ins1", "0df8ec3bb570b92c9680146c09ae2db8edd7924f1a961b84bef80f435516e10a"
    ),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_frozen(path, expected):
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == expected, f"Hash differs: {path}")
    return json.loads(data)


def load_plan(directory):
    protocol = load_frozen(directory / PROTOCOL, PROTOCOL_SHA)
    plan = load_frozen(directory / "PLAN.json", protocol["base_plan_sha256"])
    priority = load_frozen(directory / "PANEL_PRIORITY.json", protocol["priority_sha256"])
    assignment = {}
    for count, key in GROUPS:
        for row in protocol[key]:
            index = row["index"]
            require(index not in assignment, f"Repeated index in protocol: {index}")
            assignment[index] = (count, row)
    require(Counter(count for count, _ in assignment.values()) == {10: 40, 5: 32, 3: 13},
            "Incorrect repetition-group counts")
    keys = [row["instance"] for row in protocol["three_repeats"]]
    require([key for key in priority["dispatch_keys"] if key in keys] == keys,
            "Three-repeat dispatch order differs")
    return plan, assignment


def planned_blocks(plan, index, count, row):
    primary = [b for b in plan[row["instance"]] if b["panel"] == "primary"]
    if count == 3:
        chosen = set(row["selected_repetitions"])
        return [b for b in primary if b["rep"] in chosen]
    if count == 5:
        return primary
    blocks = deepcopy(primary)
    for rep in range(1, 6):
        source = [b for b in primary if b["rep"] == rep]
        for old in source[1:] + source[:1]:
            block = deepcopy(old)
            block["rep"] += 5
            block["jobs"].reverse()
            for job in block["jobs"]:
                job["rep"] = block["rep"]
                job["run_id"] = f"v3r10_{index:03}_{job['method']}_w{job['workers']}_r{job['rep']:02}"
            blocks.append(block)
    for position, block in enumerate(blocks, 1):
        block["block"] = position
    return blocks


def validate_archive(path, plan, assignment):
    with ZipFile(path) as archive:
        require(archive.testzip() is None, "CRC check failed")
        names = archive.namelist()
        require(len(names) == len(set(names)), "ZIP contains duplicate member names")
        summary = json.loads(archive.read("summary.json"))
        index = summary["index"]
        require(index in assignment, f"Problem {index} is outside the revision protocol")
        count, row = assignment[index]
        name = row["instance"]
        host = summary["host"]
        fingerprint = summary["fingerprint"]
        require(summary["instance"] == name and fingerprint.startswith(host + "-"),
                "Archive identity or environment fingerprint differs")
        require(summary["primary"] == count * 6 and summary["runs"] >= summary["primary"],
                f"Expected {count * 6} complete primary records")
        datetime.fromisoformat(summary["last_completed_utc"])
        if count in (3, 10):
            require(hashlib.sha256(archive.read(PROTOCOL)).hexdigest() == PROTOCOL_SHA,
                    "Required embedded amendment differs")
        if "__" in path.stem:
            require(path.stem.endswith("__" + host), "ZIP filename host differs from summary")
        observed = [b for b in json.loads(archive.read("SCHEDULE.json")) if b["panel"] == "primary"]
        expected = planned_blocks(plan, index, count, row)
        require(observed == expected, "Primary schedule differs from the frozen sequence")
        jobs = [job for block in expected for job in block["jobs"]]
        expected_members = {f"results/primary/{job['run_id']}.json" for job in jobs}
        actual_members = {n for n in names if n.startswith("results/primary/") and n.endswith(".json")}
        require(len(expected_members) == count * 6 and actual_members == expected_members,
                "Primary members do not match the precise set of scheduled runs")
        protocol = json.loads(archive.read("PROTOCOL.json"))
        records = {}
        for job in jobs:
            run_id = job["run_id"]
            record = json.loads(archive.read(f"results/primary/{run_id}.json"))
            require(all(record[k] == job[k] for k in ("instance", "method", "workers", "rep")),
                    f"Run identity differs: {run_id}")
            require(record["status"] == "COMPLETED" and record["error"] is None,
                    f"Invalid completion status: {run_id}")
            require(record["reference_match"] is True and record["oracle_reference_match"] is True,
                    f"Reference check failed: {run_id}")
            require(record["role"] == "primary" and record["cohort_id"] == protocol["cohort_id"]
                    and record["source_sha256"] == protocol["source_sha256"],
                    f"Source identity differs: {run_id}")
            require(record["environment"]["hostname"] == host,
                    f"Terminal environment differs: {run_id}")
            elapsed = record["elapsed_s"]
            require(type(elapsed) in (int, float) and math.isfinite(elapsed) and elapsed > 0,
                    f"Invalid elapsed time: {run_id}")
            cell = (job["workers"], job["rep"], job["method"])
            require(cell not in records, f"Duplicate timing cell: {cell}")
            records[cell] = record
    reps = {job["rep"] for job in jobs}
    require(len(reps) == count and set(records) == {(w, r, m) for w in WORKERS for r in reps for m in METHODS},
            "Missing or unexpected method, worker or repetition")
    outcomes = []
    first_by_block = {(block["workers"], block["rep"]): block["jobs"][0]["method"] for block in expected}
    for workers in WORKERS:
        for rep in sorted(reps):
            seq, pair = (records[workers, rep, method] for method in METHODS)
            require(all(seq[k] == pair[k] for k in PAIR_FIELDS)
                    and all(seq["environment"][k] == pair["environment"][k] for k in ENV_FIELDS),
                    f"Method-pair settings differ at {workers} worker(s), repetition {rep}")
            start_seq, start_pair = (datetime.fromisoformat(record["start_utc"]) for record in (seq, pair))
            first = first_by_block[workers, rep]
            require(start_seq != start_pair and first == ("seq" if start_seq < start_pair else "pair"),
                    f"Measured method order differs at {workers} worker(s), repetition {rep}")
            outcomes.append(dict(index=index, instance=name, family=seq["family"], objectives=seq["p"],
                                 problem_size=seq["n"], expected_repeats=count, host=host, fingerprint=fingerprint,
                                 workers=workers, repetition=rep, seq_s=seq["elapsed_s"], pair_s=pair["elapsed_s"],
                                 pair_over_seq=pair["elapsed_s"] / seq["elapsed_s"], first_method=first))
    with path.open("rb") as raw:
        digest = hashlib.file_digest(raw, "sha256").hexdigest()
    return index, outcomes, dict(index=index, instance=name, archive=path.name, sha256=digest,
                                 primary_runs=count * 6, host=host, fingerprint=fingerprint,
                                 last_completed_utc=summary["last_completed_utc"])


def cell_summaries(pairs):
    grouped = {}
    for row in pairs:
        grouped.setdefault((row["index"], row["workers"]), []).append(row)
    for rows in grouped.values():
        first = rows[0]
        result = {k: first[k] for k in ("index", "instance", "family", "objectives", "problem_size",
                                       "expected_repeats", "host", "fingerprint", "workers")}
        result["available_pairs"] = len(rows)
        for field in ("seq_s", "pair_s", "pair_over_seq"):
            values = [row[field] for row in rows]
            result.update({f"{field}_{label}": stat(values)
                           for label, stat in (("median", median), ("min", min), ("max", max))})
        yield result


def speedup_summaries(pairs):
    by_case = {}
    for row in pairs:
        by_case.setdefault(row["index"], {})[row["workers"], row["repetition"]] = row
    for rows in by_case.values():
        first = next(iter(rows.values()))
        repetitions = sorted(rep for workers, rep in rows if workers == 1)
        for method in METHODS:
            column = method + "_s"
            for workers in (2, 4):
                values = [rows[1, rep][column] / rows[workers, rep][column] for rep in repetitions]
                yield {**{k: first[k] for k in ("index", "instance", "family", "objectives", "problem_size",
                                               "expected_repeats", "host", "fingerprint")},
                       "method": method, "workers": workers, "available_pairs": len(values),
                       "speedup_median": median(values), "speedup_min": min(values), "speedup_max": max(values)}


def shortest_group_summary(cells):
    shortest = [row for row in cells if row["expected_repeats"] == 10]
    if len(shortest) != 40 * len(WORKERS) or len({row["fingerprint"] for row in shortest}) != 1:
        return
    for workers in WORKERS:
        ratios = [row["pair_over_seq_median"] for row in shortest if row["workers"] == workers]
        yield dict(workers=workers, instances=len(ratios), host=shortest[0]["host"],
                   fingerprint=shortest[0]["fingerprint"], median_instance_ratio=median(ratios),
                   minimum_instance_ratio=min(ratios), maximum_instance_ratio=max(ratios),
                   instances_ratio_below_one=sum(ratio < 1 for ratio in ratios))


def repetition_group_outcomes(cells, pairs):
    for repeats, _ in GROUPS:
        for workers in WORKERS:
            group = [row for row in cells if row["expected_repeats"] == repeats and row["workers"] == workers]
            order = Counter(row["first_method"] for row in pairs
                            if row["expected_repeats"] == repeats and row["workers"] == workers)
            yield dict(expected_repeats=repeats, workers=workers, instances=len(group),
                       environments=len({row["fingerprint"] for row in group}),
                       standard_first=order["seq"], aggregation_first=order["pair"],
                       median_ratio_below_one=sum(row["pair_over_seq_median"] < 1 for row in group),
                       ratio_range_straddles_one=sum(
                           row["pair_over_seq_min"] < 1 < row["pair_over_seq_max"] for row in group))


def summarize_hard_case(path):
    index, instance, expected_sha = HARD_ARCHIVES[path.name]
    with path.open("rb") as file:
        require(hashlib.file_digest(file, "sha256").hexdigest() == expected_sha,
                f"Hard-case archive hash differs: {path}")
    with ZipFile(path) as archive:
        require(archive.testzip() is None, "Hard-case ZIP CRC check failed")
        summary = json.loads(archive.read("summary.json"))
        require((summary["index"], summary["instance"]) == (index, instance), "Hard-case identity differs")
        protocol = json.loads(archive.read("PROTOCOL.json"))
        jobs = [j for b in json.loads(archive.read("SCHEDULE.json")) if b["panel"] == "hard_repeats"
                for j in b["jobs"]]
        require(len(jobs) == 30 and len({j["run_id"] for j in jobs}) == 30, "Incomplete hard-case schedule")
        records = {}
        for j in jobs:
            r = json.loads(archive.read(f"results/hard_repeats/{j['run_id']}.json"))
            require(all(r[k] == j[k] for k in ("instance", "method", "workers", "rep"))
                    and r["instance"] == instance, "Hard-case run identity differs")
            require(r["role"] == "hard_repeats" and r["status"] == "COMPLETED" and r["error"] is None,
                    "Hard-case terminal is not a completed repeat")
            require(r["environment"]["hostname"] == summary["host"]
                    and r["source_sha256"] == protocol["source_sha256"]
                    and math.isfinite(r["elapsed_s"]) and r["elapsed_s"] > 0,
                    "Invalid hard-case timing metadata")
            records[j["workers"], j["rep"], j["method"]] = r
    require(set(records) == {(w, rep, m) for w in WORKERS for rep in range(1, 6) for m in METHODS},
            "Hard-case repetition grid differs")
    require(len({r["combination_response_sha256"] for r in records.values()}) == 1,
            "Hard-case recorded response maps differ")
    require(len({tuple(sorted(map(tuple, r["points"]))) for r in records.values()}) == 1,
            "Hard-case recorded objective sets differ")
    pairs = []
    for w in WORKERS:
        for rep in range(1, 6):
            seq, pair = (records[w, rep, m] for m in METHODS)
            require(all(seq[k] == pair[k] for k in PAIR_FIELDS)
                    and all(seq["environment"][k] == pair["environment"][k] for k in ENV_FIELDS),
                    "Hard-case method-pair settings differ")
            pairs.append(dict(index=index,instance=instance,family=seq["family"],objectives=seq["p"],
                              problem_size=seq["n"],expected_repeats=5,host=summary["host"],
                              fingerprint=summary["fingerprint"],workers=w,seq_s=seq["elapsed_s"],
                              pair_s=pair["elapsed_s"],pair_over_seq=pair["elapsed_s"]/seq["elapsed_s"]))
    for row in cell_summaries(pairs):
        yield dict(**row, verification="cross_method_exact_recorded_map_and_objective_set",
                   archive=path.name, sha256=expected_sha)


def write_csv(path, fields, rows):
    with path.open("w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, fields)
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", nargs="+", type=Path, help="Selected final ZIP archives")
    parser.add_argument("--frozen", type=Path, default=Path(__file__).resolve().parent / "revision_timing")
    parser.add_argument("--hard-archives", nargs=2, type=Path, help="Frozen KP40 and KP50 hard-repeat archives")
    parser.add_argument("--out", required=True, type=Path, help="New directory for CSV outputs")
    args = parser.parse_args()
    plan, assignment = load_plan(args.frozen)
    evidence = {}
    pairs = []
    for path in sorted(args.archives):
        try:
            index, outcomes, source = validate_archive(path, plan, assignment)
            require(index not in evidence, f"Several selected archives for problem {index:03d}")
        except (OSError, ValueError, KeyError) as error:
            parser.exit(1, f"{path}: {error}\n")
        evidence[index] = source
        pairs.extend(outcomes)
    pairs.sort(key=lambda row: (row["index"], row["workers"], row["repetition"]))
    cell_fields = ["index", "instance", "family", "objectives", "problem_size", "expected_repeats",
                   "host", "fingerprint", "workers"]
    args.out.mkdir(parents=True)
    pair_fields = cell_fields + ["repetition", "seq_s", "pair_s", "pair_over_seq"]
    write_csv(args.out / "timing_pairs.csv", pair_fields, [{k: row[k] for k in pair_fields} for row in pairs])
    statistics = [f"{field}_{stat}" for field in ("seq_s", "pair_s", "pair_over_seq")
                  for stat in ("median", "min", "max")]
    cells = list(cell_summaries(pairs))
    write_csv(args.out / "timing_cells.csv", cell_fields + ["available_pairs"] + statistics, cells)
    outcomes = list(repetition_group_outcomes(cells, pairs))
    write_csv(args.out / "repetition_group_outcomes.csv", list(outcomes[0]), outcomes)
    shortest = list(shortest_group_summary(cells))
    if shortest:
        write_csv(args.out / "ten_repeat_instance_summary.csv", list(shortest[0]), shortest)
    speedups = list(speedup_summaries(pairs))
    write_csv(args.out / "timing_speedups.csv", cell_fields[:-1] + ["method", "workers", "available_pairs",
              "speedup_median", "speedup_min", "speedup_max"], speedups)
    small = [r for r in speedups if r["instance"].startswith("AP_p-3_n-5_ins-")
             and r["workers"] == 4 and r["expected_repeats"] == 10]
    if len({r["index"] for r in small}) == 10 and len({r["fingerprint"] for r in small}) == 1:
        rows = []
        for method in METHODS:
            values = [r["speedup_median"] for r in small if r["method"] == method]
            rows.append(dict(method=method, host=small[0]["host"], instances=len(values),
                             median_instance_speedup=median(values),
                             minimum_instance_speedup=min(values), maximum_instance_speedup=max(values)))
        write_csv(args.out / "small_ap_four_worker.csv", list(rows[0]), rows)
    if args.hard_archives:
        require({p.name for p in args.hard_archives} == set(HARD_ARCHIVES), "Select both distinct hard-repeat archives")
        hard_rows = [r for p in sorted(args.hard_archives) for r in summarize_hard_case(p)]
        write_csv(args.out / "hard_repeat_cells.csv", list(hard_rows[0]), hard_rows)
    write_csv(args.out / "archive_evidence.csv", ["index", "instance", "archive", "sha256", "primary_runs",
              "host", "fingerprint", "last_completed_utc"], [evidence[i] for i in sorted(evidence)])
    coverage = [dict(index=i, instance=row["instance"], expected_repeats=count, expected_primary_runs=count*6,
                     available_primary_runs=evidence.get(i, {}).get("primary_runs", 0),
                     status="verified" if i in evidence else "pending_verified_archive")
                for i, (count, row) in sorted(assignment.items())]
    write_csv(args.out / "coverage.csv", list(coverage[0]), coverage)
    print(f"Verified {len(evidence)}/85 instances and {len(pairs)} matched pairs")


if __name__ == "__main__":
    main()
