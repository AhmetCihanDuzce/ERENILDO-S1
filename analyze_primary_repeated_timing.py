from zipfile import ZipFile
from io import BytesIO
from pathlib import Path
import json
import numpy as np
import pandas as pd
import argparse
parser=argparse.ArgumentParser(description='Summarize existing repeated timing archives; no solver execution.')
parser.add_argument('--s2',required=True,type=Path,help='Extracted Supplementary_S2 directory or its ZIP archive')
parser.add_argument('--out',required=True,type=Path,help='Output directory')
args=parser.parse_args()
root=args.out
root.mkdir(parents=True,exist_ok=True)
class DirectorySource:
    def __init__(self,path): self.path=path
    def __enter__(self): return self
    def __exit__(self,*_): pass
    def namelist(self): return [f.relative_to(self.path).as_posix() for f in self.path.rglob('*') if f.is_file()]
    def read(self,name): return (self.path/name).read_bytes()
source=DirectorySource(args.s2) if args.s2.is_dir() else ZipFile(args.s2)
with source as z:
    prefix=next(n.removesuffix('timing_pairs.csv') for n in z.namelist() if n.endswith('/revision_timing/timing_pairs.csv') or n=='revision_timing/timing_pairs.csv')
    pairs=pd.read_csv(BytesIO(z.read(prefix+'timing_pairs.csv')))
    cells=pd.read_csv(BytesIO(z.read(prefix+'timing_cells.csv')))
    speed=pd.read_csv(BytesIO(z.read(prefix+'timing_speedups.csv')))
    records=[]
    archives=[n for n in z.namelist() if n.startswith(prefix+'archives/') and n.endswith('.zip')]
    assert len(archives)==85
    for i,name in enumerate(archives):
        with ZipFile(BytesIO(z.read(name))) as q:
            for n in q.namelist():
                if n.startswith('results/primary/') and n.endswith('.json'):
                    d=json.loads(q.read(n))
                    if d.get('role')!='primary': continue
                    # The 3,594 published primary timings are complete reference matches.
                    assert d['status']=='COMPLETED' and d['reference_match'] is True
                    assert d['pending']==d['active']==0
                    assert d['engine']=='highs116'
                    assert d['milp_calls']==d['counters']['committed_api_calls']
                    assert d['counters']['solver_s']>0
                    records.append(dict(instance=d['instance'],workers=d['workers'],repetition=d['rep'],method=d['method'],elapsed=d['elapsed_s'],solver=d['counters']['solver_s'],calls=d['milp_calls'],feasible=d['counters']['feasible'],infeasible=d['counters']['infeasible'],point_count=d['point_count'],host=d['environment']['hostname'],archive=Path(name).name,record=n))
        if (i+1)%10==0: print('archives',i+1,'runs',len(records),flush=True)
r=pd.DataFrame(records)
assert len(r)==3594
assert (r.groupby(['instance','method'])[['calls','feasible','infeasible','point_count']].nunique()==1).all().all()
assert not r.duplicated(['instance','workers','repetition','method']).any()
key=['instance','workers','repetition']
wide=r.pivot(index=key,columns='method',values=['elapsed','solver','calls','feasible','infeasible','point_count','host'])
wide.columns=['_'.join(c) for c in wide.columns];wide=wide.reset_index()
df=pairs.merge(wide,on=key,validate='one_to_one')
assert len(df)==1797
assert np.allclose(df.seq_s,df.elapsed_seq.astype(float),rtol=1e-12)
assert np.allclose(df.pair_s,df.elapsed_pair.astype(float),rtol=1e-12)
assert (df.host_seq==df.host_pair).all()
assert r.groupby('instance').host.nunique().max()==1
assert (df.feasible_seq==df.feasible_pair).all() and (df.infeasible_seq==df.infeasible_pair).all() and (df.point_count_seq==df.point_count_pair).all()
assert (df.calls_seq-df.calls_pair==df.feasible_seq).all()
for col in ['solver_seq','solver_pair','calls_seq','calls_pair','feasible_seq','infeasible_seq','point_count_seq']:
    df[col]=pd.to_numeric(df[col])
