"""Audit historic synchrony and the paired first-stage timing experiment."""

import csv
import gzip
import json
import math
from pathlib import Path
from statistics import median

import numpy as np

ROOT = Path(__file__).resolve().parent
PRIOR = ROOT / 'prior'
OUT = ROOT / 'analysis'
OUT.mkdir(exist_ok=True)


def csv_rows(path):
    with path.open(newline='') as source:
        return list(csv.DictReader(source))


def json_rows(path):
    with path.open() as source:
        return [json.loads(line) for line in source]


def write_csv(path, rows):
    with path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def bin_totals(intervals, span):
    active = np.zeros(span)
    slow = np.zeros(span)
    for row in intervals:
        start = max(0, row['start_s'])
        end = row['end_s']
        for bin_id in range(int(start), min(span, math.ceil(end))):
            overlap = max(0, min(end, bin_id+1) - max(start, bin_id))
            active[bin_id] += overlap
            if row['slow']:
                slow[bin_id] += overlap
    return active, slow


def burden_correlation(a, b):
    observed = (a[0] >= .25) & (b[0] >= .25)
    if np.count_nonzero(observed) < 20:
        return None, int(np.count_nonzero(observed))
    return float(np.corrcoef(a[1][observed]/a[0][observed], b[1][observed]/b[0][observed])[0,1]), int(np.count_nonzero(observed))


def timeline():
    prior = csv_rows(PRIOR/'analysis'/'historical_stages_by_oracle.csv')
    control = {r['key']:r for r in prior if r['method']=='standard'}
    historical = [r for r in prior if r['method']=='block2']
    logs = PRIOR/'inputs'
    prefix = logs/'KP_n40_p3_i1_block2_w2'
    with gzip.open(f'{prefix}.terminal.json.gz', 'rt') as stream:
        terminal = json.load(stream)
    t0 = terminal['start_monotonic_ns']
    raw = {w:json_rows(Path(f'{prefix}.worker{w}.calls.jsonl')) for w in range(2)}
    span = math.ceil(terminal['elapsed_s'])
    intervals = []
    for row in historical:
        worker = int(row['worker'])
        c = raw[worker][int(row['first_call'])-1]
        baseline = control[row['key']]
        a = float(baseline['first_stage_s'])
        b = float(row['first_stage_s'])
        assert c['solver_s'] == b and row['first_stage_nodes'] == baseline['first_stage_nodes']
        end = (c['monotonic_ns'] - t0)/1e9
        intervals.append({'worker':worker, 'key':row['key'], 'start_s':end-b, 'end_s':end,
                          'standard_first_s':a, 'aggregation_first_s':b, 'ratio':b/a,
                          'extra_s':b-a, 'nodes':c['bb_nodes'], 'slow':int(b >= 2*a and b-a >= .1)})
    assert len(intervals) == len(control) == 973
    write_csv(OUT/'historical_first_stage_timeline.csv',sorted(intervals,key=lambda r:r['end_s']))
    a,b = [bin_totals([r for r in intervals if r['worker']==w],span) for w in range(2)]
    simultaneous, bins = burden_correlation(a,b)
    shifts = [burden_correlation(a, tuple(np.roll(value, k) for value in b))[0] for k in range(1,span)]
    shifts = [v for v in shifts if v is not None and math.isfinite(v)]
    bin_rows = [{'second':i,'w0_active_s':a[0][i],'w0_slow_s':a[1][i],
                 'w1_active_s':b[0][i],'w1_slow_s':b[1][i]} for i in range(span)]
    write_csv(OUT/'historical_one_second_bins.csv',bin_rows)
    peak = max(range(0,span,10), key=lambda t: math.fsum(r['extra_s'] for r in intervals if t<=r['end_s']<t+10))
    return {'historical_flagged':sum(r['slow'] for r in intervals), 'overlap_bins':bins,
            'synchrony_correlation':simultaneous, 'shift_reference_median':median(shifts),
            'shift_reference_q95':float(np.quantile(shifts,.95)),
            'peak_10_second_window_start':peak,
            'peak_extra_s_by_worker':[math.fsum(r['extra_s'] for r in intervals if r['worker']==w and peak<=r['end_s']<peak+10) for w in range(2)]}


