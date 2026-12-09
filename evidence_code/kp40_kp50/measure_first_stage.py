"""Measure the common f3 solve under controlled solver histories and concurrency."""

import argparse
from collections import Counter
import json
import multiprocessing as mp
import os
from pathlib import Path
import platform
import random
import resource
import sys
from time import monotonic_ns

ROOT = Path(__file__).resolve().parent
PRIOR = ROOT / 'prior'
sys.path.insert(0, str(PRIOR))
from profile_kp40 import BinaryMOIP, INPUT, MeasuredOracle, np, scipy

HISTORIES = ('fresh', 'standard_history', 'aggregation_history')
SETTINGS = [(workers, history) for workers in (1, 2) for history in HISTORIES]
SEED = 973_486_4723891
REPETITIONS = 6


def load_json(path):
    return json.loads(path.read_text())


def cpus_for_experiment():
    usable = os.sched_getaffinity(0)
    topology = {}
    for entry in Path('/proc/cpuinfo').read_text().split('\n\n'):
        props = dict(row.split(':', 1) for row in entry.splitlines() if ':' in row)
        props = {k.strip(): v.strip() for k, v in props.items()}
        if 'processor' in props and int(props['processor']) in usable:
            topology[int(props['processor'])] = props
    assert len(topology) >= 2
    first = min(topology)
    a = topology[first]
    for cpu, b in sorted(topology.items()):
        if cpu != first and (a.get('physical id'), a.get('core id')) != (b.get('physical id'), b.get('core id')):
            return [first, cpu], a.get('model name', 'unavailable')
    raise RuntimeError('Two distinguishable logical-core placements are unavailable')


def make_design():
    cpus, cpu_model = cpus_for_experiment()
    pinned = load_json(PRIOR/'measurements'/'design.json')['sample']
    assert len(pinned) == 42
    rng = random.Random(SEED)
    schedule = SETTINGS.copy()
    rng.shuffle(schedule)
    trial = []
    for repetition in range(1, REPETITIONS+1):
        case_order = [r['case'] for r in pinned]
        rng.shuffle(case_order)
        streams = [case_order[i::2] for i in range(2)]
        for position, (workers, history) in enumerate(schedule, 1):
            trial.append({'repetition': repetition, 'position': position, 'workers': workers,
                          'history': history, 'streams': streams})
        schedule = schedule[1:] + schedule[:1]
    hosting = {'hostname': platform.node(), 'cpu_model': cpu_model, 'cpus': cpus,
               'python': platform.python_version(), 'scipy': scipy.__version__, 'numpy': np.__version__,
               'cpu_stat_available': Path('/sys/fs/cgroup/cpu.stat').is_file()}
    return {'seed': SEED, 'sample': pinned, 'trial': trial, **hosting}


def schedstat_wait():
    try:
        return int(Path('/proc/thread-self/schedstat').read_text().split()[1])
    except (OSError, ValueError, IndexError):
        return None


def read_cgroup_stats():
    path = Path('/sys/fs/cgroup/cpu.stat')
    return {k: int(v) for k,v in (line.split() for line in path.read_text().splitlines())} if path.is_file() else None


def measurement_stream(task, lane, cpu, cases, destination, barrier):
    os.sched_setaffinity(0, {cpu})
    spec = load_json(INPUT)
    coeffs = -np.asarray(spec['profits'], dtype=np.int64)
    weights = np.asarray(spec['weights'], dtype=np.int64)
    capacity = spec['capacity']
    model = BinaryMOIP(coeffs, np.asarray([weights]), np.asarray([capacity]))
    history = task['history']

    def create_solver():
        return MeasuredOracle(model, coeffs, weights, capacity)

    solver = create_solver()
    highs_version = solver.backend.H.version()
    assert highs_version == '1.8.0'
    l1 = int(np.sum(coeffs[0]))
    with destination.open('x', buffering=1) as stream:
        if barrier is not None:
            barrier.wait(timeout=60)
        previous = None
        for index, case_id in enumerate(task['streams'][lane]):
            case = cases[case_id]
            if history == 'fresh' and index > 0:
                solver = create_solver()
            upper = [None if row is None else row[i]-1 for i,row in enumerate(case['combo'])] + [None]
            start = monotonic_ns()
            begin_usage = resource.getrusage(resource.RUSAGE_SELF)
            begin_wait = schedstat_wait()
            y, first = solver.solve(coeffs[2], upper, 'f3')
            end_wait = schedstat_wait()
            end_usage = resource.getrusage(resource.RUSAGE_SELF)
            stop = monotonic_ns()
            expected = case['expected_image']
            assert (y is None) == (expected is None)
            assert y is None or y[2] == expected[2]
            tail = []
            if y is not None and history != 'fresh':
                upper[2] = y[2]
                if history == 'standard_history':
                    y, row = solver.solve(coeffs[1], upper, 'f2')
                    tail.append(row)
                    upper[1] = y[1] if upper[1] is None else min(upper[1], y[1])
                    y, row = solver.solve(coeffs[0], upper, 'f1')
                else:
                    upper_f1 = 0 if upper[0] is None else min(0, upper[0])
                    w = max(0, upper_f1 - l1) + 1
                    y, row = solver.solve(w * coeffs[1] + coeffs[0], upper, 'weighted_pair')
                tail.append(row)
                assert y == expected, (case_id, history, y, expected)
            record = {'case': case_id, 'lane': lane, 'cpu': cpu, 'index': index, 'previous_case': previous,
                      'f3': first, 'tail': tail, 'start_monotonic_ns': start, 'stop_monotonic_ns': stop,
                      'runqueue_wait_ns': end_wait-begin_wait if begin_wait is not None and end_wait is not None else None,
                      'voluntary_context_switches': end_usage.ru_nvcsw-begin_usage.ru_nvcsw,
                      'involuntary_context_switches': end_usage.ru_nivcsw-begin_usage.ru_nivcsw}
            stream.write(json.dumps(record, allow_nan=False) + '\n')
            previous = case_id


def launch(ctx, out, task, cpus, cases):
    workers = task['workers']
    barrier = ctx.Barrier(2) if workers == 2 else None
    jobs = []
    for lane, cpu in enumerate(cpus):
        target = out / f'lane{lane}.jsonl'
        job = ctx.Process(target=measurement_stream, args=(task,lane,cpu,cases,target,barrier))
        job.start()
        if workers == 1:
            job.join()
            assert job.exitcode == 0, (task, lane, job.exitcode)
        jobs.append(job)
    for job in jobs:
        job.join()
        assert job.exitcode == 0, (task, job.exitcode)
    for lane in range(2):
        with (out/f'lane{lane}.jsonl').open() as source:
            assert [json.loads(line)['case'] for line in source] == task['streams'][lane]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=ROOT/'measurements')
    args = parser.parse_args()
    args.output.mkdir(exist_ok=False, parents=True)
    design = make_design()
    (args.output/'design.json').write_text(json.dumps(design,indent=2)+'\n')
    cases = {c['case']: c for c in design['sample']}
    ctx = mp.get_context('spawn')
    for index, task in enumerate(design['trial'], 1):
        out = args.output / f'r{task["repetition"]}_w{task["workers"]}_{task["history"]}'
        out.mkdir()
        before = read_cgroup_stats()
        launch(ctx,out,task,design['cpus'],cases)
        after = read_cgroup_stats()
        (out/'status.json').write_text(json.dumps({'status':'VERIFIED','cpu_stat_before':before,'cpu_stat_after':after})+'\n')
        print(f'{index:02d}/{len(design["trial"])} VERIFIED {out.name}', flush=True)


if __name__ == '__main__':
    main()