df['solver_ratio']=df.solver_pair/df.solver_seq
df['call_reduction_pct']=100*(df.calls_seq-df.calls_pair)/df.calls_seq
df['mean_call_ratio']=(df.solver_pair/df.calls_pair)/(df.solver_seq/df.calls_seq)
keyc=['instance','workers']
ar=df.groupby(keyc).agg(solver_ratio_median=('solver_ratio','median'),solver_ratio_min=('solver_ratio','min'),solver_ratio_max=('solver_ratio','max'),call_reduction_pct=('call_reduction_pct','first'),call_min=('call_reduction_pct','min'),call_max=('call_reduction_pct','max'),mean_call_ratio_median=('mean_call_ratio','median'),calls_seq=('calls_seq','first'),calls_pair=('calls_pair','first')).reset_index()
assert np.allclose(ar.call_min,ar.call_max)
c=cells.merge(ar,on=keyc,validate='one_to_one')
assert len(c)==255
assert c[c.workers==1].calls_seq.sum()==179507 and c[c.workers==1].calls_pair.sum()==135892
checks=df.groupby(keyc).pair_over_seq.agg(['median','min','max']).reset_index().merge(c,on=keyc)
for a,b in [('median','pair_over_seq_median'),('min','pair_over_seq_min'),('max','pair_over_seq_max')]:
    assert np.allclose(checks[a],checks[b],rtol=1e-12)
assert (c.pair_over_seq_median<1).sum()==240
assert ((c.pair_over_seq_min<1)&(c.pair_over_seq_max>1)).sum()==115
# Same weighting for each instance despite different repetition counts.
g=['family','objectives','problem_size']
per_worker=c.groupby(g+['workers']).agg(B=('instance','nunique'),median_ratio=('pair_over_seq_median','median'),min_ratio=('pair_over_seq_min','min'),max_ratio=('pair_over_seq_max','max'),median_solver_ratio=('solver_ratio_median','median'),median_mean_call_ratio=('mean_call_ratio_median','median'),n_below=('pair_over_seq_median',lambda x:(x<1).sum()),n_straddles=('pair_over_seq_min','size')).reset_index()
per_worker=per_worker.drop(columns='n_straddles')
# For joint summary: geometric mean across workers within each matched repetition.
assert (df.groupby(['instance','repetition']).workers.nunique()==3).all()
joint=df.groupby(g+['instance','repetition']).pair_over_seq.apply(lambda x:np.exp(np.log(x).mean())).rename('joint_ratio').reset_index()
ji=joint.groupby(g+['instance']).joint_ratio.agg(['median','min','max']).reset_index()
j=ji.groupby(g).agg(B=('instance','nunique'),median_ratio=('median','median'),min_ratio=('min','min'),max_ratio=('max','max'),n_below=('median',lambda x:(x<1).sum())).reset_index()
r.to_csv(root/'repeated_run_extraction.csv',index=False)
df.to_csv(root/'repeated_paired_solver_and_elapsed.csv',index=False)
c.to_csv(root/'repeated_cell_summaries.csv',index=False)
per_worker.to_csv(root/'table5.csv',index=False)
j.to_csv(root/'table6.csv',index=False)
print('VERIFIED',len(r),len(df),len(c),'hosts',r.host.nunique())
print('median solver ratio < 1:',(c.solver_ratio_median<1).sum())
print('median solver ratio < 1 and elapsed ratio > 1:',((c.solver_ratio_median<1)&(c.pair_over_seq_median>1)).sum())
print('ratio extrema',c[['pair_over_seq_min','pair_over_seq_max','solver_ratio_min','solver_ratio_max']].agg(['min','max']))
print('TABLE5\n',per_worker.round(3).to_string(index=False))
print('TABLE6\n',j.round(3).to_string(index=False))
print('SPEEDUPS\n',speed[speed.workers==4].groupby(g+['method']).speedup_median.median().round(3).to_string())
