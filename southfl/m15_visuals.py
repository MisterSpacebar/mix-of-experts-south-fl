"""Presentation-ready figures from actual M15 outputs, no invented observations."""
import csv,html
from collections import defaultdict
from datetime import date
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from .m15_dynamics import TARGETS,NAMES,HORIZONS,DAY,POLICIES,ORACLE,LOW,HIGH,initial,rollout

BLUE="#1966a4";TEAL="#0e887e";GRAY="#687887";ORANGE="#bd7330"
LABELS=dict(zip(TARGETS,NAMES))
COLORS=dict(zip(POLICIES,[GRAY,"#a0a9b0","#704b92","#518bc3",ORANGE,TEAL,BLUE]))
COLORS[ORACLE]="#a74b78"

def read(p):
    with p.open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))

def short(k):
    station,concept=k.split("|")
    name=next((n for t,n in LABELS.items() if t.split("|")[0]==station),station.rsplit("-",1)[-1])
    return name+" / "+concept.replace("_"," ")

def render(p,prep,e,bundle,ev):
    d=p/"figures";d.mkdir()
    rows=read(e/"predictions.csv");metrics=read(e/"metrics.csv");forcing=read(e/"forcing_metrics.csv")
    stability=read(e/"jacobian_stability.csv");stress=read(e/"stress_tests.csv");origins=read(e/"origins.csv")
    inventory=read(prep/"state_inventory.csv");edges=read(prep/"closure_edges.csv")
    intervals=read(e/"paired_intervals.csv")
    figures=[]
    def save(fig,name,title,caption):
        fig.tight_layout()
        fig.savefig(d/(name+".svg"),bbox_inches="tight")
        fig.savefig(d/(name+".png"),dpi=160,bbox_inches="tight")
        plt.close(fig);figures.append((name,title,caption))
    fig,ax=plt.subplots(figsize=(10,6));ax.axis("off");ax.set_xlim(0,1);ax.set_ylim(0,1)
    forc=bundle["closure"]["forcing"];pos={k:(.18,1-(i+1)/(len(forc)+1)) for i,k in enumerate(forc)}
    pos.update({k:(.77,.82-i*.32) for i,k in enumerate(TARGETS)})
    for x in edges:
        if x["model"]!="coupled":continue
        src,tgt=x["source"],x["target"];w=float(x["standardized_weight"])
        if src==tgt:continue
        a,z=pos[src],pos[tgt]
        ax.annotate("",xy=z,xytext=a,arrowprops=dict(arrowstyle="->",color=TEAL if w>=0 else "#b04b3c",alpha=.55,lw=.5+2*abs(w),shrinkA=25,shrinkB=25,connectionstyle="arc3,rad=.13" if src in TARGETS else "arc3,rad=0"))
    for k,(x,y) in pos.items():ax.text(x,y,short(k),ha="center",va="center",fontsize=8,bbox=dict(boxstyle="round,pad=.4",fc="#e9f5f4" if k in TARGETS else "#f1f4f6",ec=TEAL if k in TARGETS else GRAY))
    ax.set_title("Frozen coastal thermal predictive network",fontsize=15)
    save(fig,"dynamic_network","Dynamic network","External forcing at left, evolving water temperature at right. Signed standardized edges; self-loops omitted here, retained in coefficients. Not transport.")
    fig,ax=plt.subplots(figsize=(8,5))
    ee=[x for x in edges if x["model"]=="coupled"];sources=sorted({x["source"]+" / "+x["mode"] for x in ee})
    matrix=np.zeros((len(sources),3));mask=np.ones_like(matrix,dtype=bool)
    for x in ee:
        i=sources.index(x["source"]+" / "+x["mode"]);j=TARGETS.index(x["target"]);matrix[i,j]=float(x["standardized_weight"]);mask[i,j]=False
    im=ax.imshow(np.ma.masked_array(matrix,mask),cmap="RdBu",vmin=-1,vmax=1,aspect="auto")
    ax.set_yticks(range(len(sources)),[short(k.split(" / ")[0])+" / "+k.split(" / ")[1] for k in sources],fontsize=7)
    ax.set_xticks(range(3),NAMES);fig.colorbar(im,ax=ax,label="Standardized coefficient")
    save(fig,"coefficient_heatmap","Coefficient heatmap","All frozen coupled features, including self-level and lagged changes; blank = not selected.")
    fig,ax=plt.subplots(figsize=(8,5))
    for x in inventory:
        if not x["latitude"] or not x["longitude"]:continue
        a,z=float(x["longitude"]),float(x["latitude"])
        ax.scatter(a,z,c=TEAL if x["role"]=="endogenous" else GRAY,s=45)
        if x["role"]=="endogenous":ax.annotate(short(x["key"]).split(" / ")[0],(a,z),xytext=(4,5),textcoords="offset points",fontsize=9)
    ax.set_xlabel("Longitude");ax.set_ylabel("Latitude");ax.set_title("Source-coordinate station locations")
    save(fig,"station_locations","Station locations","Coordinate scatter, not a coastline or hydrodynamic map.")
    fig,ax=plt.subplots(figsize=(10,5))
    for i,x in enumerate(inventory):
        ds=sorted(ev[x["key"]].values);ax.scatter(ds,[i]*len(ds),marker="|",s=25,color=TEAL if x["role"]=="endogenous" else GRAY)
    ax.set_yticks(range(len(inventory)),[short(x["key"]) for x in inventory],fontsize=8);fig.autofmt_xdate()
    ax.set_title("Actual 2026 observed days — gaps preserved")
    save(fig,"coverage","Observation coverage","Only observed daily dates; no gap filling.")
    for target,name in LABELS.items():
        for field,ylabel in (("mae","MAE (°C)"),("skill_vs_persistence","MAE skill vs persistence")):
            fig,ax=plt.subplots(figsize=(9,4))
            for policy in POLICIES:
                rr=sorted([x for x in metrics if x["scope"]=="origin_safe" and x["target"]==target and x["policy"]==policy and x[field]!=""],key=lambda x:int(x["horizon"]))
                if rr:ax.plot([int(x["horizon"]) for x in rr],[float(x[field]) for x in rr],marker="o",label=policy.replace("_"," "),color=COLORS[policy])
            if field!="mae":ax.axhline(0,color=GRAY,lw=.7)
            ax.set_xticks(HORIZONS);ax.set_xlabel("Forecast horizon (days)");ax.set_ylabel(ylabel);ax.set_title(name);ax.legend(fontsize=7,ncol=2)
            save(fig,target.split("|")[0].rsplit("-",1)[-1]+"_"+field,name+" "+ylabel,"Matched origin-safe forecasts; 2026 exposed development.")
        # Predetermined first eligible origin in each quarter with 14-day endpoints.
        q={}
        rr=[x for x in rows if x["target"]==target and x["scope"]=="origin_safe" and x["horizon"]=="14" and x["policy"]=="persistence"]
        for x in rr:q.setdefault((date.fromisoformat(x["origin"]).month-1)//3,x["origin"])
        fig,ax=plt.subplots(figsize=(9,4))
        for i,(quarter,o) in enumerate(sorted(q.items())):
            x=[r for r in rows if r["target"]==target and r["scope"]=="origin_safe" and r["origin"]==o and r["policy"]=="coupled_seasonal_forcing"]
            x=sorted(x,key=lambda r:int(r["horizon"]))
            if not x:continue
            xx=[0]+[int(r["horizon"]) for r in x];initial_value=float(x[0]["initial"])
            ax.plot(xx,[initial_value]+[float(r["prediction"]) for r in x],marker="o",label=o+" predicted")
            ax.plot(xx,[initial_value]+[float(r["actual"]) for r in x],ls="--",marker=".",color=ax.lines[-1].get_color(),label=o+" observed")
        ax.set_xticks((0,*HORIZONS));ax.set_xlabel("Days after origin");ax.set_ylabel("Water temperature (°C)");ax.set_title(name+" — selected origin trajectories");ax.legend(fontsize=7,ncol=2)
        save(fig,target.split("|")[0].rsplit("-",1)[-1]+"_trajectories",name+" forecast trajectories","First available 14-day origin per calendar quarter, not best-performing cases; only scored horizons shown.")
    # Full daily trajectories for a predetermined monthly origin; plotting
    # actual targets never feeds them back to the simulator.
    keys=bundle["closure"]["states"]+bundle["closure"]["forcing"]
    values={k:ev[k].values for k in keys}
    months={}
    for x in origins:
        o=date.fromisoformat(x["origin"])
        if x["status"]=="initialized" and int(x["max_horizon"])>=14:months.setdefault(o.month,o)
    for o in months.values():
        hist=initial(values,keys,o)
        cs=rollout(bundle,hist,o,14,"coupled","seasonal")
        cp=rollout(bundle,hist,o,14,"coupled","persistence")
        local=rollout(bundle,hist,o,14,"local_matched","seasonal")
        fig,axes=plt.subplots(3,1,figsize=(9,7),sharex=True)
        for ax,k in zip(axes,TARGETS):
            days=list(range(15))
            ax.plot(days,[values[k].get(o+DAY*i,np.nan) for i in days],color="black",marker=".",label="observed")
            for run,policy in ((cs,"coupled_seasonal_forcing"),(cp,"coupled_persistence_forcing"),(local,"local_recursive")):
                ax.plot(days,[run[k][o+DAY*i] for i in days],color=COLORS[policy],label=policy.replace("_"," "))
            ax.axhline(hist[k][o],color=GRAY,ls=":",label="persistence")
            ax.set_ylabel("°C");ax.set_title(LABELS[k],loc="left",fontsize=10)
        axes[0].legend(fontsize=7,ncol=2);axes[-1].set_xlabel("Days after forecast origin")
        fig.suptitle("Daily recursive paths — "+o.isoformat())
        save(fig,"daily_paths_"+o.isoformat(),"Daily paths: "+o.isoformat(),"First eligible monthly origin with 14-day calendar horizon. Missing observations break the black line; predicted trajectories remain continuous.")
    for k,name in LABELS.items():
        fig,axes=plt.subplots(1,2,figsize=(9,4))
        for ax,h in zip(axes,(7,14)):
            rr=[x for x in rows if x["target"]==k and x["scope"]=="origin_safe" and x["policy"]=="coupled_seasonal_forcing" and int(x["horizon"])==h]
            if rr:
                x=np.asarray([float(r["actual"]) for r in rr]);y=np.asarray([float(r["prediction"]) for r in rr])
                lo=min(x.min(),y.min());hi=max(x.max(),y.max())
                ax.scatter(x,y,s=12,alpha=.45,color=BLUE);ax.plot([lo,hi],[lo,hi],ls="--",color=GRAY)
                ax.set_aspect("equal",adjustable="box")
            ax.set_xlabel("Observed °C");ax.set_ylabel("Predicted °C");ax.set_title(str(h)+"-day horizon")
        fig.suptitle(name+" — forecast agreement")
        save(fig,k.split("|")[0].rsplit("-",1)[-1]+"_parity",name+" forecast agreement","Origin-safe coupled seasonal forcing, identical temperature units; diagonal denotes perfect prediction.")
    fig,ax=plt.subplots(figsize=(10,5))
    policies=("local_recursive","coupled_persistence_forcing","coupled_seasonal_forcing","direct_ridge")
    matrix=np.full((len(TARGETS)*len(policies),len(HORIZONS)),np.nan)
    labels=[]
    for i,k in enumerate(TARGETS):
        for j,policy in enumerate(policies):
            labels.append(LABELS[k]+" / "+policy.replace("_"," "))
            for x in metrics:
                if x["scope"]=="origin_safe" and x["target"]==k and x["policy"]==policy and x["skill_vs_persistence"]!="":matrix[i*len(policies)+j,HORIZONS.index(int(x["horizon"]))]=float(x["skill_vs_persistence"])
    limit=max(.1,float(np.nanmax(abs(matrix)))) if np.isfinite(matrix).any() else 1.
    im=ax.imshow(matrix,cmap="RdBu",vmin=-limit,vmax=limit,aspect="auto")
    ax.set_yticks(range(len(labels)),labels,fontsize=8);ax.set_xticks(range(len(HORIZONS)),HORIZONS);ax.set_xlabel("Horizon (days)")
    for i in range(len(labels)):
        for j in range(len(HORIZONS)):
            if np.isfinite(matrix[i,j]):ax.text(j,i,f"{matrix[i,j]:+.2f}",ha="center",va="center",fontsize=7)
    fig.colorbar(im,ax=ax,label="Skill vs persistence")
    save(fig,"skill_heatmap","Skill heatmap","Positive is better than persistence; native MAE not pooled.")
    fig,ax=plt.subplots(figsize=(9,4))
    for k in TARGETS:
        for policy,ls in (("coupled_seasonal_forcing","-"),(ORACLE,"--")):
            rr=sorted([x for x in metrics if x["scope"]=="conditional_matched" and x["target"]==k and x["policy"]==policy],key=lambda x:int(x["horizon"]))
            if rr:ax.plot([int(x["horizon"]) for x in rr],[float(x["mae"]) for x in rr],ls=ls,marker="o",label=LABELS[k]+" / "+policy.replace("_"," "))
    ax.set_xticks(HORIZONS);ax.set_ylabel("MAE (°C)");ax.set_xlabel("Horizon (days)");ax.legend(fontsize=7,ncol=2)
    save(fig,"forcing_conditional","Observed-forcing sensitivity","Dashed = future observed forcing, conditional hindcast only; matched to origin-safe forecasts.")
    fig,ax=plt.subplots(figsize=(8,4));ax.plot([date.fromisoformat(x["origin"]) for x in stability],[float(x["spectral_radius"]) for x in stability],color=BLUE,lw=1)
    ax.axhline(1,color=ORANGE,ls="--");ax.set_ylabel("Spectral radius");fig.autofmt_xdate()
    save(fig,"jacobian_stability","Local stability","Finite-difference augmented state Jacobian; radius above one is a local diagnostic, not proof of global instability.")
    fig,ax=plt.subplots(figsize=(9,4))
    for i,k in enumerate(TARGETS):
        rr=[x for x in stress if x["target"]==k]
        for j,x in enumerate(rr):
            ax.plot([i+(j-len(rr)/2)*.02]*2,[float(x["min_temperature"]),float(x["max_temperature"])],alpha=.65,color=TEAL if x["forcing"]=="seasonal" else GRAY)
    ax.axhline(LOW,color=ORANGE,ls="--");ax.axhline(HIGH,color=ORANGE,ls="--");ax.set_xticks(range(3),NAMES);ax.set_ylabel("90-day trajectory range (°C)")
    save(fig,"stress_ranges","Long-run diagnostic ranges","Unvalidated stress tests; lines span each run's minimum/maximum, not probability intervals.")
    # Show the full 90-day stress paths, rather than just their extrema.
    fig,axes=plt.subplots(3,1,figsize=(9,7),sharex=True)
    stress_origins=sorted({date.fromisoformat(x["origin"]) for x in stress})
    for o in stress_origins:
        hist=initial(values,keys,o)
        for policy in ("seasonal","persistence"):
            run=rollout(bundle,hist,o,90,"coupled",policy)
            for ax,k in zip(axes,TARGETS):
                ax.plot(range(91),[run[k][o+DAY*i] for i in range(91)],color=TEAL if policy=="seasonal" else GRAY,alpha=.35,lw=.9)
    from matplotlib.lines import Line2D
    for ax,k in zip(axes,TARGETS):
        ax.axhline(LOW,color=ORANGE,ls=":",lw=.8);ax.axhline(HIGH,color=ORANGE,ls=":",lw=.8)
        ax.set_ylabel("°C");ax.set_title(LABELS[k],loc="left",fontsize=10)
    axes[0].legend(handles=[Line2D([0],[0],color=TEAL,label="seasonal forcing"),Line2D([0],[0],color=GRAY,label="persistent forcing")],fontsize=8)
    axes[-1].set_xlabel("Days since initialization");fig.suptitle("90-day deterministic stress trajectories")
    save(fig,"stress_paths","Long-run trajectory diagnostics","First initialized origin per month. No observational validation at 90 days; diagnostic bounds are not ecological thresholds.")
    fig,ax=plt.subplots(figsize=(9,4))
    for k in TARGETS:
        for scope,ls in (("origin_safe","-"),("conditional_matched","--")):
            rr=sorted([x for x in metrics if x["target"]==k and x["scope"]==scope and x["policy"]=="persistence"],key=lambda x:int(x["horizon"]))
            if rr:ax.plot([int(x["horizon"]) for x in rr],[int(x["n"]) for x in rr],ls=ls,marker="o",label=LABELS[k]+" / "+scope.replace("_"," "))
    ax.set_xticks(HORIZONS);ax.set_xlabel("Forecast horizon (days)");ax.set_ylabel("Matched forecast origins");ax.legend(fontsize=7,ncol=2)
    save(fig,"horizon_coverage","Forecast coverage by horizon","Conditional observed-forcing experiment uses a separate complete forcing-path mask.")
    fig,ax=plt.subplots(figsize=(9,5))
    rr=[x for x in intervals if x["scope"]=="origin_safe" and x["policy"]=="coupled_seasonal_forcing" and x["reference"]=="persistence" and x["method"]=="centered_block_multiplier" and x["block_days"]=="14"]
    for i,x in enumerate(rr):
        c=TEAL if x["adequate_blocks"]=="True" else GRAY
        ax.plot([float(x["ci_low"]),float(x["ci_high"])],[i,i],color=c);ax.scatter(float(x["mean_delta"]),i,color=c,s=15)
    ax.axvline(0,color=GRAY,ls="--");ax.set_yticks(range(len(rr)),[LABELS[x["target"]]+" / "+x["horizon"]+"d" for x in rr],fontsize=8);ax.set_xlabel("Paired MAE difference (°C)")
    save(fig,"paired_intervals","Paired forecast uncertainty","Centered block multiplier, 14-day calendar blocks; negative favors coupling. Gray = fewer than eight blocks.")
    # Forcing skill normalizes each source against its own matched persistence.
    fig,ax=plt.subplots(figsize=(9,4))
    lookup={(x["source"],x["horizon"],x["policy"]):float(x["mae"]) for x in forcing}
    for k in bundle["closure"]["forcing"]:
        xx=[];yy=[]
        for h in HORIZONS:
            a=lookup.get((k,str(h),"seasonal"));z=lookup.get((k,str(h),"persistence"))
            if a is not None and z is not None and z>0:xx.append(h);yy.append(1-a/z)
        ax.plot(xx,yy,marker="o",label=short(k))
    ax.axhline(0,color=GRAY,lw=.7);ax.set_xticks(HORIZONS);ax.set_ylabel("Forcing MAE skill");ax.set_xlabel("Horizon (days)");ax.legend(fontsize=7,ncol=2)
    save(fig,"forcing_skill","Forcing forecast skill","Separate source-level normalized errors; different physical units are not averaged.")
    fig,ax=plt.subplots(figsize=(9,4))
    data=[];names=[]
    for h in HORIZONS:
        rr=[float(x["prediction"])-float(x["actual"]) for x in rows if x["scope"]=="origin_safe" and x["horizon"]==str(h) and x["policy"]=="coupled_seasonal_forcing"]
        if rr:data.append(rr);names.append(str(h))
    if data:ax.boxplot(data);ax.set_xticks(range(1,len(names)+1),names)
    ax.axhline(0,color=GRAY,lw=.7);ax.set_xlabel("Horizon (days)");ax.set_ylabel("Error (°C)");ax.set_title("Descriptive pooled coastal temperature errors")
    save(fig,"error_distribution","Forecast error distributions","All three temperature stations share units; pooled errors are descriptive and dependent.")
    esc=html.escape
    # Relative links remain portable even when a checkpoint needs attempt_02.
    import os
    evidence_links=[("Closure edges",prep/"closure_edges.csv"),("State inventory",prep/"state_inventory.csv"),
                    ("Metrics",e/"metrics.csv"),("Predictions",e/"predictions.csv"),
                    ("Forcing metrics",e/"forcing_metrics.csv"),("Paired intervals",e/"paired_intervals.csv"),
                    ("One-step replay",e/"one_step_replay_check.csv"),("Stability",e/"jacobian_stability.csv"),
                    ("Stress tests",e/"stress_tests.csv")]
    h=['<!doctype html><html><head><meta charset="utf-8"><title>M15 visual atlas</title><style>body{font:16px system-ui;color:#17314c;max-width:1120px;margin:auto;padding:25px}img{max-width:100%}figure{margin:28px 0;border-top:1px solid #ddd;padding-top:16px}figcaption{color:#485766}a{color:#1966a4}</style></head><body>',
       '<h1>M15: coastal thermal dynamics</h1><p>All results are retrospective development on M14-exposed 2026 observations. No independent validation, causal transport, probabilistic trajectories or operational forecast claims.</p>',
       '<p>Each figure is available as vector SVG and high-resolution PNG. Observed-forcing results are conditional diagnostics, not origin-safe forecasts.</p>']
    h.append("<p>"+" | ".join(f'<a href="{esc(os.path.relpath(path,p).replace(chr(92),"/"))}">{esc(label)}</a>' for label,path in evidence_links)+"</p>")
    for name,title,caption in figures:h.append(f'<figure><h2>{esc(title)}</h2><img src="figures/{name}.svg" alt="{esc(title)}"><figcaption>{esc(caption)} · <a href="figures/{name}.png">PNG</a> · <a href="figures/{name}.svg">SVG</a></figcaption></figure>')
    h.append("</body></html>");(p/"atlas.html").write_text("\n".join(h),encoding="utf-8")
