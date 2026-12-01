"""Offline M13 visual atlas. All arrows are predictive, not transport."""
from __future__ import annotations
import html
from collections import Counter
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def render(out,series,plans,status,predictions,metrics,edges,gates):
    out=Path(out)
    directory=out/"visuals";directory.mkdir()
    def save(fig,name,png=False):
        fig.tight_layout()
        fig.savefig(directory/(name+".svg"),bbox_inches="tight")
        if png: fig.savefig(directory/(name+".png"),dpi=150,bbox_inches="tight")
        plt.close(fig)
    windows=sorted({r["window"] for r in status})
    categories=sorted({s.category for s in series.values()})
    # Counts of selected external features, not validated links.
    matrix=np.zeros((len(categories),len(categories)))
    for p in plans:
        for e in p["external"]:
            a=series[e["feature"][0]].category;b=series[p["target"]].category
            matrix[categories.index(a),categories.index(b)]+=1
    fig,ax=plt.subplots(figsize=(7,5));im=ax.imshow(matrix,cmap="Blues")
    ax.set_xticks(range(len(categories)),categories,rotation=35,ha="right")
    ax.set_yticks(range(len(categories)),categories)
    ax.set_xlabel("Target category");ax.set_ylabel("External source category")
    ax.set_title("Selected lagged features (not causal links)")
    for i in range(len(categories)):
        for j in range(len(categories)):ax.text(j,i,int(matrix[i,j]),ha="center",va="center")
    fig.colorbar(im,ax=ax);save(fig,"category_links",True)
    fig,ax=plt.subplots(figsize=(8,5))
    matrix=np.zeros((len(categories),4))
    for p in plans:
        for e in p["external"]:
            a=series[e["feature"][0]].category
            matrix[categories.index(a),(1,2,3,7).index(e["feature"][1])]+=1
    im=ax.imshow(matrix,cmap="Blues",aspect="auto")
    ax.set_yticks(range(len(categories)),categories)
    ax.set_xticks(range(4),["1","2","3","7"])
    ax.set_xlabel("Selected source lag (days)");ax.set_title("Lag heatmap by external source category")
    for i in range(len(categories)):
        for j in range(4):ax.text(j,i,int(matrix[i,j]),ha="center",va="center")
    fig.colorbar(im,ax=ax);save(fig,"lag_heatmap",True)
    # Geographic station map, not a coastline or transport model.
    fig,ax=plt.subplots(figsize=(8,6))
    sites={}
    for s in series.values():
        try:
            if s.values: sites[s.site]=(float(s.longitude),float(s.latitude),s.region)
        except ValueError:pass
    for region in sorted({v[2] for v in sites.values()}):
        pts=[v for v in sites.values() if v[2]==region]
        ax.scatter([v[0] for v in pts],[v[1] for v in pts],label=region,s=18)
    ax.set_xlabel("Longitude");ax.set_ylabel("Latitude");ax.set_title("Observed stations (source coordinates)")
    ax.legend(fontsize=7,loc="best");save(fig,"station_map",True)
    # Dimensionless skill only; no averaging native errors across concepts.
    fig,ax=plt.subplots(figsize=(9,4))
    labels=[];data=[]
    for w in windows:
        for scope,model in (("matched","coupled"),("matched","local_matched"),("full","hierarchical_blend")):
            ss=[r["skill_vs_persistence"] for r in metrics if r["window"]==w and r["scope"]==scope and
                r["model"]==model and r["regime"]=="all" and r["status"]=="eligible" and r["skill_vs_persistence"]!=""]
            if ss: labels.append(w+"\n"+model);data.append(ss)
    if data: ax.boxplot(data);ax.set_xticks(range(1,len(labels)+1),labels,rotation=25,ha="right")
    ax.axhline(0,color="black",lw=.7);ax.set_ylabel("MAE skill vs persistence");ax.set_title("Target-level skill distributions (descriptive)")
    save(fig,"skill",True)
    fig,ax=plt.subplots(figsize=(8,4))
    for w in windows:
        counts=Counter(e["feature"][1] for p in plans if p["window"]==w for e in p["external"])
        ax.plot([1,2,3,7],[counts[l] for l in (1,2,3,7)],marker="o",label=w)
    ax.set_xlabel("Lag (days)");ax.set_ylabel("Selected features");ax.legend();ax.set_title("Training-selected lag distribution")
    save(fig,"lags",True)
    fig,ax=plt.subplots(figsize=(8,4))
    policies=sorted({g["policy"] for g in gates})
    if policies:
        for w in windows:
            rr=[g for g in gates if g["window"]==w]
            n=len({g["target"] for g in rr})
            if n: ax.plot(range(len(policies)),[sum(g["weight"] for g in rr if g["policy"]==p)/n for p in policies],marker="o",label=w)
        ax.set_xticks(range(len(policies)),policies,rotation=25,ha="right");ax.legend()
    ax.set_ylabel("Mean validation-selected weight");ax.set_title("Mixture composition, not a learned transport gate")
    save(fig,"mixture_weights",True)
    # Every fitted target gets a native-unit hindcast and signed incoming
    # edge view. Unavailable/abstaining targets stay in the table.
    links={}
    for i,r in enumerate(status):
        w,key=r["window"],r["target"]
        pp=[p for p in predictions if p["window"]==w and p["target"]==key and p["scope"]=="full"]
        if not pp:continue
        fig,ax=plt.subplots(figsize=(8,3))
        actual=[p for p in pp if p["model"]=="persistence"]
        ax.plot([p["date"] for p in actual],[p["actual"] for p in actual],label="observed",color="black")
        for model in ("persistence","local_full","hierarchical_blend"):
            rr=[p for p in pp if p["model"]==model]
            ax.plot([p["date"] for p in rr],[p["prediction"] for p in rr],label=model,alpha=.8)
        if actual:
            step=max(1,len(actual)//5);ax.set_xticks(range(0,len(actual),step),[p["date"] for p in actual[::step]],rotation=25,ha="right")
        ax.set_ylabel(series[key].unit);ax.set_title(key+" — "+w,fontsize=9);ax.legend(fontsize=7,ncol=2)
        name=f"target_{i:03d}_hindcast";save(fig,name)
        links[(w,key)]=[name]
        ee=[e for e in edges if e["window"]==w and e["target"]==key]
        if ee:
            fig,ax=plt.subplots(figsize=(9,max(3,.45*len(ee)+1.5)))
            yy=np.arange(len(ee))
            ax.barh(yy,[e["weight"] for e in ee],color=["#1767a5" if e["weight"]>=0 else "#b64838" for e in ee])
            ax.set_yticks(yy,[e["source"]+" / "+str(e["lag"])+"d "+e["mode"] for e in ee],fontsize=7)
            ax.axvline(0,color="black",lw=.7);ax.set_xlim(-1.05,1.05)
            ax.set_xlabel("Signed standardized residual coefficient");ax.set_title("Incoming predictive links — conditional on chosen features")
            name=f"target_{i:03d}_edges";save(fig,name);links[(w,key)].append(name)
            fig,ax=plt.subplots(figsize=(10,max(3,.6*len(ee)+1)))
            ax.set_xlim(0,1);ax.set_ylim(-.06,1.06);ax.axis("off")
            ax.text(.82,.5,key,ha="center",va="center",fontsize=8,
                    bbox=dict(boxstyle="round",fc="#e8f3fa",ec="#1767a5"))
            for j,e in enumerate(ee):
                y=1-(j+1)/(len(ee)+1)
                color="#1767a5" if e["weight"]>=0 else "#b64838"
                ax.text(.18,y,e["source"]+"\n"+str(e["lag"])+"d "+e["mode"],ha="center",va="center",fontsize=7,
                        bbox=dict(boxstyle="round",fc="white",ec=color))
                ax.annotate("",xy=(.68,.5),xytext=(.36,y),arrowprops=dict(arrowstyle="->",color=color,
                            lw=.5+2*abs(e["weight"]),alpha=.75))
                ax.text(.42,y,f'{e["weight"]:+.2f}',fontsize=7,color=color)
            ax.set_title("Directed residual predictor row — not causal transport")
            name=f"target_{i:03d}_network";save(fig,name);links[(w,key)].append(name)
    esc=html.escape
    h=['<!doctype html><html><head><meta charset="utf-8"><title>M13 evidence atlas</title>',
       '<style>body{font:15px system-ui;max-width:1150px;margin:35px auto;padding:0 20px;color:#172c40}table{border-collapse:collapse;width:100%}td,th{padding:7px;border-bottom:1px solid #ddd;text-align:left}img{max-width:100%;height:auto}a{color:#175c91}</style></head><body>',
       '<h1>M13: South Florida coupled ecosystem evidence</h1>',
       '<p>Retrospective, target-specific daily predictors. No causal transport, ecological health, prospective deployment or cross-station level pooling. Conditional bootstrap intervals are exploratory, not multiplicity-adjusted.</p>',
       '<p><a href="prior_expert_registry.csv">Prior expert registry</a> | <a href="coupled_expert_registry.csv">New policy registry</a> | <a href="metrics.csv">Metrics</a> | <a href="target_skill_differences.csv">Paired skill differences</a> | <a href="paired_comparisons.csv">Paired intervals</a> | <a href="edge_stability.csv">Edge stability</a> | <a href="lag_sensitivity.csv">Lag sensitivity</a> | <a href="frozen_plan.json">Frozen plan</a></p>']
    for name in ("category_links","lag_heatmap","station_map","skill","lags","mixture_weights"):
        h.append(f'<h2>{esc(name.replace("_"," ").title())}</h2><img src="visuals/{name}.svg" alt="{esc(name)}">')
    h.append('<h2>Target evidence</h2><table><tr><th>Window</th><th>Target</th><th>Region / category</th><th>Status</th><th>Matched test</th><th>Figures</th></tr>')
    for r in status:
        key=(r["window"],r["target"])
        ll=" | ".join(f'<a href="visuals/{n}.svg">{esc(n.rsplit("_",1)[-1])}</a>' for n in links.get(key,[]))
        h.append('<tr>'+''.join(f'<td>{esc(str(x))}</td>' for x in (r["window"],r["target"],r["region"]+" / "+r["category"],r["status"],r["matched_test_pairs"]))+f'<td>{ll}</td></tr>')
    h.append('</table></body></html>')
    (out/"atlas.html").write_text("\n".join(h),encoding="utf-8")
