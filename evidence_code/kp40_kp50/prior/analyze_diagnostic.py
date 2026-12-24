"""Reconstruct historical stages and summarize matched KP40 diagnostic outputs."""

import csv
import gzip
import json
import math
from pathlib import Path
from statistics import median


ROOT = Path(__file__).resolve().parent
INSTANCE = 'KP_n40_p3_i1'
OLD = ROOT / 'inputs'
OUTPUT = ROOT / 'analysis'
OUTPUT.mkdir(exist_ok=True)
METRICS = ('cpu_s', 'wall_s', 'nodes', 'simplex_iterations')
METHODS = ('seq', 'pair', 'pair_tight')


def read_jsonl(path):
    with path.open() as stream:
        return [json.loads(line) for line in stream]


def write_csv(path, rows):
    with path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def key(row):
    return json.dumps(row['combo'], separators=(',', ':'))


def reconstruct(repetition=None):
    methods = {}
    rows = []
    scope_name = 'historical' if repetition is None else f'full_r{repetition}'
    for method, full_count in (('standard', 3), ('block2', 2)):
        if repetition is None:
            prefix = OLD / f'{INSTANCE}_{method}_w2'
            source = gzip.open(f'{prefix}.terminal.json.gz', 'rt')
        else:
            prefix = ROOT / 'full_runs' / f'r{repetition}_{method}'
            source = Path(f'{prefix}.terminal.json').open()
        with source as stream:
            terminal = json.load(stream)
        oracles = read_jsonl(Path(f'{prefix}.oracles.jsonl'))
        by_signature = {}
        for oracle in oracles:
            signature = oracle['calls'], oracle['solver_s'], oracle['nodes']
            assert signature not in by_signature
            by_signature[signature] = oracle
        method_rows = {}
        for worker in (0, 1):
            calls = read_jsonl(Path(f'{prefix}.worker{worker}.calls.jsonl'))
            assert [row['call'] for row in calls] == list(range(1, len(calls)+1))
            assert [row['monotonic_ns'] for row in calls] == sorted(row['monotonic_ns'] for row in calls)
            i = 0
            while i < len(calls):
                candidates = []
                for n in (1, full_count):
                    group = calls[i:i+n]
                    if len(group) != n:
                        continue
                    elapsed = 0.0
                    for call in group:
                        elapsed += call['solver_s']
                    signature = n, elapsed, sum(call['bb_nodes'] for call in group)
                    if signature in by_signature:
                        candidates.append((by_signature[signature], group))
                assert len(candidates) == 1, (method, worker, i, len(candidates))
                oracle, group = candidates[0]
                feasible = oracle['y_min'] is not None
                assert len(group) == (full_count if feasible else 1)
                expected_status = 'kOptimal' if feasible else 'kInfeasible'
                assert all(call['status'].endswith('.' + expected_status) for call in group)
                seconds_to_last = (group[-1]['monotonic_ns'] - terminal['start_monotonic_ns']) / 1e9
                commit_delay = oracle['completed_elapsed_s'] - seconds_to_last
                assert 0 <= commit_delay < 30, (method, worker, i, commit_delay)
                oracle_key = key(oracle)
                assert oracle_key not in method_rows
                row = {'method': method, 'worker': worker, 'first_call': i+1,
                       'key': oracle_key, 'feasible': feasible, 'image': json.dumps(oracle['y_min']),
                       'calls': len(group), 'first_stage_s': group[0]['solver_s'],
                       'tail_s': sum(call['solver_s'] for call in group[1:]),
                       'first_stage_nodes': group[0]['bb_nodes'],
                       'tail_nodes': sum(call['bb_nodes'] for call in group[1:]),
                       'last_call_to_commit_s': commit_delay}
                method_rows[oracle_key] = row
                rows.append(row)
                i += len(group)
        assert len(method_rows) == len(oracles) == 973
        assert sum(row['calls'] for row in method_rows.values()) == terminal['counters']['milp_calls']
        assert math.isclose(math.fsum(row['first_stage_s'] + row['tail_s'] for row in method_rows.values()),
                            terminal['counters']['completed_oracle_solver_s'])
        methods[method] = method_rows
    seq, pair = (methods[m] for m in ('standard', 'block2'))
    assert seq.keys() == pair.keys()
    assert all(seq[k]['image'] == pair[k]['image'] for k in seq)
    write_csv(OUTPUT / f'{scope_name}_stages_by_oracle.csv', rows)
    totals = []
    for method, recovered in methods.items():
        for scope, selected in [('all', list(recovered.values())),
                                ('feasible', [r for r in recovered.values() if r['feasible']])]:
            totals.append({'method': method, 'scope': scope, 'oracles': len(selected),
                           **{field: math.fsum(row[field] for row in selected) for field in
                              ('first_stage_s', 'tail_s', 'first_stage_nodes', 'tail_nodes')}})
    write_csv(OUTPUT / f'{scope_name}_stage_summary.csv', totals)
    if repetition is not None:
        return {r['method']: {field: r[field] for field in ('first_stage_s', 'tail_s')}
                for r in totals if r['scope'] == 'all'}
    return {'common_stage_identical_node_counts': sum(seq[k]['first_stage_nodes'] == pair[k]['first_stage_nodes'] for k in seq),
            'archive_first_stage_increase_s': math.fsum(pair[k]['first_stage_s'] - seq[k]['first_stage_s'] for k in seq),
            'archive_tail_increase_s': math.fsum(pair[k]['tail_s'] - seq[k]['tail_s'] for k in seq),
            'archive_max_log_commit_delay_s': max(r['last_call_to_commit_s'] for r in rows)}


