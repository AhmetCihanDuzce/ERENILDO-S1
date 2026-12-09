import collections as co
import hashlib
import json
import math
from pathlib import Path
import statistics as st
import sys
import zipfile

paths=json.loads(sys.argv[1])
out=Path(sys.argv[2])
HOST='19f1a450648b'
FP=HOST+'-8a03e76d12ab'
METHODS=('seq','pair','pair_tight','rho','native','all','all_tight','dpa_ts','dpa_a')
PROFILE=('seq','pair','pair_tight')

def finite(x):
    return isinstance(x,(int,float)) and math.isfinite(x)

def stats(xs):
    ys=list(xs)
    assert all(finite(y) for y in ys)
    return dict(n=len(ys),median=st.median(ys),low=min(ys),high=max(ys)) if ys else None

def read_archive(key,panel):
    f=Path(paths[key])
    with zipfile.ZipFile(f) as z:
        assert z.testzip() is None,key
        members=z.namelist()
        assert len(set(members))==len(members)
        summary=json.loads(z.read('summary.json'))
        assert (summary['host'],summary['fingerprint'])==(HOST,FP)
        schedule=json.loads(z.read('SCHEDULE.json'))
        protocol=json.loads(z.read('PROTOCOL.json'))
        jobs=[j for b in schedule for j in b['jobs'] if j['panel']==panel]
        expected={f"results/{panel}/{j['run_id']}.json":j for j in jobs}
        assert len(jobs)==len(expected)
        assert set(expected)=={n for n in members if n.startswith(f'results/{panel}/')}
        result=[]
        for member,j in expected.items():
            x=json.loads(z.read(member))
            assert all(x[i]==j[i] for i in ('instance','method','workers','rep','profile'))
            assert x['environment']['hostname']==HOST and x['source_sha256']==protocol['source_sha256']
            assert x['cohort_id']==protocol['cohort_id'] and (x['role'],x['workers'])==(panel,1)
            assert x['status'] in ('COMPLETED','UNSAFE_SCALING') and finite(x['elapsed_s']) and x['elapsed_s']>0
            x['record']=member
            result.append(x)
    return result,dict(archive=f.name,sha256=hashlib.sha256(f.read_bytes()).hexdigest(),count=len(result))

def coeff(x):
    if x['status']=='UNSAFE_SCALING':
        return int(x['error']['diagnostic']['max_abs_integer_coefficient'])
    z=x.get('max_abs_coefficient')
    if x['method']!='native' and finite(z) and z>0:return z
    return None

def a_weight(x):
    if x['status']=='UNSAFE_SCALING':
        return [int(x['error']['diagnostic']['context']['weights'][-1])]
    return [int(e['weights'][-1]) for e in x.get('events',[]) if e.get('weights')]

def amap(x):
    events=x.get('events',[])
    return {_canon(e['combo']):_img(e) for e in events}

def _canon(combo):
    return json.dumps(combo,separators=(',',':'))

def _img(event):
    return tuple(event['y']) if event.get('y') is not None else None

def solve_unit(x):
    m=x['method']
    if m.startswith('dpa'):
        return x['calls'],x['solver_s'],'DPA calls (including range initialization)'
    if m=='native':
        return x['api_calls'],x['counters']['solver_s'],'HiGHS API invocations'
    return x['milp_calls'],x['counters']['solver_s'],'Explicit PEA MILP calls'

def map_benchmark(x):
    pairs=amap(x)
    assert len(pairs)==len(x['events'])==x['counters']['oracles']
    return pairs

