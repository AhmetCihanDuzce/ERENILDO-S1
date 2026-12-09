"""Isolated one-unit HiGHS check against an exact two-point oracle."""
from argparse import ArgumentParser
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from itertools import product
from pathlib import Path
import csv
import json
import math
import os
import platform
import socket
import sys


ROOT=Path(__file__).resolve().parent
EXPECTED_FINGERPRINT="0aec3073c4a4-785e264306d9"
EXPECTED_CODE={
    "backend.py":"abb1332c2db8cff1bbdca0baf33d0e1d7f988d394ebf6864c8c74e55b0ebe639",
    "models.py":"5b7d9fbe9a8885f3a4bed39d0a5ed0b2ecd268d5adb09c4dd120e01006b7301f",
}
WIDTHS=(10,10**6,10**9,10**12)
OFFSETS=(0,2**40,2**51,2**52,2**53,2**53+1)
MARGINS=(0,1,2)
ORDERS=("A_B","B_A")
STARTS=("none","B")
LANES=("sequential","guarded","unguarded_diagnostic")


def digest(data):
    return sha256(data).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def identify():
    cpu=Path("/proc/cpuinfo").read_text().splitlines()
    sig=[socket.gethostname(),platform.release(),sys.version,sorted(os.sched_getaffinity(0)),
         [line for line in cpu if line.startswith("model name")][:1]]
    return sig[0]+"-"+digest(json.dumps(sig).encode())[:12],sig


def cases():
    for i,(d,c,gap,order,start) in enumerate(product(WIDTHS,OFFSETS,MARGINS,ORDERS,STARTS),1):
        w=d+gap
        exact_costs=(c+d,c+w)
        costs=tuple(float(x) for x in exact_costs)
        yield dict(case=f"{i:03d}",lower_range=d,weight=w,offset=c,exact_gap=gap,
                   order=order,initial_witness=start,coefficient_A=exact_costs[0],
                   coefficient_B=exact_costs[1],binary64_A_hex=costs[0].hex(),binary64_B_hex=costs[1].hex(),
                   binary64_gap=costs[1]-costs[0],
                   coefficients_exact=all(int(f)==x for f,x in zip(costs,exact_costs,strict=True)),
                   magnitude_ulp=math.ulp(max(costs)))


def freeze(path,fingerprint,signature,source):
    wheel=next((source/"vendor"/"highspy").glob("_core*.so"))
    plan=dict(experiment="binary lexicographic unit-gap stress test",frozen_utc=now(),
              fingerprint=fingerprint,signature=signature,executable_sha256=digest(wheel.read_bytes()),
              source_sha256=EXPECTED_CODE,cpu=0,lanes=list(LANES),
              model="xA + xB = 1 with binary xA,xB. In order (f2,f1), A=(0,D) and B=(1,0).",
              purpose="standalone numeric diagnosis outside V3 counts and timed experiments",
              design="crossed deterministic factorial; a fresh HiGHS model per lane, no reruns",
              cases=list(cases()))
    with path.open("x") as f:json.dump(plan,f,indent=2)
    return plan


def safe(value):
    if isinstance(value,float) and not math.isfinite(value):
        return None
    if isinstance(value,dict):
        return {k:safe(v) for k,v in value.items()}
    if isinstance(value,(list,tuple)):
        return [safe(v) for v in value]
    return value


