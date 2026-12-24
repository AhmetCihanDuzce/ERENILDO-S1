"""Profile prespecified archived KP40 oracle regions under three exact formulations."""

import argparse
import gzip
import hashlib
from itertools import permutations
import json
import math
import os
from pathlib import Path
import platform
import random
import sys
from time import perf_counter_ns, process_time_ns

for name in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[name] = '1'

import numpy as np
import scipy

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'src'))
from pea_highs import PersistentHighsMOIP
from pea_model import BinaryMOIP

INSTANCE = 'KP_n40_p3_i1'
INPUT = ROOT / 'inputs' / f'{INSTANCE}.json'
METHODS = ('seq', 'pair', 'pair_tight')
SAMPLE_SEED = 4723891
REPETITIONS = 3


def hash_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def key(row):
    return tuple(None if item is None else tuple(item) for item in row['combo'])


def historical(method):
    prefix = ROOT / 'inputs' / f'{INSTANCE}_{method}_w2'
    with gzip.open(f'{prefix}.terminal.json.gz', 'rt') as stream:
        terminal = json.load(stream)
    assert terminal['status'] == 'SEARCH_COMPLETED' and terminal['input_sha256'] == hash_file(INPUT)
    for file in ('pea_highs.py', 'pea_model.py', 'generalized_pea_blocklex.py'):
        assert terminal['source_sha256'][file] == hash_file(ROOT / 'src' / file)
    with Path(f'{prefix}.oracles.jsonl').open() as stream:
        rows = [json.loads(line) for line in stream]
    by_key = {key(row): row for row in rows}
    assert len(by_key) == len(rows) == 973
    assert sum(row['calls'] for row in rows) == terminal['counters']['milp_calls']
    return by_key