def profile():
    folder = ROOT / 'measurements'
    design = json.loads((folder / 'design.json').read_text())
    rows = read_jsonl(folder / 'profile.jsonl')
    expected = [(p['case'], p['repetition'], n, method) for p in design['order']
                for n, method in enumerate(p['methods'], 1)]
    assert [(row['case'], row['repetition'], row['position'], row['method']) for row in rows] == expected
    planned = {row['case']: row for row in design['sample']}
    by_method = {method: {} for method in METHODS}
    infeasible_count = 0
    for row in rows:
        case = planned[row['case']]
        assert row.get('image') == case['expected_image']
        if case['expected_image'] is None:
            assert len(row['stages']) == 1 and row['stages'][0]['status'].endswith('.kInfeasible')
            infeasible_count += 1
            continue
        tail = row['stages'][1:]
        assert len(tail) == (2 if row['method'] == 'seq' else 1)
        by_method[row['method']][row['case'], row['repetition']] = {
            'stratum': row['stratum'], 'calls': len(tail), 'weight': row.get('weight'),
            **{field: math.fsum(s[field] for s in tail) for field in METRICS}}
    seq, pair, tight = (by_method[m] for m in METHODS)
    assert seq.keys() == pair.keys() == tight.keys() and len(seq) == 108 and infeasible_count == 54
    assert len({pair[k]['weight'] - tight[k]['weight'] for k in seq}) == 1
    totals = []
    for scope in ('all', 'historical_top30', 'remaining_quartiles'):
        for method, mapping in by_method.items():
            keys = [k for k, row in mapping.items() if scope == 'all' or
                    (row['stratum'] == 'historical_top30') == (scope == 'historical_top30')]
            totals.append({'scope': scope, 'method': method, 'blocks': len(keys),
                           **{field: math.fsum(mapping[k][field] for k in keys) for field in ('calls', *METRICS)},
                           'median_cpu_ratio_vs_seq': median(mapping[k]['cpu_s'] / seq[k]['cpu_s'] for k in keys),
                           'median_cpu_ratio_vs_pair': median(mapping[k]['cpu_s'] / pair[k]['cpu_s'] for k in keys),
                           'cpu_faster_than_seq': sum(mapping[k]['cpu_s'] < seq[k]['cpu_s'] for k in keys),
                           'cpu_faster_than_pair': sum(mapping[k]['cpu_s'] < pair[k]['cpu_s'] for k in keys)})
    write_csv(OUTPUT / 'profile_final_block_summary.csv', totals)
    case_rows = []
    for case in sorted({case for case, _ in seq}):
        keys = [k for k in seq if k[0] == case]
        case_rows.append({'case': case, 'stratum': seq[keys[0]]['stratum'], 'repetitions': len(keys),
                          'median_pair_over_seq_cpu': median(pair[k]['cpu_s'] / seq[k]['cpu_s'] for k in keys),
                          'median_tight_over_pair_cpu': median(tight[k]['cpu_s'] / pair[k]['cpu_s'] for k in keys),
                          'ordinary_W': pair[keys[0]]['weight'], 'tight_W': tight[keys[0]]['weight']})
    write_csv(OUTPUT / 'profile_case_ratios.csv', case_rows)
    return {'verified_profile_oracles': len(rows), 'verified_profile_blocks': len(design['order']),
            'feasible_region_count': len(case_rows), 'infeasible_profile_oracles': infeasible_count,
            'case_median_pair_over_seq_cpu': median(r['median_pair_over_seq_cpu'] for r in case_rows),
            'case_median_tight_over_pair_cpu': median(r['median_tight_over_pair_cpu'] for r in case_rows),
            'cases_pair_median_below_seq': sum(r['median_pair_over_seq_cpu'] < 1 for r in case_rows),
            'cases_tight_median_below_pair': sum(r['median_tight_over_pair_cpu'] < 1 for r in case_rows)}


def full_replays():
    folder = ROOT / 'full_runs'
    rows = []
    for rep in (1, 2):
        for method in ('standard', 'block2'):
            path = folder / f'r{rep}_{method}.terminal.json'
            if not path.exists():
                continue
            terminal = json.loads(path.read_text())
            assert terminal['status'] == 'SEARCH_COMPLETED'
            rows.append({'repetition': rep, 'method': method, 'workers': terminal['workers'],
                         'elapsed_s': terminal['elapsed_s'],
                         'milp_calls': terminal['counters']['milp_calls'], 'nodes': terminal['counters']['bb_nodes'],
                         'solver_s': terminal['counters']['completed_oracle_solver_s'],
                         'point_count': terminal['point_count']})
    if rows:
        write_csv(OUTPUT / 'full_two_worker_summary.csv', rows)
    return len(rows)


if __name__ == '__main__':
    result = {**reconstruct(), **profile(), 'full_replay_terminals': full_replays()}
    result['replay_stage_times'] = {r: reconstruct(r) for r in (1, 2)
                                    if all((ROOT/'full_runs'/f'r{r}_{m}.terminal.json').exists()
                                           for m in ('standard', 'block2'))}
    (OUTPUT / 'diagnostic_summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))
