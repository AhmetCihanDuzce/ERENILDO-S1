"""Independently replay the published unit-gap design on a compatible Linux host."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import tempfile
from zipfile import ZipFile

import stress


ROOT = Path(__file__).resolve().parent
BUNDLE_SHA = "4605c42fe29e3da8b4f71f21f8f3c3b5da108f77e4f46840a71a48c036c5920c"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path, help="The published V3 source ZIP in S2")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check-only", action="store_true", help="Verify source, plan and runtime without solving")
    mode.add_argument("--out", type=Path, help="Run the design and write new measurements to a new directory")
    args = parser.parse_args()
    if not __debug__ or os.environ.get("PYTHONOPTIMIZE"):
        parser.error("Enable Python assertion checks")
    if platform.system() != "Linux" or platform.machine() != "x86_64" or sys.version_info[:2] != (3, 12):
        parser.error("The archived HiGHS extension requires 64-bit x86 Linux and CPython 3.12")
    if args.out and (args.out.exists() or args.out.resolve().is_relative_to(ROOT)):
        parser.error("Specify a new output directory outside the published archive")
    if sha256(args.bundle.read_bytes()).hexdigest() != BUNDLE_SHA:
        parser.error("V3 source bundle SHA-256 mismatch")
    original = json.loads((ROOT / "summary.json").read_bytes())
    plan_bytes = (ROOT / "PLAN.json").read_bytes()
    plan = json.loads(plan_bytes)
    if (sha256(plan_bytes).hexdigest() != original["plan_sha256"] or plan["cases"] != list(stress.cases())
            or plan["lanes"] != list(stress.LANES)):
        parser.error("The published plan differs from the recorded design")
    protocol = json.loads((ROOT / "source/PROTOCOL.json").read_bytes())
    original_cpu = sorted(os.sched_getaffinity(0))
    cpu = original_cpu[0]
    # Use the exact measured backend and solver binary; only host identity and CPU assignment may differ.
    with tempfile.TemporaryDirectory() as temp:
        source = Path(temp) / "axioms_v3"
        with ZipFile(args.bundle) as archive:
            for name in archive.namelist():
                if name.startswith("axioms_v3/vendor/") and not name.endswith("/"):
                    archive.extract(name, temp)
        for name, expected_sha in plan["source_sha256"].items():
            file = ROOT / "source" / name
            if sha256(file.read_bytes()).hexdigest() != expected_sha:
                raise ValueError(f"{name}: source SHA-256 differs")
            shutil.copyfile(file, source / name)
        binary, = (source / "vendor/highspy").glob("_core*.so")
        if sha256(binary.read_bytes()).hexdigest() != plan["executable_sha256"]:
            raise ValueError("HiGHS native extension SHA-256 differs")
        sys.path[:0] = [str(source), str(source / "vendor")]
        import backend
        from models import Model
        import highspy
        import numpy as np
        import scipy
        software = {"numpy": np.__version__, "scipy": scipy.__version__, "solver": highspy.Highs().version()}
        if software != original["software"] or (dict(protocol["ordinary_options"], output_flag=False)
                                                 != original["effective_options"]):
            raise ValueError("Runtime versions or solver options differ from the published diagnostic")
        if args.check_only:
            print("PASS: frozen sources, HiGHS binary, runtime and 288-case design verified; no solves requested.")
            return
        fingerprint, signature = stress.identify()
        args.out.mkdir(parents=True)
        metadata = {"kind": "independent unit-gap replay", "reference_plan_sha256": original["plan_sha256"],
                    "fingerprint": fingerprint, "signature": signature, "cpu": cpu, "software": software,
                    "effective_options": original["effective_options"], "started_utc": stress.now()}
        (args.out / "replay_metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
        os.sched_setaffinity(0, {cpu})
        outcomes = Counter()
        calls = 0
        try:
            with (args.out / "terminal.jsonl").open("x") as output:
                for case in plan["cases"]:
                    for lane in plan["lanes"]:
                        record = stress.run_lane(case, lane, backend, Model, np, protocol)
                        output.write(json.dumps(record, allow_nan=False) + "\n")
                        outcomes[(case["exact_gap"], lane, record["outcome"])] += 1
                        calls += record["solver_calls"]
        finally:
            os.sched_setaffinity(0, original_cpu)
        grouped = [{"margin": gap, "lane": lane, "outcome": result, "n": n}
                   for (gap, lane, result), n in sorted(outcomes.items())]
        summary = {**metadata, "completed_utc": stress.now(), "records": sum(outcomes.values()),
                   "solver_calls": calls, "counts": grouped}
        (args.out / "replay_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(f"Independent replay saved: {sum(outcomes.values())} records.")


if __name__ == "__main__":
    main()
