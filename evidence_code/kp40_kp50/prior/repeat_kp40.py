"""Run two counterbalanced full two-worker replays after the isolated profile."""

import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
INSTANCE = ROOT / 'inputs' / 'KP_n40_p3_i1.json'
RUNNER = ROOT / 'src' / 'run_checkpoint.py'
OUT = ROOT / 'full_runs'
DESIGN = ROOT / 'measurements' / 'design.json'
ARCHIVED = ROOT / 'inputs' / 'KP_n40_p3_i1_standard_w2.terminal.json.gz'


def read_json(path):
    return json.loads(path.read_text())


def key(row):
    return tuple(None if item is None else tuple(item) for item in row['combo'])


def oracle_map(path):
    with path.open() as source:
        rows = [json.loads(line) for line in source]
    result = {key(row): row['y_min'] for row in rows}
    assert len(result) == len(rows) == 973
    return result


def main():
    design = read_json(DESIGN)
    expected = sum(len(block['methods']) for block in design['order'])
    with (DESIGN.parent / 'profile.jsonl').open() as source:
        assert sum(1 for _ in source) == expected, 'Profile must finish first'
    with gzip.open(ARCHIVED, 'rt') as source:
        target = json.load(source)
    assert hashlib.sha256(RUNNER.read_bytes()).hexdigest() == target['source_sha256'][RUNNER.name]
    assert hashlib.sha256(INSTANCE.read_bytes()).hexdigest() == target['input_sha256']
    target_map = oracle_map(ARCHIVED.with_name('KP_n40_p3_i1_standard_w2.oracles.jsonl'))
    target_front = {tuple(y) for y in target['points_minimization']}

    # The historical runner expects cgroup metadata that this runtime does not expose.
    # Change only those two metadata reads. Preserve the checksum-matched original file.
    body = RUNNER.read_text()
    for label in ('cpu.max', 'memory.max'):
        path = f"pathlib.Path('/sys/fs/cgroup/{label}')"
        expression = path + '.read_text().strip()'
        assert body.count(expression) == 1
        body = body.replace(expression, f'({expression} if {path}.is_file() else "unavailable")')
    live_runner = RUNNER.with_name('run_checkpoint_portable.py')
    live_runner.write_text(body)
    OUT.mkdir(exist_ok=False)
    order = design['full_two_worker_order']
    for repetition, methods in enumerate((order, list(reversed(order))), 1):
        for method in methods:
            prefix = OUT / f'r{repetition}_{method}'
            print(f'FULL START repetition={repetition} method={method}', flush=True)
            cmd = [sys.executable, '-u', str(live_runner), '--input', str(INSTANCE), '--method', method,
                   '--budget', '1200', '--checkpoints', '300,600,900,1200', '--prefix', str(prefix), '--workers', '2']
            subprocess.run(cmd, check=True)
            terminal = read_json(prefix.with_suffix('.terminal.json'))
            assert terminal['status'] == 'SEARCH_COMPLETED', terminal['status']
            assert {tuple(y) for y in terminal['points_minimization']} == target_front
            assert oracle_map(prefix.with_suffix('.oracles.jsonl')) == target_map
            assert terminal['counters']['milp_calls'] == (2781 if method == 'standard' else 1877)
            print(f'FULL VERIFIED repetition={repetition} method={method} elapsed_s={terminal["elapsed_s"]:.3f}', flush=True)


if __name__ == '__main__':
    main()
