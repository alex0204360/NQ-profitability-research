"""Paired Brier differences for the three cohorts reported in this study."""
import argparse
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator, FormatStrFormatter


def render(root,out):
    old=json.loads((root/"reversal_hazard/results/summary.json").read_text())
    new=json.loads((root/"cross_source_warning/results.json").read_text())
    panels=[old["discovery40"],old["external60"],new]
    names=["Discovery · 40 sessions","Exposed external · 60 sessions","First-seen MNQZ3 · 30 sessions"]
    fig,axes=plt.subplots(1,2,figsize=(10,3.1),layout="constrained",sharey=True)
    for ax,ctrl,title in zip(axes,["feasibility","laplace"],["Versus feasibility-only warning","Versus fixed distance curve"]):
        for i,panel in enumerate(panels):
            v=panel["subsets"]["reachable"]["paired"][ctrl]
            x=v["grid_minus_control"]
            lo,hi=v["ci95"]
            ax.errorbar(x,i,xerr=[[x-lo],[hi-x]],fmt="o",color="#116a65" if i==2 else "#526779",capsize=4)
        ax.axvline(0,color="#666",lw=1,ls="--")
        ax.grid(axis="x",alpha=.2)
        ax.set_title(title,loc="left",fontsize=11)
        ax.set_xlabel("Grid minus comparator Brier score",fontsize=9)
        ax.spines[["top","right","left"]].set_visible(False)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=5))
        ax.xaxis.set_major_formatter(FormatStrFormatter("%.3f" if ctrl=="feasibility" else "%.4f"))
    axes[0].set_yticks(range(3),names)
    axes[0].invert_yaxis()
    axes[0].set_ylim(2.6,-.6)
    fig.suptitle("Reversal warnings on bars where the parent could change sign",fontsize=14)
    fig.savefig(out,dpi=150)
    plt.close(fig)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("experiments",type=Path);p.add_argument("output",type=Path)
    a=p.parse_args();render(a.experiments,a.output)