def summarize_ablation():
    data=[]; ledger=[]; records=[]
    for key,idx in [('ab47',47),('ab76',76),('ab57',57)]:
        arr,ref=read_archive(key,'ablation')
        ledger.append(ref)
        assert len(arr)==45
        comparisons=co.defaultdict(dict)
        for x in arr:
            comparisons[x['rep']][x['method']]=x
        assert set(comparisons)==set(range(1,6)) and all(set(d)==set(METHODS) for d in comparisons.values())
        for rep,group in sorted(comparisons.items()):
            reference={tuple(y) for y in group['seq']['points']}
            std=map_benchmark(group['seq'])
            for method,x in group.items():
                if x['status']!='COMPLETED':
                    assert method in ('all','all_tight') and x.get('api_calls')==0
                    assert 'UnsafeScaling' in x['error']['reason']
                    records.append(dict(index=idx,method=method,rep=rep,status=x['status'],elapsed=x['elapsed_s'],max_coeff=coeff(x),max_weight=max(a_weight(x)),pic=None))
                    continue
                assert x['reference_match'] is True and reference=={tuple(y) for y in x['points']}
                if not method.startswith('dpa'):
                    assert map_benchmark(x)==std,(idx,rep,method)
                    assert x['oracle_reference_match'] is True
                c,t,unit=solve_unit(x)
                assert c>0 and finite(t) and t>=0
                records.append(dict(index=idx,method=method,rep=rep,status=x['status'],elapsed=x['elapsed_s'],calls=c,solver=t,ms_per_call=1000*t/c,unit=unit,max_coeff=coeff(x),max_weight=max(a_weight(x),default=None),pic=len(reference),rho=x.get('rho')))
        for method in METHODS:
            rows=[r for r in records if r['index']==idx and r['method']==method]
            done=[r for r in rows if r['status']=='COMPLETED']
            halted=[r for r in rows if r['status']=='UNSAFE_SCALING']
            assert len(rows)==5 and len(done) in (0,5)
            series=lambda name,group:stats(r[name] for r in group if r.get(name) is not None)
            data.append(dict(index=idx,instance=arr[0]['instance'],p=arr[0]['p'],method=method,
              completed=len(done),guard=len(halted),elapsed=series('elapsed',done),stopped=series('elapsed',halted),
              calls=series('calls',done),spc=series('ms_per_call',done),solver=series('solver',done),
              coeff=series('max_coeff',rows),weight=series('max_weight',rows),rho=series('rho',done),
              points=series('pic',done),unit=done[0]['unit'] if done else None))
    assert sum(r['completed'] for r in data)==120 and sum(r['guard'] for r in data)==15
    return data,ledger,records

def stage_filter(x,event):
    ls=('f2','f1') if x['method']=='seq' else ('aggregate_2',)
    last=[z for z in event['stages'] if z['label'] in ls]
    assert tuple(z['label'] for z in last)==ls
    assert all(finite(z['solver_s']) and z['solver_s']>=0 for z in last)
    return last

def strict_counter(groups,field):
    return all(isinstance(z.get(field),int) and z[field]>=0 for group in groups for z in group)

def summarize_micro():
    data=[];ledger=[];records=[]
    for idx,keys in [(48,('m48','m48x')),(49,('m49','m49x')),(50,('m50',)),(51,('m51',))]:
        byrep=co.defaultdict(dict)
        for key in keys:
            rows,ref=read_archive(key,'microanalysis')
            ledger.append(ref)
            for x in rows:
                assert x['status']=='COMPLETED' and x['p']==3 and x['profile'] is True
                assert x['method'] not in byrep[x['rep']]
                byrep[x['rep']][x['method']]=x
        assert set(byrep)=={1,2,3} and all(set(d)==set(PROFILE) for d in byrep.values())
        for rep,group in sorted(byrep.items()):
            lookup={m:{_canon(e['combo']):e for e in x['events']} for m,x in group.items()}
            keymap={k:_img(e) for k,e in lookup['seq'].items()}
            for m in PROFILE:
                x=group[m]
                assert len(lookup[m])==len(x['events'])==x['counters']['oracles']
                assert {k:_img(e) for k,e in lookup[m].items()}==keymap,(idx,rep,m)
                assert {tuple(y) for y in x['points']}=={tuple(y) for y in group['seq']['points']}
            keys=[k for k,img in keymap.items() if img is not None]
            infeas=len(keymap)-len(keys)
            assert len(keys)==group['seq']['counters']['feasible']
            st_map={m:{k:stage_filter(group[m],lookup[m][k]) for k in keys} for m in PROFILE}
            nodes=[k for k in keys if strict_counter([st_map[m][k] for m in PROFILE],'bb_nodes')]
            lp=[k for k in keys if strict_counter([st_map[m][k] for m in PROFILE],'simplex_iterations')]
            for m,x in group.items():
                stage_totals=co.defaultdict(float)
                first=[]
                for e in lookup[m].values():
                    for z in e['stages']:stage_totals[z['label']]+=z['solver_s']
                    r=[z['solver_s'] for z in e['stages'] if z['label']=='f3']
                    assert len(r)==1
                    first+=r
                whole=math.fsum(stage_totals.values())
                assert math.isclose(whole,x['counters']['solver_s'],rel_tol=1e-12,abs_tol=1e-9),(idx,rep,m)
                calls=x['milp_calls']
                assert calls==(3*len(keys)+infeas if m=='seq' else 2*len(keys)+infeas)
                chosen=[z for k in keys for z in st_map[m][k]]
                time=math.fsum(z['solver_s'] for z in chosen)
                assert math.isclose(time+math.fsum(first),whole,rel_tol=1e-12,abs_tol=1e-9)
                weight=[int(z['weights'][-1]) for z in chosen if z.get('weights')]
                coeffs=[z['max_abs_coefficient'] for z in chosen]
                records.append(dict(index=idx,instance=x['instance'],method=m,rep=rep,events=len(keymap),feasible=len(keys),refs=x.get('oracle_reference_match'),points=x['point_count'],
                    final_s=time,f2_s=stage_totals.get('f2'),f1_s=stage_totals.get('f1'),f3_s=math.fsum(first),
                    whole_s=whole,elapsed_s=x['elapsed_s'],calls=calls,ms_call=1000*whole/calls,
                    nodes=sum(z['bb_nodes'] for k in nodes for z in st_map[m][k]),node_coverage=len(nodes),
                    iterations=sum(z['simplex_iterations'] for k in lp for z in st_map[m][k]),lp_coverage=len(lp),
                    weight=stats(weight),coefficient=stats(coeffs)))
        for m in PROFILE:
            rows=[x for x in records if x['index']==idx and x['method']==m]
            paired=[x for x in records if x['index']==idx and x['method']=='seq']
            assert all(row['rep']==std['rep'] for row,std in zip(rows,paired))
            ratios=[row['final_s']/std['final_s'] for row,std in zip(rows,paired)]
            er=[row['elapsed_s']/std['elapsed_s'] for row,std in zip(rows,paired)]
            cr=[row['ms_call']/std['ms_call'] for row,std in zip(rows,paired)]
            fields=('events','feasible','points','final_s','f2_s','f1_s','f3_s','whole_s','elapsed_s','calls','ms_call','nodes','node_coverage','iterations','lp_coverage')
            data.append(dict(index=idx,method=m,instance=rows[0]['instance'],reps=len(rows),ref_maps=sum(x['refs'] is True for x in rows),**{f:stats(z[f] for z in rows if z[f] is not None) for f in fields},
                weight_range=[min(z['weight']['low'] for z in rows),max(z['weight']['high'] for z in rows)] if m!='seq' else None,
                coeff_range=[min(z['coefficient']['low'] for z in rows),max(z['coefficient']['high'] for z in rows)],
                final_ratio=stats(ratios),elapsed_ratio=stats(er),percall_ratio=stats(cr)))
    assert len(records)==36 and all(x['reps']==3 for x in data)
    return data,ledger,records

