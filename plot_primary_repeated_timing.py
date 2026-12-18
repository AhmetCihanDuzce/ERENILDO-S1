from pathlib import Path
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedLocator,FuncFormatter,NullLocator
from matplotlib.lines import Line2D
import argparse
parser=argparse.ArgumentParser(description='Plot the existing repeated timing results')
parser.add_argument('--out',required=True,type=Path,help='Directory containing repeated_cell_summaries.csv')
args=parser.parse_args()
root=args.out
c=pd.read_csv(root/'repeated_cell_summaries.csv')
colors={'AP':'#0072B2','KP':'#D55E00','TSP':'#00815C'}
markers={'AP':'o','KP':'s','TSP':'^'}
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.labelsize':10,'axes.titlesize':11,'xtick.labelsize':9,'ytick.labelsize':9,'axes.spines.top':False,'axes.spines.right':False,'savefig.facecolor':'white'})
ticks=[0.5,0.75,1,1.5,2]
def logticks(ax,which):
    axis=ax.yaxis if which=='y' else ax.xaxis
    axis.set_major_locator(FixedLocator(ticks))
    axis.set_major_formatter(FuncFormatter(lambda a,pos:f'{a:g}'))
    axis.set_minor_locator(NullLocator())
def make(fig_no):
    fig,axs=plt.subplots(1,3,figsize=(9.6,3.85),sharex=True,sharey=True)
    for ax,w in zip(axs,[1,2,4]):
        ax.set_title(f'{w} worker'+('s' if w>1 else ''),fontweight='bold')
        ax.set_yscale('log');ax.set_ylim(.45,2.10);logticks(ax,'y')
        ax.axhline(1,color='#555555',ls='--',lw=1,zorder=0)
        ax.grid(axis='y',color='#dedede',lw=.55,alpha=.75)
        if fig_no==1:
            ax.set_xlim(9,35)
            ax.set_xticks([10,15,20,25,30,35])
        else:
            ax.set_xscale('log');ax.set_xlim(.33,2.10);logticks(ax,'x')
            ax.axvline(1,color='#555555',ls='--',lw=1,zorder=0)
            v=np.geomspace(.45,2.1,100)
            ax.plot(v,v,color='#929292',ls=':',lw=1,zorder=0)
        panel=c[c.workers==w]
        for fam,sub in panel.groupby('family'):
            med=sub.pair_over_seq_median
            x=sub.call_reduction_pct if fig_no==1 else sub.solver_ratio_median
            ax.vlines(x,sub.pair_over_seq_min,sub.pair_over_seq_max,color=colors[fam],lw=.65,alpha=.22,zorder=1)
            if fig_no==2:
                ax.hlines(med,sub.solver_ratio_min,sub.solver_ratio_max,color=colors[fam],lw=.65,alpha=.22,zorder=1)
            ax.scatter(x,med,s=23,marker=markers[fam],facecolor=colors[fam],edgecolor='white',linewidth=.25,alpha=.80,zorder=2)
    axs[0].set_ylabel('Elapsed-time ratio (aggregation / sequential)')
    fig.supxlabel('MILP-call reduction (%)' if fig_no==1 else 'Aggregate solver-time ratio (aggregation / sequential)',y=.12,fontsize=11)
    handles=[Line2D([0],[0],marker=markers[f],markerfacecolor=colors[f],markeredgecolor='white',linestyle='',markersize=7,label=f) for f in colors]
    handles.append(Line2D([0],[0],color='#8b8b8b',lw=1.5,label='Observed min–max'))
    fig.legend(handles=handles,loc='lower center',bbox_to_anchor=(.53,.005),ncol=4,frameon=False,fontsize=10)
    fig.subplots_adjust(left=.09,right=.985,top=.91,bottom=.24,wspace=.12)
    name=f'Figure_{fig_no}_Repeated_Timing'
    fig.savefig(root/(name+'.png'),dpi=450)
    fig.savefig(root/(name+'.pdf'))
    plt.close(fig)
for i in [1,2]:make(i)
