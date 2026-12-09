"""Reconstruct the archived panels, controller and cutoff analyses from S2."""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parent
PANEL_INPUTS = ("ab47", "ab76", "ab57", "m48", "m48x", "m49", "m49x", "m50", "m51")


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def equivalent(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(equivalent(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(equivalent(x, y) for x, y in zip(a, b))
    if a == b:
        return True
    if isinstance(a, float):
        return math.isfinite(a) and math.isfinite(b) and math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-15)
    if isinstance(a, str) and any(c in a.lower() for c in (".", "e")):
        try:
            x, y = float(a), float(b)
        except ValueError:
            return False
        return math.isfinite(x) and math.isfinite(y) and math.isclose(x, y, rel_tol=1e-12, abs_tol=1e-15)
    return False


def structured_data(path):
    if path.suffix == ".json":
        return json.loads(path.read_bytes())
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.reader(stream))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", required=True, type=Path, help="Extracted Supplementary_S2 directory")
    parser.add_argument("--out", required=True, type=Path, help="New directory for regenerated outputs")
    args = parser.parse_args()
    results, out = args.results.resolve(), args.out.resolve()
    if os.environ.get("PYTHONOPTIMIZE") or not __debug__:
        parser.error("Run with normal Python assertion checks enabled")
    if out.exists() or out.is_relative_to(results) or out.is_relative_to(ROOT):
        parser.error("Use a new directory outside the two input directories")
    sources = json.loads((ROOT / "source_archives.json").read_bytes())
    scripts = ROOT / "scripts"
    with tempfile.TemporaryDirectory() as temp:
        inputs = Path(temp)
        paths = {}
        for key, item in sources.items():
            source = results / item["s2_path"]
            if not source.is_file() or sha(source) != item["sha256"]:
                raise ValueError(f"Missing or changed input: {item['s2_path']}")
            dest = inputs / item["filename"]
            try:
                os.link(source, dest)
            except OSError:
                shutil.copyfile(source, dest)
            paths[key] = str(dest)
        out.mkdir(parents=True)
        subprocess.run([sys.executable, scripts / "derive_cutoff.py", "--s1", paths["s1"],
                        "--s2", paths["s2"], "--formulation", paths["intel47"], "--out", out], check=True)
        subprocess.run([sys.executable, scripts / "derive_controller.py", inputs, out], check=True)
        panel = {k: paths[k] for k in PANEL_INPUTS}
        subprocess.run([sys.executable, scripts / "derive_panels.py", json.dumps(panel), out / "panel_audit.json"],
                       check=True)
    matches = {}
    for reference in sorted((ROOT / "derived").iterdir()):
        generated = out / reference.name
        identical = sha(reference) == sha(generated)
        if reference.suffix in (".csv", ".json") and not identical:
            if not equivalent(structured_data(reference), structured_data(generated)):
                raise ValueError("Derived records differ: " + reference.name)
        matches[reference.name] = {"byte_identical": identical, "generated_sha256": sha(generated)}
    report = {"source_archives_verified": len(sources), "results": matches}
    (out / "comparison.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"PASS: {len(sources)} input archives verified; data underlying the panels and Figure 1 reproduced.")


if __name__ == "__main__":
    main()