def ratio_summary(pairs):
    q = {}
    for field in ('wall_s','cpu_s'):
        ratio = [b['f3'][field]/a['f3'][field] for a,b in pairs]
        q[f'median_{field}_ratio'] = median(ratio)
        q[f'q25_{field}_ratio'] = float(np.quantile(ratio,.25))
        q[f'q75_{field}_ratio'] = float(np.quantile(ratio,.75))
        q[f'total_{field}_ratio'] = math.fsum(b['f3'][field] for _,b in pairs)/math.fsum(a['f3'][field] for a,_ in pairs)
    q['identical_nodes'] = sum(a['f3']['nodes']==b['f3']['nodes'] for a,b in pairs)
    q['identical_iterations'] = sum(a['f3']['simplex_iterations']==b['f3']['simplex_iterations'] for a,b in pairs)
    q['median_extra_runqueue_ms'] = median((b['runqueue_wait_ns']-a['runqueue_wait_ns'])/1e6 for a,b in pairs) if all(a['runqueue_wait_ns'] is not None and b['runqueue_wait_ns'] is not None for a,b in pairs) else None
    return q


def measured():
    data = ROOT/'measurements'
    design = json.loads((data/'design.json').read_text())
    trial = design['trial']
    criteria = {x['case']:x for x in design['sample']}
    by_cell = {}
    rows = []
    for task in trial:
        r,w,h = (task[field] for field in ('repetition','workers','history'))
        folder = data/f'r{r}_w{w}_{h}'
        assert json.loads((folder/'status.json').read_text())['status']=='VERIFIED'
        cell = {}
        for lane in range(2):
            stream = json_rows(folder/f'lane{lane}.jsonl')
            assert [s['case'] for s in stream] == task['streams'][lane]
            for i,s in enumerate(stream):
                truth = criteria[s['case']]['expected_image']
                first = s['f3']
                assert first['status'].endswith('.kInfeasible' if truth is None else '.kOptimal')
                assert truth is None or first['image'][2]==truth[2]
                assert s['previous_case']==(None if i==0 else stream[i-1]['case'])
                assert s['cpu']==design['cpus'][lane]
                if s['index']>0 and truth is not None:
                    cell[s['case']]=s
                rows.append({'repetition':r,'workers':w,'history':h,'case':s['case'],'lane':lane,
                             'position':i,'feasible':truth is not None,'runqueue_wait_ns':s['runqueue_wait_ns'],
                             **{k:first[k] for k in ('wall_s','cpu_s','simplex_iterations','nodes')}})
        by_cell[r,w,h] = cell
    write_csv(OUT/'the_common_first_stage.csv',rows)
    comparisons = [(f'workers{w}_{test}_vs_{base}', (w,base), (w,test)) for w in (1,2)
                   for base,test in (('fresh','standard_history'),('fresh','aggregation_history'),('standard_history','aggregation_history'))]
    comparisons += [(f'workers2_vs_workers1_{h}',(1,h),(2,h)) for h in ('fresh','standard_history','aggregation_history')]
    pooled = []
    each_rep = []
    for name,base,test in comparisons:
        collected = []
        for rep in range(1,7):
            a,b = by_cell[rep,*base],by_cell[rep,*test]
            assert a.keys()==b.keys()
            pairs = [(a[k],b[k]) for k in a]
            assert all(x['lane']==y['lane'] and x['previous_case']==y['previous_case'] and
                       x['f3']['upper']==y['f3']['upper'] and x['f3']['objective']==y['f3']['objective'] for x,y in pairs)
            collected.extend(pairs)
            each_rep.append({'comparison':name,'repetition':rep,'n':len(pairs),**ratio_summary(pairs)})
        pooled.append({'comparison':name,'n':len(collected),**ratio_summary(collected)})
    write_csv(OUT/'paired_first_stage_comparisons.csv',pooled)
    write_csv(OUT/'paired_first_stage_by_repetition.csv',each_rep)
    return {'controlled_calls':len(rows),'controlled_blocks':len(trial),
            'controlled_nonzero_runqueue_records':sum(bool(row['runqueue_wait_ns']) for row in rows),
            'comparisons':pooled}


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--archive-only', action='store_true')
    args = parser.parse_args()
    result = {'archive':timeline()}
    if not args.archive_only:
        result['controlled'] = measured()
    (OUT/'summary.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    print(json.dumps(result,indent=2,allow_nan=False))
