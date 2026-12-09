from collections import Counter, defaultdict, deque
from functools import lru_cache
from hashlib import sha256
from itertools import permutations
from math import fsum, isclose, ulp
from pathlib import Path
from statistics import median
from zipfile import ZipFile
import json
import sys


ROOT = Path(sys.argv[1]).resolve()
OUT = Path(sys.argv[2]).resolve()
OUT.mkdir(parents=True, exist_ok=True)
AMD = "19f1a450648b"
INTEL = "85b96fc7d003"
OPT = {
    "output_flag": False, "threads": 1, "parallel": "off",
    "mip_rel_gap": 0.0, "mip_abs_gap": 0.0,
    "mip_feasibility_tolerance": 1e-9, "primal_feasibility_tolerance": 1e-9,
    "dual_feasibility_tolerance": 1e-9, "random_seed": 0,
    "presolve": "on", "presolve_rule_off": 65536,
}
SOURCE = ROOT


def read(archive, name):
    return json.loads(archive.read(name))


def digest(blob):
    return sha256(blob).hexdigest()


def scratch_archive(exact):
    path = ROOT / (exact + '.zip')
    assert path.is_file(), path
    return path


def source_hash(name):
    with ZipFile(ROOT / "Axioms_V3_Problem_Bazli_Deney_Paketi.zip") as bundle:
        return digest(bundle.read(f"axioms_v3/{name}"))


def key(combo):
    return tuple(None if value is None else tuple(value) for value in combo)


def image(row):
    value = row["y"]
    return None if value is None else tuple(value)


def stage_count(method, p, feasible, infeasible):
    layers = p if method == "seq" else 1 if method in ("all", "all_tight") else p - 1
    return layers * feasible + infeasible


def children(combo, y, p):
    if y is not None:
        for j in range(p - 1):
            if all(i == j or bound is None or y[j] >= bound[j] for i, bound in enumerate(combo)):
                yield combo[:j] + (y,) + combo[j + 1:]


def stores(combo, y, p):
    return all(bound is None or all(bound[j] <= y[j] for j in range(i + 1, p))
               for i, bound in enumerate(combo))


@lru_cache(None)
def spec_of(instance):
    with ZipFile(scratch_archive("Axioms_V3_Problem_Bazli_Deney_Paketi")) as z:
        raw = z.read(f"axioms_v3/inputs/{instance}.json")
    return json.loads(raw), digest(raw)


@lru_cache(None)
def witness(instance, x):
    spec, _ = spec_of(instance)
    family, n, p = (spec[s] for s in ("problem", "n", "p"))
    assert all(type(value) is int and value in (0, 1) for value in x)
    if family == "KP":
        assert len(x) == n and sum(a * b for a, b in zip(spec["weights"], x)) <= spec["capacity"]
        return tuple(-sum(a * b for a, b in zip(c, x)) for c in spec["profits"])
    if family == "AP":
        assert len(x) == n * n and all(sum(x[i*n:(i+1)*n]) == sum(x[i::n]) == 1 for i in range(n))
        arcs = [(i, j) for i in range(n) for j in range(n) if x[i*n+j]]
    else:
        assert family == "TSP" and len(x) == n * (n - 1)
        coordinates = [(i, j) for i in range(n) for j in range(n) if i != j]
        arcs = [edge for edge, selected in zip(coordinates, x) if selected]
        successor = dict(arcs)
        assert len(arcs) == len(successor) == len(set(successor.values())) == n
        city = 0
        visited = set()
        for _ in range(n):
            assert city not in visited
            visited.add(city)
            city = successor[city]
        assert city == 0
    return tuple(sum(spec["costs"][d][i][j] for i, j in arcs) for d in range(p))