a,al,ar=summarize_ablation()
m,ml,mr=summarize_micro()
hard=[]
with zipfile.ZipFile(paths['m48']) as z:
    p=json.loads(z.read('PROTOCOL.json'))
    s=json.loads(z.read('summary.json'))
    assert (s['host'],s['fingerprint'])==(HOST,FP)
    rows=co.defaultdict(dict)
    schedule=json.loads(z.read('SCHEDULE.json'))
    for j in [j for b in schedule for j in b['jobs'] if j['panel']=='hard_repeats']:
        x=json.loads(z.read(f"results/hard_repeats/{j['run_id']}.json"))
        assert all(x[f]==j[f] for f in ('instance','method','workers','rep'))
        assert x['status']=='COMPLETED' and x['source_sha256']==p['source_sha256']
        assert x['environment']['hostname']==HOST and finite(x['elapsed_s']) and x['elapsed_s']>0
        assert x['method'] not in rows[x['workers'],x['rep']]
        rows[x['workers'],x['rep']][x['method']]=x
    assert set(rows)=={(w,r) for w in (1,2,4) for r in range(1,6)}
    for w in (1,2,4):
        pairs=[rows[w,rep] for rep in range(1,6)]
        for x in pairs:
            assert set(x)=={'seq','pair'}
            assert map_benchmark(x['seq'])==map_benchmark(x['pair'])
            assert {tuple(v) for v in x['seq']['points']}=={tuple(v) for v in x['pair']['points']}
        hard.append(dict(workers=w,reps=len(pairs),seq=stats(x['seq']['elapsed_s'] for x in pairs),
            pair=stats(x['pair']['elapsed_s'] for x in pairs),
            ratio=stats(x['pair']['elapsed_s']/x['seq']['elapsed_s'] for x in pairs),
            percall_ratio=stats((x['pair']['counters']['solver_s']/x['pair']['milp_calls'])/(x['seq']['counters']['solver_s']/x['seq']['milp_calls']) for x in pairs)))
out.write_text(json.dumps(dict(ab=a,micro=m,hard=hard,manifest=al+ml,ab_reps=ar,micro_reps=mr),ensure_ascii=False,indent=2))
for x in a:
 def v(k):return None if x[k] is None else x[k]['median']
 print('A',x['index'],x['method'],x['completed'],x['guard'],v('elapsed'),v('calls'),v('spc'),v('weight'),v('coeff'))
for x in m:
 def v(k):return None if x[k] is None else x[k]['median']
 print('M',x['index'],x['method'],v('events'),v('feasible'),v('f2_s'),v('f1_s'),v('final_s'),v('whole_s'),v('elapsed_s'),v('nodes'),v('node_coverage'),v('iterations'),v('lp_coverage'),v('final_ratio'),v('elapsed_ratio'),v('percall_ratio'),x['weight_range'],x['ref_maps'])

