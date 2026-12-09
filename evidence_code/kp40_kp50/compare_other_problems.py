"""Scan validated S2 timing tables and reconstruct KP50's archived common stage."""

from collections import defaultdict
import csv
import gzip
from hashlib import sha256
import json
import math
from pathlib import Path
from zipfile import ZipFile

import numpy as np

from analyze_first_stage import OUT, bin_totals, burden_correlation, write_csv

ROOT = Path(__file__).resolve().parent
TABLE_NAMES = {
    'cells': 'revision_timing/timing_cells.csv',
    'pairs': 'revision_timing/timing_pairs.csv',
    'original': 'archive_code_data/BASE_V08/legacy_V07_primary_panel/expected/ALL_255_PAIRS.csv',
    'fixed_budget': 'tables/11_FIXED_BUDGET_PAIRS.csv',
    'larger': 'tables/12_LARGER_INPUT_PAIRS.csv',
}


def extract_evidence():
    target = ROOT/'other_inputs'
    target.mkdir(exist_ok=True)
    with ZipFile(ROOT/'source'/'Axioms_4723891_Supplementary_S2_v8.zip') as z:
        prefix = 'Supplementary_S2/'
        manifest = json.loads(z.read(prefix+'MANIFEST_SHA256.json'))
        names = [f'records/larger_inputs/KP50/runs/KP_n50_p3_i1_{method}_w2.{suffix}'
                 for method in ('standard','block2') for suffix in ('terminal.json.gz','oracles.jsonl',
                                                                      'worker0.calls.jsonl','worker1.calls.jsonl')]
        copies = {**TABLE_NAMES, **{Path(name).name:name for name in names}}
        readme = {}
        for output, name in copies.items():
            payload = z.read(prefix+name)
            assert sha256(payload).hexdigest()==manifest[name]
            local = output+'.csv' if output in TABLE_NAMES else output
            (target/local).write_bytes(payload)
            readme[local]={'S2_path':name,'sha256':manifest[name]}
        (target/'source_manifest.json').write_text(json.dumps(readme,indent=2)+'\n')


def read_jsonl(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def reconstruct_other():
    target = ROOT/'other_inputs'
    evidence = []
    for method, count in [('standard',3),('block2',2)]:
        base = target/f'KP_n50_p3_i1_{method}_w2'
        terminal = json.loads(gzip.decompress(Path(f'{base}.terminal.json.gz').read_bytes()))
        oracles = read_jsonl(Path(f'{base}.oracles.jsonl'))
        assert len(oracles)==1015 and terminal['status']=='SEARCH_COMPLETED'
        signatures = defaultdict(list)
        for row in oracles:
            signatures[row['calls'],row['solver_s'],row['nodes']].append(row)
        observations = {}
        for worker in range(2):
            raw = read_jsonl(Path(f'{base}.worker{worker}.calls.jsonl'))
            index = 0
            while index < len(raw):
                candidates = []
                for n in (1,count):
                    group = raw[index:index+n]
                    if len(group)!=n:
                        continue
                    total = 0.
                    for call in group:
                        total += call['solver_s']
                    sig = (n,total,sum(call['bb_nodes'] for call in group))
                    for row in signatures[sig]:
                        end = (group[-1]['monotonic_ns']-terminal['start_monotonic_ns'])/1e9
                        if 0 <= row['completed_elapsed_s'] - end < 30:
                            candidates.append((row,group))
                assert len(candidates)==1, (method,worker,index,len(candidates))
                row,group=candidates[0]
                k=json.dumps(row['combo'],separators=(',',':'))
                assert k not in observations and len(group)==(1 if row['y_min'] is None else count)
                observations[k]={'image':row['y_min'],'first_s':group[0]['solver_s'],
                                 'tail_s':sum(r['solver_s'] for r in group[1:]),
                                 'first_nodes':group[0]['bb_nodes'],'worker':worker,
                                 'end_s':(group[0]['monotonic_ns']-terminal['start_monotonic_ns'])/1e9}
                index+=len(group)
        assert len(observations)==len(oracles)
        assert math.isclose(math.fsum(x['first_s']+x['tail_s'] for x in observations.values()),terminal['counters']['completed_oracle_solver_s'])
        evidence.append(observations)
    seq, pair = evidence
    assert seq.keys()==pair.keys() and all(seq[k]['image']==pair[k]['image'] for k in seq)
    total = [{'method':m, 'oracle_count':len(obs), 'first_s':math.fsum(v['first_s'] for v in obs.values()),
              'tail_s':math.fsum(v['tail_s'] for v in obs.values())} for m,obs in zip(('standard','block2'),evidence,strict=True)]
    write_csv(OUT/'kp50_archived_stage_summary.csv',total)
    intervals=[{'key':k,'worker':b['worker'],'start_s':b['end_s']-b['first_s'],'end_s':b['end_s'],
                'standard_first_s':seq[k]['first_s'],'aggregation_first_s':b['first_s'],
                'slow':int(b['first_s']>=2*seq[k]['first_s'] and b['first_s']-seq[k]['first_s']>=.1)} for k,b in pair.items()]
    write_csv(OUT/'kp50_archived_first_stage_timeline.csv',sorted(intervals,key=lambda r:r['end_s']))
    span=math.ceil(max(r['end_s'] for r in intervals))
    x,y=[bin_totals([r for r in intervals if r['worker']==w],span) for w in range(2)]
    correlation,bins=burden_correlation(x,y)
    shifts=[burden_correlation(x,tuple(np.roll(item,k) for item in y))[0] for k in range(1,span)]
    shifts=[v for v in shifts if v is not None and math.isfinite(v)]
    return {'totals':total,'same_first_stage_node_count':sum(seq[k]['first_nodes']==pair[k]['first_nodes'] for k in seq),
            'flagged':sum(r['slow'] for r in intervals),'overlap_bins':bins,'synchrony':correlation,
            'shift_reference_q95':float(np.quantile(shifts,.95))}


def scan():
    target = ROOT/'other_inputs'
    maxima=[]
    for cohort, ratio_col, s_col, a_col in [('cells','pair_over_seq_median','seq_s_median','pair_s_median'),
                                             ('pairs','pair_over_seq','seq_s','pair_s'),
                                             ('original','time_ratio','standard_wall_s','block2_wall_s')]:
        with (target/f'{cohort}.csv').open(newline='') as stream:
            rows=list(csv.DictReader(stream))
        n=len(rows)
        slow=sum(float(r[ratio_col])>1 for r in rows)
        row=max(rows,key=lambda r:float(r[ratio_col]))
        maxima.append({'cohort':cohort,'n':n,'slow':slow,'instance':row['instance'],'workers':row['workers'],
                       'repetition':row.get('repetition',''),'ratio':float(row[ratio_col]),'standard_s':float(row[s_col]),'eren_ildo_s':float(row[a_col])})
    write_csv(OUT/'other_cohort_maxima.csv',maxima)
    return maxima


if __name__=='__main__':
    if not (ROOT/'other_inputs'/'source_manifest.json').is_file():
        extract_evidence()
    result={'maxima':scan(),'kp50':reconstruct_other()}
    (OUT/'other_summary.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))