def checked_events(run):
    n, p = run["workers"], run["p"]
    events = run["events"]
    mapping = {key(e["combo"]): image(e) for e in events}
    counts = run["counters"]
    feasible = sum(x is not None for x in mapping.values())
    assert len(events) == len(mapping) == len({e["task"] for e in events}) == counts["oracles"] == run["seen"]
    assert set(e["task"] for e in events) == set(range(len(events)))
    assert (feasible,len(mapping)-feasible) == (counts["feasible"],counts["infeasible"])
    assert run["pending"] == run["active"] == 0
    assert run["warm"] is True
    assert {x["worker"] for x in run["worker_ready"]} == set(range(n))
    assert all(r["version"]=="1.16.0" and r["options"]==OPT for r in run["worker_ready"])
    _, expected_input = spec_of(run["instance"])
    assert run["input_sha256"] == expected_input
    assert all(type(e["committed_s"]) is float and 0 <= e["committed_s"] <= run["elapsed_s"] for e in events)
    visited = {(None,) * (p - 1)}
    pending = deque(visited)
    accepted = set()
    while pending:
        combo = pending.popleft()
        y = mapping[combo]
        if y is not None and stores(combo,y,p):
            accepted.add(y)
        for child in children(combo,y,p):
            if child not in visited:
                visited.add(child)
                pending.append(child)
    assert set(mapping) == visited and set(map(tuple,run["points"])) == accepted
    if run["method"] != "native":
        assert sum(e["calls"] for e in events) == run["milp_calls"] == stage_count(run["method"],p,feasible,len(events)-feasible)
    load = {i:[] for i in range(n)}
    for e in events:
        combo, y = key(e["combo"]), image(e)
        if y is not None:
            assert witness(run["instance"],tuple(e["x"])) == y
            assert all(value is None or y[i] <= value[i]-1 for i,value in enumerate(combo))
            if e.get("weights"):
                assert int(e["aggregate_value"]) == sum(int(w)*j for w,j in zip(e["weights"],y))
        else:
            assert e["x"] is None
        t0, t1 = e["task_start"], e["task_end"]
        assert 0 <= e["oracle_s"] <= t1-t0 <= run["elapsed_s"]
        load[e["worker"]].append((t0,t1))
    for jobs in load.values():
        jobs.sort()
        assert all(old[1] <= new[0] for old,new in zip(jobs,jobs[1:]))
    task_counts = [len(load[i]) for i in range(n)]
    busy = [fsum(t1-t0 for t0,t1 in load[i]) for i in range(n)]
    return mapping, dict(count=task_counts, busy=busy, countspread=max(task_counts)-min(task_counts),
                         busiest=max(busy), busyspread=max(busy)-min(busy))


def read_panel(path, panel, host):
    with ZipFile(path) as z:
        assert z.testzip() is None and len(set(z.namelist())) == len(z.namelist())
        protocol = read(z,"PROTOCOL.json")
        assert read(z,"summary.json")["host"] == host
        assert protocol["solver_version"] == "1.16.0"
        assert protocol["ordinary_options"] == {k:v for k,v in OPT.items() if k!="output_flag"}
        assert all(source_hash(name)==expected for name,expected in protocol["source_sha256"].items())
        jobs = {j["run_id"]:j for b in read(z,"SCHEDULE.json") for j in b["jobs"] if j["panel"]==panel}
        members = {Path(n).stem:n for n in z.namelist() if n.startswith(f"results/{panel}/")}
        assert set(jobs) == set(members)
        for run_id, member in members.items():
            r, j = read(z,member), jobs[run_id]
            assert all(r[k]==j[k] for k in ("instance","method","workers","rep","profile"))
            assert r["source_sha256"]==protocol["source_sha256"] and r["environment"]["hostname"] == host
            assert r["role"] == panel and r["cohort_id"] == protocol["cohort_id"]
            yield run_id,r


CASES = [
    (47,"TSP4-06-1","primary",INTEL), (48,"KP_n40_p3_i1","hard_repeats",AMD),
    (49,"KP_p3_n50_ins1","hard_repeats",AMD), (50,"TSP3-10-1","primary",AMD),
    (51,"AP_p-3_n-15_ins-1","primary",AMD), (57,"KP_p-5_n-20_ins-1","primary",AMD),
    (76,"AP_p-3_n-10_ins-1","primary",AMD),
]


def archive(idx, name, suffix=""):
    if idx==47 and not suffix:
        return ROOT/f"Axioms_V3_047_{name}.zip"
    return scratch_archive(f"Axioms_V3_{idx:03}_{name}{suffix}")


def ranges(values):
    return [min(values),max(values)] if values else None