def run_lane(case, lane, backend, model_class, np, protocol):
    order=("A","B") if case["order"]=="A_B" else ("B","A")
    D,C,W=(case[k] for k in ("lower_range","offset","weight"))
    images={"A":(D,0),"B":(0,1)}  # (f1,f2) in V3 storage order
    exact_choice=min(images,key=lambda a: images[a][::-1])
    scores={k:C+W*y[1]+y[0] for k,y in images.items()}
    assert exact_choice=="A" and scores["B"]-scores["A"]==case["exact_gap"]
    mat=np.array([images[name] for name in order],dtype=np.int64).T
    model=model_class(C=mat,A=np.array([[1,1]],dtype=np.int64),lo=np.array([1.]),hi=np.array([1.]),
                      spec={"problem":"UNIT_GAP_STRESS","instance":case["case"],"n":2})
    h=backend.Backend(model,engine="highs116",warm=True,seed=0,profile=True)
    assert h.version==protocol["solver_version"]
    assert h.config==dict(protocol["ordinary_options"],output_flag=False)
    if case["initial_witness"]=="B":
        h.last_x=np.array([int(label=="B") for label in order],dtype=np.int64)
    winner=None
    solver_error=None
    try:
        if lane=="sequential":
            first, _=h.solve([int(x) for x in mat[1]], [None,None], label="f2")
            if first is None:
                raise backend.Inconsistent("First sequential stage proved an explicitly feasible domain empty")
            result, _=h.solve([int(x) for x in mat[0]], [None,first[1][1]], label="f1")
        else:
            context={"valid_objective_abs_bound":str(max(scores.values()))}
            result, _=h.solve([scores[name] for name in order],[None,None],
                             label="aggregate_2",context=context,guard=(lane=="guarded"))
        if result is None:
            raise backend.Inconsistent("Explicit two-point model reported infeasible")
        vec,y=result
        bits=list(map(int,vec))
        assert bits in ([1,0],[0,1])
        winner=order[bits.index(1)]
        assert y==images[winner]
        if winner==exact_choice:
            outcome="LEX_MATCH"
        elif lane!="sequential" and scores[winner]==scores[exact_choice]:
            outcome="WEIGHT_TIE_OTHER_IMAGE"
        else:
            outcome="LEX_MISMATCH_STRICT"
    except backend.UnsafeScaling as exc:
        assert lane=="guarded" and h.calls==0
        outcome="SCREEN_REJECTED"
        solver_error=str(exc)
    except (backend.Unresolved,RuntimeError,ValueError) as exc:
        outcome="UNRESOLVED"
        solver_error=f"{type(exc).__name__}: {exc}"
    return dict(**case, lane=lane, outcome=outcome, selected=winner, lex_exact=exact_choice,
                true_objective_gap_from_A=None if winner is None else scores[winner]-scores["A"],
                solver_calls=h.calls, solver_error=solver_error, stages=safe(h.records))


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--source",required=True,type=Path)
    parser.add_argument("--out",required=True,type=Path)
    parser.add_argument("--plan-only",action="store_true")
    args=parser.parse_args()
    f,s=identify()
    assert f==EXPECTED_FINGERPRINT, f
    source=args.source.resolve()
    for name,expected in EXPECTED_CODE.items():
        assert digest((source/name).read_bytes())==expected
    args.out.mkdir(parents=True,exist_ok=True)
    p=args.out/"PLAN.json"
    if args.plan_only:
        freeze(p,f,s,source)
        print(digest(p.read_bytes()))
        return
    plan=json.loads(p.read_bytes())
    assert plan["fingerprint"]==f and plan["signature"]==s and plan["cases"]==list(cases())
    assert plan["lanes"]==list(LANES)
    wheel=next((source/"vendor"/"highspy").glob("_core*.so"))
    assert digest(wheel.read_bytes())==plan["executable_sha256"]
    protocol=json.loads((source/"PROTOCOL.json").read_bytes())
    os.sched_setaffinity(0,{plan["cpu"]})
    sys.path.insert(0,str(source))
    import backend
    from models import Model
    import numpy as np
    import scipy

    n=0
    records=[]
    with (args.out/"terminal.jsonl").open("x") as raw:
        started=now()
        for case in plan["cases"]:
            for lane in LANES:
                record=run_lane(case,lane,backend,Model,np,protocol)
                records.append(record)
                n+=record["solver_calls"]
                raw.write(json.dumps(record,allow_nan=False)+"\n")
        raw.flush()
        os.fsync(raw.fileno())
    assert len(records)==len(plan["cases"])*len(LANES)==864
    reduced=[{k:v for k,v in r.items() if k!="stages"} | {
              "final_run_status": r["stages"][-1]["run_status"] if r["stages"] else None,
              "final_model_status":r["stages"][-1]["model_status"] if r["stages"] else None,
              "reported_gap":r["stages"][-1]["mip_gap"] if r["stages"] else None}
             for r in records]
    with (args.out/"stress_cases.csv").open("x",newline="") as out:
        writer=csv.DictWriter(out,fieldnames=list(reduced[0]))
        writer.writeheader()
        writer.writerows(reduced)
    counts=[]
    for margin,lane in product(MARGINS,LANES):
        group=[r for r in reduced if (r["exact_gap"],r["lane"])==(margin,lane)]
        assert len(group)==96
        outcomes=Counter(r["outcome"] for r in group)
        counts.append(dict(margin=margin,lane=lane,n=len(group),outcomes=dict(outcomes)))
    strict_bad=[r for r in reduced if r["outcome"]=="LEX_MISMATCH_STRICT"]
    result=dict(started_utc=started,completed_utc=now(),fingerprint=f,
                software=dict(solver=protocol["solver_version"],numpy=np.__version__,scipy=scipy.__version__),
                effective_options=dict(protocol["ordinary_options"],output_flag=False),
                plan_sha256=digest(p.read_bytes()),cases=len(plan["cases"]),lane_records=len(records),solver_calls=n,
                counts=counts,strict_mismatches=strict_bad,
                guard_unexpected=[r for r in reduced if r["lane"]=="guarded" and
                                  (r["outcome"]=="SCREEN_REJECTED")!=(not r["coefficients_exact"] or r["magnitude_ulp"]>=1)],
                unresolved=[r for r in reduced if r["outcome"]=="UNRESOLVED"])
    with (args.out/"summary.json").open("x") as out:json.dump(result,out,indent=2,allow_nan=False)
    print(json.dumps({k:result[k] for k in ("cases","lane_records","solver_calls","counts")},indent=2))


if __name__=="__main__":
    main()
