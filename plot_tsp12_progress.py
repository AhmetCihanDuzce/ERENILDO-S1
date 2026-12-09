"""Rebuild the TSP3-12-1 progress figure from the archived observation journals."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


METHODS = {'standard': ('Sequential', '#28517c', '-'), 'block2': ('Final-two-stage aggregation', '#b04d20', '--')}
EXPECTED_AT_HORIZON = {(1, 'standard'): 219, (1, 'block2'): 287,
                       (2, 'standard'): 176, (2, 'block2'): 193}


def load_checkpoints(results, manifest, workers, method):
    name = f'records/main_panel/evidence/journals/TSP3-12-1_w{workers}_{method}.journal.json'
    raw = (results/name).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == manifest[name], name
    d = json.loads(raw)
    assert d['oracle_pareto_size'] == 403
    points = [(r['elapsed_s'], r['observed_pareto_count']) for r in d['actual_checkpoints']
              if r['reason'] == 'SCHEDULED_REAL_OBSERVATION']
    assert len(points) == 160
    assert all(abs(t - 15*i) < 1.0 for i,(t,n) in enumerate(points,1))
    assert all(0 <= n <= 403 for t,n in points)
    assert points[-1][1] == EXPECTED_AT_HORIZON[workers,method]
    return points, name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((args.results/'MANIFEST_SHA256.json').read_text())

    plt.rcParams.update({'font.size': 9, 'pdf.fonttype': 42, 'font.family': 'DejaVu Sans',
                         'axes.spines.top': False, 'axes.spines.right': False, 'axes.linewidth': .7})
    fig, panels = plt.subplots(1, 2, figsize=(6.7, 3.05), sharey=True)
    fig.subplots_adjust(left=.11,right=.965,bottom=.22,top=.92,wspace=.14)
    rows = []
    for workers, ax in enumerate(panels, 1):
        ax.set_title(f'{workers} worker' + ('s' if workers == 2 else ''), fontsize=10)
        ax.set_xlim(0, 2440)
        ax.set_ylim(0, 425)
        ax.set_xticks([0, 600, 1200, 1800, 2400])
        ax.set_yticks([0, 100, 200, 300, 403])
        ax.grid(axis='y', color='#e0e4e8', linewidth=.6)
        ax.axhline(403,color='#69747d',linestyle=':',linewidth=1.1,label='Independent reference (403)')
        for method, (label,color,linestyle) in METHODS.items():
            points, name = load_checkpoints(args.results,manifest,workers,method)
            t, n = zip(*points)
            ax.step(t,n,where='post',linewidth=1.45,color=color,linestyle=linestyle,label=label)
            ax.scatter(t[-1],n[-1],s=9,color=color,zorder=5)
            annotation_y = 6 if method == 'block2' else -9
            ax.annotate(str(n[-1]),(t[-1],n[-1]),xytext=(-3,annotation_y),textcoords='offset points',
                        ha='right',va='center',color=color,fontsize=8)
            rows.extend((workers,method,i,ti,ni,403,name) for i,(ti,ni) in enumerate(points,1))
    panels[0].set_ylabel('Recorded objective vectors')
    fig.supxlabel('Elapsed time (s)', y=.10, fontsize=9)
    handles, labels = panels[0].get_legend_handles_labels()
    fig.legend([handles[i] for i in (1,2,0)],[labels[i] for i in (1,2,0)],
               loc='lower center', ncol=3, borderaxespad=.5, frameon=False, fontsize=8)
    count = len(rows)
    assert count == 640
    with (args.out/'tsp12_progress_checkpoints.csv').open('w',newline='',encoding='utf-8') as stream:
        writer=csv.writer(stream)
        writer.writerow(('workers','method','checkpoint_index','observed_elapsed_s','observed_vectors','reference_size','source_journal'))
        writer.writerows(rows)
    fig.savefig(args.out/'Figure_3_TSP3-12-1_Progress.png', dpi=600, facecolor='white')
    fig.savefig(args.out/'Figure_3_TSP3-12-1_Progress.pdf', facecolor='white', metadata={'CreationDate':None,'ModDate':None})
    print(f'{count} archived checkpoints plotted')


if __name__ == '__main__':
    main()