balances = []
family = defaultdict(lambda:defaultdict(list))
matches = []
for idx,name,panel,host in CASES:
    matches_by_cell = defaultdict(dict)
    archives = list(read_panel(archive(idx,name),panel,host))
    assert len(archives)==30
    for rid, run in archives:
        assert run["status"]=="COMPLETED"
        mapping, jobs = checked_events(run)
        cell = matches_by_cell[run["workers"],run["rep"]]
        assert run["method"] not in cell
        cell[run["method"]] = (mapping,run,jobs)
        if run["method"]=="pair":
            group = family[host,run["family"]]
            feasible = [e for e in run["events"] if e["y"] is not None]
            assert all(e["weights"] for e in feasible)
            group["runs"].append(rid)
            group["cases"].append(idx)
            group["weights"].extend(int(e["weights"][1]) for e in feasible)
            group["coefficient"].extend(int(e["max_abs_coefficient"]) for e in feasible)
            group["realized"].extend(abs(int(e["aggregate_value"])) for e in feasible)
            group["box"].extend(int(e["max_objective_abs_bound"]) for e in feasible)
            group["ulp"].extend(e["max_objective_ulp"] for e in feasible)
    assert set(matches_by_cell)=={(w,r) for w in (1,2,4) for r in range(1,6)}
    lookups = []
    for worker in (1,2,4):
        measure = defaultdict(list)
        for rep in range(1,6):
            cell = matches_by_cell[worker,rep]
            assert set(cell)=={"seq","pair"}
            ms,rs,ls=cell["seq"]
            mp,rp,lp=cell["pair"]
            assert ms == mp and rs["points"] == rp["points"]
            same_reference = rs["oracle_reference_match"] is True and rp["oracle_reference_match"] is True
            assert rs["oracle_reference_match"] == rp["oracle_reference_match"]
            lookups.append((ms,same_reference))
            for method, r, loads in (("seq",rs,ls),("pair",rp,lp)):
                for metric in ("countspread","busiest","busyspread"):
                    measure[method,metric].append(loads[metric])
        if worker>1:
            balances.append(dict(index=idx,workers=worker,
                **{metric:{method:[median(measure[method,metric]), *ranges(measure[method,metric])] for method in ("seq","pair")}
                   for metric in ("countspread","busiest","busyspread")}))
    assert len(lookups)==15 and all(mapping==lookups[0][0] for mapping,_ in lookups)
    matches.append(dict(index=idx,name=name,panel=panel,comparisons=len(lookups),
                        keys=len(lookups[0][0]),feasible=sum(y is not None for y in lookups[0][0].values()),
                        independent=sum(verified for _,verified in lookups)))


warm = Counter()
for idx,name in [(48,CASES[1][1]),(49,CASES[2][1]),(50,CASES[3][1]),(51,CASES[4][1])]:
    paths=[archive(idx,name)]
    if idx in (48,49):
        paths.append(archive(idx,name,"_micro_r2r3"))
    for path in paths:
        for rid,r in read_panel(path,"microanalysis",AMD):
            assert r["status"]=="COMPLETED"
            checked_events(r)
            warm["runs"]+=1
            for e in r["events"]:
                stages=e["stages"]
                assert stages and len(stages)==e["calls"]
                for j,s in enumerate(stages):
                    first=j==0
                    warm["first" if first else "later"]+=1
                    warm["first_starts" if first else "later_starts"]+=s["mip_start_supplied"]
                    if e["y"] is None:
                        assert first and s["model_status"]=="HighsModelStatus.kInfeasible"
                        continue
                    assert s["model_status"]=="HighsModelStatus.kOptimal" and len(s["y"])==r["p"]
                    label=s["label"]
                    target=(sum(int(w)*v for w,v in zip(s["weights"],s["y"]))
                            if label=="aggregate_2" else s["y"][int(label[1:])-1])
                    assert s["integrality_residual"] <= 1.01e-9
                    assert all(value is None or s["y"][i]<=value[i]-1 for i,value in enumerate(e["combo"]))
                    for field in ("primal_objective","dual_bound"):
                        reported=s[field]
                        assert reported is not None, (rid,field)
                        error=abs(reported-target)
                        warm[f"{field}_nonzero"]+=error!=0
                        warm[f"{field}_max_error"]=max(warm[f"{field}_max_error"],error)
                        assert error<0.5, (rid,label,field,reported,target)
                    warm["objective_checks"]+=1


spec,d0=spec_of("TSP4-06-1")
def tour_images(spec):
    return [tuple(sum(spec["costs"][c][i][j] for i,j in zip((0,*path),(*path,0)))
                  for c in range(spec["p"])) for path in permutations(range(1,spec["n"]))]


tours=tour_images(spec)
front={y for y in tours if not any(y!=v and all(a<=b for a,b in zip(v,y)) for v in tours)}
lower=[min(column) for column in zip(*tours)]
upper=[max(column) for column in zip(*tours)]
full_weights=[1]
for lo,hi in zip(lower[:-1],upper[:-1]):
    full_weights.append(full_weights[-1]*(hi-lo+1))
