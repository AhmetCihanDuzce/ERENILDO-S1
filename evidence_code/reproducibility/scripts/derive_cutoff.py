"""Recompute fixed-budget set overlaps and plotting inputs from frozen records."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import csv
import gzip
import json
import math


METHODS = ("Standard", "EREN-ILDO")
REF = "records/main_panel/evidence/oracles/TSP3-12-1.json"


def digest(data):
    return sha256(data).hexdigest()


class Distribution:
    def __init__(self, zip_file, root):
        self.zip = ZipFile(zip_file)
        self.root = root
        assert len(set(self.zip.namelist())) == len(self.zip.namelist())

    def raw(self, path):
        blob = self.zip.read(f"{self.root}/{path}")
        return gzip.decompress(blob) if path.endswith(".gz") else blob

    def obj(self, path):
        return json.loads(self.raw(path))

    def rows(self, path):
        return list(csv.DictReader(self.raw(path).decode("utf-8-sig").splitlines()))

    def validate(self):
        manifest = self.obj("MANIFEST_SHA256.json")
        entries = {n.removeprefix(self.root+"/") for n in self.zip.namelist() if not n.endswith("/")}
        assert entries == set(manifest) | {"MANIFEST_SHA256.json"}
        for path, expected in manifest.items():
            assert digest(self.zip.read(f"{self.root}/{path}")) == expected, path
        return len(manifest)


def pairs_from(rows):
    pairs = defaultdict(dict)
    for row in rows:
        slot = pairs[row["cohort"],row["instance"],int(row["workers"])]
        assert row["method"] not in slot
        slot[row["method"]] = row
    assert all(set(pair)==set(METHODS) for pair in pairs.values())
    return pairs


def vectors(row, terminal, data, ref):
    raw = terminal.get("points_minimization")
    if raw is not None:
        limit = float(terminal["budget_s"])
        accepted = terminal["accepted_points_with_witnesses"]
        selected = {tuple(a["y_min"]) for a in accepted if a["accepted_elapsed_s"]<=limit}
        out = set(map(tuple, raw))
        all_accepted = {tuple(a["y_min"]) for a in accepted}
        assert out <= selected and out == all_accepted, row["record_path"]
    else:
        raw = terminal["observed_pareto_vectors"]
        if row["point_vectors_record_path"]:
            journal = data.obj(row["point_vectors_record_path"])
            for field in ("run_id","instance","workers","method","status","input_file_sha256"):
                assert journal[field] == terminal[field]
            assert journal["counters"]["milp_calls"] == terminal["counters"]["milp_calls"]
            assert journal["reason"]=="TERMINAL_REAL_OBSERVATION"
            raw = journal["observed_pareto_vectors"]
        limit = float(terminal["budget_s"])
        out = set(map(tuple,raw))
    assert len(out) == len(raw) == int(row["points"])
    if row["cohort"] == "reference_tsp12":
        assert out <= ref
        assert (out==ref) if row["status"]=="Completed" else (out<ref)
    return out, limit


def write_csv(path, rows):
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def figure(rows, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    from matplotlib.ticker import FixedLocator, FuncFormatter, NullFormatter

    colors={"AP":"#0072B2","KP":"#B84900","TSP":"#087E63"}
    shapes={"AP":"o","KP":"s","TSP":"^"}
    plt.rcParams.update({"font.family":"DejaVu Sans","font.size":9,"axes.spines.top":False,"axes.spines.right":False})
    fig, axes = plt.subplots(1,3,figsize=(8.3,3.35),sharex=True,sharey=True)
    values=[float(r["wall_ratio"]) for r in rows]
    limits=(min(0.66,min(values)*0.95),max(1.65,max(values)*1.045))
    for w,ax in zip((1,2,4),axes,strict=True):
        sub=[r for r in rows if int(r["workers"])==w]
        assert len(sub)==85
        for fam in ("AP","KP","TSP"):
            counts=Counter((float(r["call_reduction_percent"]),float(r["wall_ratio"])) for r in sub if r["family"]==fam)
            xy=list(counts)
            ax.scatter([j[0] for j in xy],[j[1] for j in xy],s=[24*math.sqrt(counts[j]) for j in xy],alpha=.77,
                       facecolors="none",edgecolors=colors[fam],marker=shapes[fam],linewidths=.85,zorder=3)
        ax.set_yscale("log")
        ax.set_ylim(limits)
        ax.yaxis.set_major_locator(FixedLocator([v for v in (.5,.6,.7,.8,1,1.25,1.5,2,2.5,3) if limits[0]<v<limits[1]]))
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v,_:f"{v:g}"))
        ax.yaxis.set_minor_formatter(NullFormatter())
        ax.set_title(f"{w} worker" if w==1 else f"{w} workers",fontweight="bold")
        ax.axhline(1,color="#525252",lw=.85,ls=(0,(4,3)),zorder=2)
        ax.grid(axis="y",color="#dedede",lw=.6)
        ax.set_axisbelow(True)
    axes[0].set_ylabel("Final-two-stage aggregation / sequential\nelapsed-time ratio (log scale)")
    fig.supxlabel("Reduction in MILP calls (%)",y=.113,fontsize=9)
    handles=[Line2D([],[],color=colors[f],marker=shapes[f],ls="none",markerfacecolor="none",label=n)
             for f,n in (("AP","Assignment"),("KP","Knapsack"),("TSP","Travelling salesperson"))]
    fig.legend(handles=handles,loc="lower center",ncol=3,frameon=False,bbox_to_anchor=(.5,.015))
    fig.subplots_adjust(left=.11,right=.985,bottom=.24,top=.88,wspace=.16)
    fig.savefig(out/"Figure_1.png",dpi=350)
    fig.savefig(out/"Figure_1.pdf",metadata={"CreationDate":None,"ModDate":None})
    plt.close(fig)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--s1",required=True,type=Path)
    parser.add_argument("--s2",required=True,type=Path)
    parser.add_argument("--formulation",required=True,type=Path)
    parser.add_argument("--out",required=True,type=Path)
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    s1=Distribution(args.s1,"Supplementary_S1")
    s2=Distribution(args.s2,"Supplementary_S2")
    manifests={"S1":s1.validate(),"S2":s2.validate()}
    table=s2.rows("tables/primary_runs.csv")
    assert len(table)==612
    cohorts=Counter((s["cohort"],s["status"]) for s in table)
    assert sum(q for (c,s),q in cohorts.items() if s=="Completed")==533
    ref_doc=s2.obj(REF)
    ref=set(map(tuple,ref_doc["objective_vectors"]))
    assert len(ref)==403 and ref_doc["coverage_and_antichain_pass"] is True
    pairs = pairs_from(table)
    results=[]
    checkpoints=[]
    main_terminal={}
    continuation=[]
    record_witnesses=0
    for r in table:
        raw=s2.raw(r["record_path"])
        assert digest(raw)==r["terminal_sha256"]
        x=json.loads(raw)
        assert x["instance"]==r["instance"] and x["method"]==r["raw_method"] and x["workers"]==int(r["workers"])
        assert x["counters"]["milp_calls"]==int(r["milp_calls"])
        assert x["counters"]["feasible"]==int(r["feasible_oracles"])
        assert x["counters"]["infeasible"]==int(r["infeasible_oracles"])
        if r["cohort"]=="main_panel" and x.get("completed_beyond_original_budget"):
            assert x["budget_s"]==600 and x["elapsed_s"]>600 and x["resume_count"]==0
            continuation.append({"instance":r["instance"],"method":r["method"],"workers":r["workers"],"elapsed_s":x["elapsed_s"]})
        if r["cohort"]!="main_panel":
            main_terminal[r["instance"],int(r["workers"]),r["method"]]=x
    assert len(continuation)==2
    for (cohort,instance,w),slot in pairs.items():
        if cohort=="main_panel":
            continue
        ts,te=(main_terminal[instance,w,m] for m in METHODS)
        rs,re=(slot[m] for m in METHODS)
        a,cap=vectors(rs,ts,s2,ref)
        b,other_cap=vectors(re,te,s2,ref)
        assert cap==other_cap
        assert rs["input_sha256"]==re["input_sha256"]
        count_common=len(a&b)
        model={"TSP":"Binary MTZ","KP":"Binary selection","AP":"Binary assignment"}[rs["family"]]
        results.append(dict(cohort=cohort,instance=instance,family=rs["family"],p=int(rs["p"]),n=int(rs["n"]),
             model=model,workers=w,cap_s=int(cap),standard_status=rs["status"],aggregation_status=re["status"],
             standard=len(a),aggregation=len(b),shared=count_common,standard_only=len(a-b),aggregation_only=len(b-a),
             union=len(a|b),reference_size=403 if cohort=="reference_tsp12" else "",
             standard_record=rs["point_vectors_record_path"] or rs["record_path"],
             aggregation_record=re["point_vectors_record_path"] or re["record_path"],
             standard_source_sha256=rs["terminal_sha256"],aggregation_source_sha256=re["terminal_sha256"]))
        if instance in {"AP_p3_n20_i01","AP_p4_n20_i01"} and w==4:
            sets=(ts["accepted_points_with_witnesses"],te["accepted_points_with_witnesses"])
            for horizon in (300,600,900,1200):
                x,y=({tuple(v["y_min"]) for v in records if v["accepted_elapsed_s"]<=horizon}
                     for records in sets)
                if horizon==1200:
                    assert x==a and y==b
                checkpoints.append(dict(instance=instance,workers=w,cutoff_s=horizon,standard=len(x),
                                        aggregation=len(y),shared=len(x&y),standard_only=len(x-y),
                                        aggregation_only=len(y-x)))
        record_witnesses+=len(ts.get("accepted_points_with_witnesses",[]))+len(te.get("accepted_points_with_witnesses",[]))
    assert len(results)==51
    assert record_witnesses>0
    ranked = sorted(results,key=lambda x:(x["cohort"]!="reference_tsp12",x["cohort"],x["family"],x["p"],x["n"],x["workers"]))
    write_csv(args.out/"cutoff_overlap.csv",ranked)
    assert len(checkpoints)==8
    write_csv(args.out/"checkpoints_ap20.csv",checkpoints)

    dfj_mtz=[]
    with ZipFile(args.formulation) as z:
        assert z.testzip() is None
        protocol=json.loads(z.read("PROTOCOL.json"))
        summary=json.loads(z.read("summary.json"))
        assert summary["host"]=="85b96fc7d003"
        for method in ("seq","pair"):
            names=[next(n for n in z.namelist() if n.startswith(f"results/{panel}/") and f"_{method}_w1_r1." in n)
                   for panel in ("primary","formulation")]
            data=[json.loads(z.read(n)) for n in names]
            assert [r["formulation"] for r in data]==["dfj_dense","mtz_binary"]
            assert all(r["status"]=="COMPLETED" and r["reference_match"] and r["oracle_reference_match"] for r in data)
            assert all(r["source_sha256"]==protocol["source_sha256"] and r["environment"]["hostname"]==summary["host"] for r in data)
            assert all(r["input_sha256"]==data[0]["input_sha256"] for r in data)
            assert data[0]["points"]==data[1]["points"] and data[0]["combination_response_sha256"]==data[1]["combination_response_sha256"]
            assert len(data[0]["points"])==29 and len(data[0]["events"])==133
            for n,r in zip(names,data,strict=True):
                dfj_mtz.append(dict(method=method,formulation=r["formulation"],points=r["point_count"],combinations=len(r["events"]),
                                    calls=r["milp_calls"],elapsed_s=r["elapsed_s"],source_member=n,source_sha256=digest(z.read(n))))
    write_csv(args.out/"formulation_047.csv",dfj_mtz)

    plot_rows=[r for r in s2.rows("tables/01_PRIMARY_258_PAIRS.csv") if r["panel"]=="main"]
    assert len(plot_rows)==255 and len({r["instance"] for r in plot_rows})==85
    assert sum(float(x["wall_ratio"])<1 for x in plot_rows)==207
    plot_data=[{k:r[k] for k in ("instance","family","p","n","workers","cohort","call_reduction_percent","wall_ratio")} for r in plot_rows]
    write_csv(args.out/"figure_1_points.csv",plot_data)
    figure(plot_rows,args.out)
    legacy_ratio=(main_terminal[("KP_n40_p3_i1",2,"EREN-ILDO")]["elapsed_s"]
                  / main_terminal[("KP_n40_p3_i1",2,"Standard")]["elapsed_s"])
    print("validated",manifests,"timed pairs",len(results),"table 9 ratio",legacy_ratio)
    full={"manifest_entries":manifests,"cohorts":{"/".join(k):v for k,v in cohorts.items()},
          "continued_beyond_600_s":continuation,"pair_coverage":ranked,
          "legacy_table9_ratio":legacy_ratio,"formulation":dfj_mtz,"checkpoints":checkpoints,
          "archive_sha256":{p.name:digest(p.read_bytes()) for p in (args.s1,args.s2,args.formulation)}}
    (args.out/"audit_summary.json").write_text(json.dumps(full,ensure_ascii=False,indent=2)+"\n")


if __name__=="__main__":
    main()