def make_design():
    seq, pair = historical('standard'), historical('block2')
    assert seq.keys() == pair.keys()
    assert all(seq[k]['y_min'] == pair[k]['y_min'] for k in seq)
    rng = random.Random(SAMPLE_SEED)
    stable = sorted(seq, key=str)
    feasible = [k for k in stable if seq[k]['y_min'] is not None]
    ordered = sorted(feasible, key=lambda k: pair[k]['solver_s'] - seq[k]['solver_s'], reverse=True)
    assert len(ordered) == 904
    strata = [('historical_top30', ordered[:30], 12)]
    remainder = ordered[30:]
    for i in range(4):
        strata.append((f'historical_rest_q{i+1}', remainder[i*len(remainder)//4:(i+1)*len(remainder)//4], 6))
    strata.append(('infeasible_control', [k for k in stable if seq[k]['y_min'] is None], 6))
    sampled = []
    for stratum, population, count in strata:
        for k in rng.sample(population, count):
            sampled.append({'case': len(sampled)+1, 'stratum': stratum, 'stratum_population': len(population),
                            'combo': k, 'expected_image': seq[k]['y_min'],
                            'archived_seq_solver_s': seq[k]['solver_s'],
                            'archived_pair_solver_s': pair[k]['solver_s']})
    assert len({key(row) for row in sampled}) == len(sampled) == 42
    order = []
    variants = list(permutations(METHODS))
    for rep in range(1, REPETITIONS + 1):
        cases = sampled.copy()
        rng.shuffle(cases)
        rng.shuffle(variants)
        order.extend({'repetition': rep, 'case': row['case'], 'methods': variants[i % len(variants)]}
                     for i, row in enumerate(cases))
    full_order = list(('standard', 'block2'))
    rng.shuffle(full_order)
    return {'seed': SAMPLE_SEED, 'repetitions': REPETITIONS, 'sample': sampled, 'order': order,
            'full_two_worker_order': full_order, 'historical_feasible_keys': len(feasible)}


def knapsack_max(profits, weights, capacity):
    """Exact integer DP for the capacity-only upper bound on f1 profit."""
    dp = [0] * (capacity + 1)
    for weight, profit in zip(weights, profits, strict=True):
        for available in range(capacity, weight - 1, -1):
            dp[available] = max(dp[available], dp[available-weight] + profit)
    return dp[-1]


class MeasuredOracle:
    def __init__(self, problem, coeffs, weights, capacity):
        self.backend = PersistentHighsMOIP(problem)
        self.coeffs = coeffs
        self.weights = weights
        self.capacity = capacity

    def solve(self, costs, upper, stage):
        b = self.backend
        b.set_objective_bounds(upper)
        assert b.H.changeColsCost(b.P.n, b._idx, np.asarray(costs, dtype=float)) == b._hmod.HighsStatus.kOk
        wall_start = perf_counter_ns()
        cpu_start = process_time_ns()
        status = b.H.run()
        cpu = (process_time_ns() - cpu_start) / 1e9
        wall = (perf_counter_ns() - wall_start) / 1e9
        model_status = b.H.getModelStatus()
        info = b.H.getInfo()
        record = {'stage': stage, 'cpu_s': cpu, 'wall_s': wall, 'nodes': int(info.mip_node_count),
                  'simplex_iterations': int(info.simplex_iteration_count), 'status': str(model_status),
                  'max_abs_cost': int(np.max(np.abs(costs))), 'upper': list(upper)}
        assert status == b._hmod.HighsStatus.kOk and cpu > 0 and wall > 0
        if model_status == b._hmod.HighsModelStatus.kInfeasible:
            assert stage == 'f3'
            return None, record
        assert model_status == b._hmod.HighsModelStatus.kOptimal, record
        real = np.asarray(b.H.getSolution().col_value)
        x = np.rint(real).astype(np.int64)
        assert np.max(np.abs(real - x)) <= 1e-6 and np.all((x == 0) | (x == 1))
        assert int(self.weights @ x) <= self.capacity
        y = list(map(int, self.coeffs @ x))
        assert all(u is None or v <= u for v, u in zip(y, upper, strict=True))
        assert math.isclose(float(info.objective_function_value), int(costs @ x), rel_tol=0, abs_tol=1e-4)
        record.update(image=y, objective=int(costs @ x), mip_gap=float(info.mip_gap))
        assert record['mip_gap'] == 0
        return y, record


def measure(problem, coeffs, weights, capacity, case, method, ordinary_l1, tight_l1):
    solver = MeasuredOracle(problem, coeffs, weights, capacity)
    combo = case['combo']
    upper = [None if row is None else row[i]-1 for i, row in enumerate(combo)] + [None]
    y, start = solver.solve(coeffs[2], upper, 'f3')
    result = {'case': case['case'], 'stratum': case['stratum'], 'method': method, 'stages': [start]}
    if y is None:
        assert case['expected_image'] is None
        return result
    assert case['expected_image'] is not None and y[2] == case['expected_image'][2]
    upper[2] = y[2]
    if method == 'seq':
        y, f2 = solver.solve(coeffs[1], upper, 'f2')
        upper[1] = y[1] if upper[1] is None else min(y[1], upper[1])
        y, f1 = solver.solve(coeffs[0], upper, 'f1')
        result['stages'].extend((f2, f1))
    else:
        lower = ordinary_l1 if method == 'pair' else tight_l1
        upper_f1 = 0 if upper[0] is None else min(0, upper[0])
        w = max(0, upper_f1 - lower) + 1
        y, final = solver.solve(w * coeffs[1] + coeffs[0], upper, 'weighted_pair')
        result['stages'].append(final)
        result['weight'] = w
    assert y == case['expected_image'], (case['case'], method, y, case['expected_image'])
    result['image'] = y
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=ROOT / 'measurements')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    data = json.loads(INPUT.read_text())
    coeffs = -np.asarray(data['profits'], dtype=np.int64)
    weights = np.asarray(data['weights'], dtype=np.int64)
    capacity = data['capacity']
    assert np.all(coeffs <= 0) and np.all(weights > 0)
    problem = BinaryMOIP(coeffs, np.asarray([weights]), np.asarray([capacity]))
    ordinary_l1 = int(np.sum(coeffs[0]))
    tight_l1 = -knapsack_max((-coeffs[0]).tolist(), weights.tolist(), capacity)
    assert ordinary_l1 < tight_l1 < 0
    design = make_design()
    design.update({'ordinary_f1_lower': ordinary_l1, 'capacity_dp_f1_lower': tight_l1,
                   'input_sha256': hash_file(INPUT), 'source_sha256': hash_file(Path(__file__)),
                   'hostname': platform.node(), 'cpu': cpu, 'python': platform.python_version(),
                   'numpy': np.__version__, 'scipy': scipy.__version__,
                   'highs': PersistentHighsMOIP(problem).H.version()})
    (args.output / 'design.json').write_text(json.dumps(design, indent=2, allow_nan=False) + '\n')
    cases = {row['case']: row for row in design['sample']}
    with (args.output / 'profile.jsonl').open('x', buffering=1) as sink:
        for n, task in enumerate(design['order'], 1):
            for pos, method in enumerate(task['methods'], 1):
                record = measure(problem, coeffs, weights, capacity, cases[task['case']], method, ordinary_l1, tight_l1)
                record.update(repetition=task['repetition'], position=pos)
                sink.write(json.dumps(record, allow_nan=False) + '\n')
            if n % 14 == 0:
                print(f'PROFILE {n}/{len(design["order"])} blocks verified', flush=True)


if __name__ == '__main__':
    main()
