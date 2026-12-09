"""Exact integer data and binary formulations used by the revision experiments."""
from dataclasses import dataclass
import itertools,json
from pathlib import Path
import numpy as np

@dataclass
class Model:
    C: np.ndarray
    A: np.ndarray
    lo: np.ndarray
    hi: np.ndarray
    spec: dict
    @property
    def p(self):return self.C.shape[0]
    @property
    def nvar(self):return self.C.shape[1]

def build(spec,formulation=None):
    family=spec['problem'];p,n=int(spec['p']),int(spec['n'])
    rows=[];lo=[];hi=[]
    if family=='KP':
        C=-np.asarray(spec['profits'],dtype=np.int64)
        rows=[np.asarray(spec['weights'],dtype=np.int64)];lo=[-np.inf];hi=[int(spec['capacity'])]
    elif family=='AP':
        C=np.asarray(spec['costs'],dtype=np.int64).reshape(p,n*n)
        for i in range(n):
            r=np.zeros(n*n,dtype=np.int64);r[i*n:(i+1)*n]=1;rows.append(r);lo.append(1);hi.append(1)
        for j in range(n):
            r=np.zeros(n*n,dtype=np.int64);r[j::n]=1;rows.append(r);lo.append(1);hi.append(1)
    elif family=='TSP':
        form=formulation or spec['formulation'];arcs=[(i,j) for i in range(n) for j in range(n) if i!=j]
        na=len(arcs);bits=(n-1).bit_length();nv=na if form=='dfj_dense' else na+(n-1)*bits
        C=np.zeros((p,nv),dtype=np.int64);costs=np.asarray(spec['costs'],dtype=np.int64)
        for a,(i,j) in enumerate(arcs):C[:,a]=costs[:,i,j]
        for city in range(n):
            for pos in [0,1]:
                r=np.zeros(nv,dtype=np.int64)
                for a,e in enumerate(arcs):
                    if e[pos]==city:r[a]=1
                rows.append(r);lo.append(1);hi.append(1)
        if form=='dfj_dense':
            if n>12:raise ValueError('Dense DFJ restricted to n<=12')
            for k in range(2,n):
                for subset in itertools.combinations(range(1,n),k):
                    inside=set(subset);r=np.zeros(nv,dtype=np.int64)
                    for a,(i,j) in enumerate(arcs):
                        if i in inside and j not in inside:r[a]=1
                    rows.append(r);lo.append(1);hi.append(np.inf)
        elif form=='mtz_binary':
            def zi(i,b):return na+(i-1)*bits+b
            for i in range(1,n):
                r=np.zeros(nv,dtype=np.int64)
                for b in range(bits):r[zi(i,b)]=2**b
                rows.append(r);lo.append(1);hi.append(n-1)
            for a,(i,j) in enumerate(arcs):
                if i and j:
                    r=np.zeros(nv,dtype=np.int64);r[a]=n
                    for b in range(bits):r[zi(i,b)]+=2**b;r[zi(j,b)]-=2**b
                    rows.append(r);lo.append(-np.inf);hi.append(n-1)
        else:raise ValueError(form)
    else:raise ValueError(family)
    C=np.asarray(C,dtype=np.int64);A=np.asarray(rows,dtype=np.int64)
    # Dot products below are exact int64 only within this explicitly checked bound.
    for matrix in [C,A]:
        if any(sum(abs(int(v)) for v in r)>=2**62 for r in matrix):raise OverflowError('Use arbitrary-precision validation for these coefficients')
    return Model(C,A,np.asarray(lo,dtype=float),np.asarray(hi,dtype=float),spec)

def load(path,formulation=None):return build(json.loads(Path(path).read_text()),formulation)

def bounds(model,tight=False):
    C=model.C;lower=[sum(min(0,int(v)) for v in r) for r in C];upper=[sum(max(0,int(v)) for v in r) for r in C]
    s=model.spec;family=s['problem'];n=int(s['n'])
    if tight and family in ('AP','TSP'):
        costs=np.asarray(s['costs'],dtype=np.int64)
        if family=='AP':
            lower=[int(costs[k].min(axis=1).sum()) for k in range(model.p)]
            upper=[int(costs[k].max(axis=1).sum()) for k in range(model.p)]
        else:
            lower=[sum(min(int(costs[k,i,j]) for j in range(n) if j!=i) for i in range(n)) for k in range(model.p)]
            upper=[sum(max(int(costs[k,i,j]) for j in range(n) if j!=i) for i in range(n)) for k in range(model.p)]
    if tight and family=='KP':
        # Fractional knapsack upper bound, rounded upward, with exact rational arithmetic.
        from fractions import Fraction
        cap=int(s['capacity']);weights=list(map(int,s['weights']))
        for k,profits in enumerate(s['profits']):
            vals=list(map(int,profits));total=Fraction(sum(v for v,w in zip(vals,weights) if w==0));remaining=cap
            order=sorted((j for j,w in enumerate(weights) if w>0),key=lambda j:Fraction(vals[j],weights[j]),reverse=True)
            for j in order:
                take=min(remaining,weights[j]);total+=Fraction(vals[j]*take,weights[j]);remaining-=take
                if remaining==0:break
            lower[k]=-((total.numerator+total.denominator-1)//total.denominator);upper[k]=0
    return lower,upper

def image(model,x):return tuple(map(int,model.C@np.asarray(x,dtype=np.int64)))

def validate(model,x,upper=None):
    x=np.asarray(x,dtype=np.int64)
    if x.shape!=(model.nvar,) or not np.all((x==0)|(x==1)):raise ValueError('Nonbinary witness')
    activity=model.A@x
    if np.any(activity<model.lo) or np.any(activity>model.hi):raise ValueError('Exactly infeasible rounded witness')
    y=image(model,x)
    if upper is not None and any(u is not None and v>u for v,u in zip(y,upper)):raise ValueError('Exact objective bound violation')
    return y