bound=max(abs(sum(a*b for a,b in zip(values,full_weights))) for values in (lower,upper))
p=spec["p"]
seen={(None,)*(p-1)}
queue=deque(seen)
exact_map={}
exact_stored=set()
minimum_margin=None
distinct_margin_cells=0
while queue:
    combo=queue.popleft()
    available={y for y in tours if all(b is None or y[i] < b[i] for i,b in enumerate(combo))}
    y=min(available,key=lambda v:v[::-1]) if available else None
    exact_map[combo]=y
    if y is None:
        continue
    clipped=[min(hi,combo[i][i]-1) if i<p-1 and combo[i] is not None else hi for i,hi in enumerate(upper)]
    weights=[1]
    for lo,hi in zip(lower[:-1],clipped[:-1]):
        weights.append(weights[-1]*(hi-lo+1))
    ranked=sorted((sum(w*v for w,v in zip(weights,z)),z) for z in available)
    assert ranked[0][1]==y and ranked[0][0]==sum(w*v for w,v in zip(weights,y))
    if len(ranked)>1:
        gap=ranked[1][0]-ranked[0][0]
        assert gap>0
        distinct_margin_cells+=1
        minimum_margin=gap if minimum_margin is None else min(minimum_margin,gap)
    if stores(combo,y,p):
        exact_stored.add(y)
    for child in children(combo,y,p):
        if child not in seen:
            seen.add(child)
            queue.append(child)
assert len(tours)==120 and len(exact_map)==133 and exact_stored==front and len(front)==29
guard=[]
for rid,r in read_panel(archive(47,"TSP4-06-1","_amd_ablation"),"ablation",AMD):
    if r["status"]=="UNSAFE_SCALING":
        diagnostic=r["error"]["diagnostic"]
        assert r["method"]=="all" and r["api_calls"]==0 and "spacing >= 1" in r["error"]["reason"]
        guard.append(int(diagnostic["context"]["valid_objective_abs_bound"]))
assert len(guard)==5 and len(set(guard))==1
rerun=ROOT/"Axioms_V3_047_Kesin_Sinirlarla_Yeniden_Cozum.zip"
with ZipFile(rerun) as z:
    assert z.testzip() is None and len(set(z.namelist()))==49
    summary=read(z,"summary.json")
    plan={r["run_id"]:r for cell in read(z,"AMD_ABLATION_047.json") for r in cell["jobs"]}
    records=[n for n in z.namelist() if n.startswith("results/")]
    assert len(records)==45 and set(Path(n).stem for n in records)==set(plan)
    assert digest(z.read("TSP4-06-1.json"))==d0
    assert (summary["lower"],summary["upper"],summary["weights"],summary["aggregate_bound"],summary["aggregated_bound_ulp"])==(lower,upper,full_weights,bound,ulp(float(bound)))
    assert summary["timing_comparable_to_original"] is False
    for n in records:
        r=read(z,n)
        j=plan[Path(n).stem]
        assert all(r[k]==j[k] for k in ("instance","method","workers","rep","profile"))
        assert r["status"]=="COMPLETED" and r["reference_match"] is True
        assert r["environment"]["hostname"]==AMD and r["environment"]["allowed_cpus"]==[6,7]
        assert r["input_sha256"]==d0 and all(source_hash(k)==v for k,v in r["source_sha256"].items())
        assert set(map(tuple,r["points"]))==front
        if not r["method"].startswith("dpa"):
            observed,_=checked_events(r)
            assert observed==exact_map and r["oracle_reference_match"] is True
        if r["method"]=="all":
            assert r["max_objective_ulp"]==ulp(float(bound))
            assert r["events"][0]["weights"]==list(map(str,full_weights))
            assert all(e["y"] is None or float(int(e["aggregate_value"]))==int(e["aggregate_value"]) for e in r["events"])


stress=[]
for weight in (10,11,12):
    for offset in (0,2**52,2**53,2**53+1):
        candidate=(offset+10,offset+weight)
        stress.append(dict(weight=weight,offset=offset,exact_gap=candidate[1]-candidate[0],
                           float_gap=float(candidate[1])-float(candidate[0]),
                           ulp=ulp(float(max(candidate)))))

result=dict(matches=matches,balances=balances,warm=warm,
    numeric=[dict(cases=sorted(set(g["cases"])),family=f,runs=len(g["runs"]),**{k:ranges(g[k]) for k in ("weights","coefficient","realized","box","ulp")}) for (h,f),g in sorted(family.items())],
    exact=dict(tours=len(tours),points=len(front),keys=len(exact_map),feasible=sum(x is not None for x in exact_map.values()),
               lower=lower,upper=upper,weights=full_weights,bound=bound,ulp=ulp(float(bound)), original_bound=guard[0],
               original_ulp=ulp(float(guard[0])), minimum_margin=minimum_margin, distinct_margin_cells=distinct_margin_cells,
               rerun_sha256=digest(rerun.read_bytes())),
    stress=stress)
(OUT/"controller_audit.json").write_text(json.dumps(result,indent=2)+"\n")
print(json.dumps(result,separators=(",",":")))
