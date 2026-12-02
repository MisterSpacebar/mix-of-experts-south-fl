"""Organized M15 atlas: evidence-linked figures, maps, ensembles and scenarios."""
from pathlib import Path
from collections import defaultdict
import csv,html,os,shutil
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch
from .m15_dynamics import TARGETS,NAMES,HORIZONS
from .m15_probability import METHODS,STATES,SCENARIOS
from .m15_visuals import short

LABEL=dict(zip(TARGETS,NAMES))
COLORS=["#1768a5","#129184","#8059a5","#c47b32","#8795a1"]
CATEGORIES={
 "01_networks":"Networks and geography","02_coverage":"Data coverage",
 "03_deterministic":"Deterministic skill and diagnostics","04_trajectories":"Deterministic trajectories",
 "05_stability":"Dynamic stability","06_probability":"Probabilistic forecasts",
 "07_states":"Thermal state transitions","08_scenarios":"Conditional scenarios"}

def read(p):
    with p.open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))

def category(name):
    if name in ("dynamic_network","coefficient_heatmap","station_locations"):return "01_networks"
    if name in ("coverage","horizon_coverage"):return "02_coverage"
    if name.startswith("daily_paths_") or name.endswith("_trajectories"):return "04_trajectories"
    if name.startswith("stress_") or name=="jacobian_stability":return "05_stability"
    return "03_deterministic"

def relative(p,root):return os.path.relpath(p,root).replace(os.sep,"/")

def render(p,cal,prob,prior,cp,b,root):
    catalog=[];figroot=p/"figures"
    for k in CATEGORIES:(figroot/k).mkdir(parents=True)
    prior_vis=prior/cp["stages"]["visuals"]["path"]
    prior_det=prior/cp["stages"]["deterministic"]["path"]
    prior_closure=prior/cp["stages"]["closure"]["path"]
    # Verify each inherited file before copying, including the actual resumed attempt.
    import hashlib
    from html.parser import HTMLParser
    def verified(path,h):
        raw=path.read_bytes()
        candidates=[raw]
        if path.suffix in (".svg",".html"):
            lf=raw.replace(b"\r\n",b"\n");candidates.extend([lf,lf.replace(b"\n",b"\r\n")])
        for x in candidates:
            if hashlib.sha256(x).hexdigest()==h:return x
        raise ValueError("inherited visual drift "+str(path))
    certified={path:verified(prior_vis/path,h) for path,h in cp["stages"]["visuals"]["files"].items()}
    # Recover original captions and title rather than inventing replacements.
    class Captions(HTMLParser):
        def __init__(self):
            super().__init__();self.items={};self.active=False;self.field=None
        def handle_starttag(self,tag,attrs):
            if tag=="figure":self.active=True;self.name=None;self.title="";self.caption=""
            if self.active and tag in ("h2","figcaption"):self.field=tag
            if self.active and tag=="img":self.name=Path(dict(attrs)["src"]).stem
        def handle_data(self,data):
            if self.active and self.field=="h2":self.title+=data
            if self.active and self.field=="figcaption":self.caption+=data
        def handle_endtag(self,tag):
            if tag in ("h2","figcaption"):self.field=None
            if tag=="figure" and self.active:
                self.items[self.name]=(self.title,self.caption.split(" · PNG")[0]);self.active=False
    parser=Captions();parser.feed(certified["atlas.html"].decode("utf-8"))
    def inherited_evidence(name):
        if name in ("dynamic_network","coefficient_heatmap"):return prior_closure/"closure_edges.csv"
        if name=="station_locations":return prior_closure/"state_inventory.csv"
        if name=="coverage":return prior_closure/"state_inventory.csv"
        if name.startswith("stress_"):return prior_det/"stress_tests.csv"
        if name=="jacobian_stability":return prior_det/"jacobian_stability.csv"
        if name=="paired_intervals":return prior_det/"paired_intervals.csv"
        if name=="forcing_skill":return prior_det/"forcing_metrics.csv"
        if name.startswith("daily_paths_") or name.endswith(("_trajectories","_parity")) or name=="error_distribution":return prior_det/"predictions.csv"
        return prior_det/"metrics.csv"
    for svg in sorted((prior_vis/"figures").glob("*.svg")):
        cat=category(svg.stem);dest=figroot/cat/svg.stem
        for ext in (".svg",".png"):dest.with_suffix(ext).write_bytes(certified["figures/"+svg.stem+ext])
        title,caption=parser.items.get(svg.stem,(svg.stem.replace("_"," "),"Original deterministic figure; exposed development."))
        catalog.append(dict(category=cat,title=title,svg=relative(dest.with_suffix(".svg"),p),
             png=relative(dest.with_suffix(".png"),p),source="M15.1-2 inherited",evidence=relative(inherited_evidence(svg.stem),p),
             caption=caption))
    def save(fig,cat,name,title,evidence,caption):
        dest=figroot/cat/name
        fig.tight_layout();fig.savefig(dest.with_suffix(".svg"),bbox_inches="tight")
        fig.savefig(dest.with_suffix(".png"),dpi=200,bbox_inches="tight");plt.close(fig)
        catalog.append(dict(category=cat,title=title,svg=relative(dest.with_suffix(".svg"),p),png=relative(dest.with_suffix(".png"),p),
            source="M15.3-6",evidence=relative(evidence,p),caption=caption))
    inv=read(prior_closure/"state_inventory.csv");edges=read(prior_closure/"closure_edges.csv")
    stations={x["key"]:x for x in inv};ee=[x for x in edges if x["model"]=="coupled"]
    # Geographic edges use actual coordinates, not transport pathways.
    fig,ax=plt.subplots(figsize=(10,6));sites={}
    for x in inv:
        if x["latitude"] and x["longitude"]:
            site=x["key"].split("|")[0];sites[site]=(float(x["longitude"]),float(x["latitude"]))
    for x in ee:
        a=x["source"].split("|")[0];z=x["target"].split("|")[0]
        if a==z or a not in sites or z not in sites:continue
        w=float(x["standardized_weight"])
        rad=.18 if x["role"]=="endogenous" else -.16
        ax.add_patch(FancyArrowPatch(sites[a],sites[z],arrowstyle="-|>",mutation_scale=13,
            connectionstyle=f"arc3,rad={rad}",color="#087e87" if w>=0 else "#b34e40",linewidth=.6+2*abs(w),alpha=.65,shrinkA=8,shrinkB=8))
    thermal={k.split("|")[0] for k in TARGETS}
    for k,(lon,lat) in sites.items():
        label=next((LABEL[t] for t in TARGETS if t.startswith(k+"|")),k.rsplit("-",1)[-1])
        ax.scatter(lon,lat,s=65 if k in thermal else 40,color="#1768a5" if k in thermal else "#8795a1",zorder=4)
        ax.annotate(label,(lon,lat),xytext=(5,6),textcoords="offset points",fontsize=9)
    ax.set_xlim(min(x[0] for x in sites.values())-.22,max(x[0] for x in sites.values())+.25)
    ax.set_ylim(min(x[1] for x in sites.values())-.16,max(x[1] for x in sites.values())+.16)
    ax.set_aspect(1/np.cos(np.deg2rad(25)));ax.grid(alpha=.18)
    ax.set_xlabel("Longitude (°)");ax.set_ylabel("Latitude (°)");ax.set_title("Geographic predictive dependency network")
    save(fig,"01_networks","geographic_fcm","Geographic FCM network",prior_closure/"closure_edges.csv",
         "Actual source coordinates; teal positive/red negative standardized coefficients. Co-located features and self loops are represented in target diagrams. Not a transport map; no coastline implied.")
    # Separate target-focused signed networks with every coefficient labeled.
    for k in TARGETS:
        rr=[x for x in ee if x["target"]==k]
        fig,ax=plt.subplots(figsize=(10,max(4,.65*len(rr)+1.4)));ax.set_xlim(0,1);ax.set_ylim(0,1);ax.axis("off")
        ax.text(.83,.5,LABEL[k]+"\nnext-day water temperature",ha="center",va="center",fontsize=11,
            bbox=dict(boxstyle="round,pad=.5",fc="#e9f4fb",ec="#1768a5"))
        for i,x in enumerate(rr):
            y=1-(i+1)/(len(rr)+1);w=float(x["standardized_weight"]);c="#087e87" if w>=0 else "#b34e40"
            label=short(x["source"])+"\n"+x["mode"]+" / lag "+x["lag"]+"d"
            ax.text(.20,y,label,ha="center",va="center",fontsize=9,bbox=dict(boxstyle="round,pad=.3",fc="white",ec=c))
            ax.annotate("",xy=(.68,.5),xytext=(.39,y),arrowprops=dict(arrowstyle="->",color=c,lw=.7+2*abs(w),alpha=.7))
            ax.text(.43,y,f"{w:+.3f}",fontsize=9,color=c,va="center")
        ax.set_title(LABEL[k]+" — frozen residual FCM")
        save(fig,"01_networks","target_"+k.split("|")[0].rsplit("-",1)[-1],LABEL[k]+" signed network",prior_closure/"closure_edges.csv",
             "Weights are standardized predictor coefficients, including lagged self-state. Not causal effects.")
    innovations=read(cal/"joint_innovations.csv")
    cols=list(innovations[0])[1:];matrix=np.asarray([[float(x[k]) for k in cols] for x in innovations])
    # Constant series have undefined correlations; mark blank.
    with np.errstate(invalid="ignore",divide="ignore"):corr=np.corrcoef(matrix,rowvar=False)
    fig,ax=plt.subplots(figsize=(10,8));im=ax.imshow(corr,cmap="RdBu",vmin=-1,vmax=1)
    labels=[k.split(":",1)[0]+" / "+short(k.split(":",1)[1]) for k in cols]
    ax.set_xticks(range(len(cols)),labels,rotation=75,ha="right",fontsize=7);ax.set_yticks(range(len(cols)),labels,fontsize=7)
    fig.colorbar(im,ax=ax,label="Correlation");ax.set_title("Joint historical innovation correlation")
    save(fig,"06_probability","innovation_correlation","Joint innovation correlation",cal/"joint_innovations.csv","2024–25 historical residuals, partly in-sample; correlations are not causal.")
    metrics=read(prob/"probability_metrics.csv");pred=read(prob/"probability_predictions.csv")
    for k in TARGETS:
        fig,axes=plt.subplots(1,2,figsize=(11,4))
        for m,c in zip(METHODS,COLORS):
            rr=sorted([x for x in metrics if x["target"]==k and x["policy"]==m],key=lambda x:int(x["horizon"]))
            if not rr:continue
            hs=[int(x["horizon"]) for x in rr]
            axes[0].plot(hs,[float(x["crps"]) for x in rr],marker="o",color=c,label=m)
            axes[1].plot(hs,[float(x["coverage_80"]) for x in rr],marker="o",color=c,label=m)
        axes[0].set_ylabel("CRPS (°C)");axes[1].set_ylabel("Empirical 80% coverage");axes[1].axhline(.8,color="black",ls=":");axes[1].set_ylim(0,1.05)
        for ax in axes:ax.set_xlabel("Days");ax.set_xticks(HORIZONS)
        axes[0].legend(fontsize=7);fig.suptitle(LABEL[k])
        save(fig,"06_probability","scores_"+k.split("|")[0].rsplit("-",1)[-1],LABEL[k]+" probability scores",prob/"probability_metrics.csv",
             "CRPS lower is better; nominal 80% coverage is a reference, not proof of calibration.")
    fig,axes=plt.subplots(1,3,figsize=(12,4),sharey=True)
    for ax,k in zip(axes,TARGETS):
        for m,c in zip(METHODS,COLORS):
            rr=sorted([x for x in metrics if x["target"]==k and x["policy"]==m],key=lambda x:int(x["horizon"]))
            if rr:ax.plot([int(x["horizon"]) for x in rr],[float(x["width_80"]) for x in rr],marker="o",color=c,label=m)
        ax.set_xticks(HORIZONS);ax.set_xlabel("Days");ax.set_title(LABEL[k])
    axes[0].set_ylabel("Mean 80% interval width (°C)");axes[-1].legend(fontsize=7)
    save(fig,"06_probability","interval_width","Prediction interval width",prob/"probability_metrics.csv","Pointwise empirical intervals; narrower is not better unless coverage is adequate.")
    fig,axes=plt.subplots(1,3,figsize=(12,4),sharex=True,sharey=True)
    for ax,k in zip(axes,TARGETS):
        for m,c in zip(METHODS,COLORS):
            rr=[x for x in metrics if x["target"]==k and x["policy"]==m and x["horizon"]=="14"]
            if rr:ax.plot([.5,.8,.95],[float(rr[0]["coverage_"+str(i)]) for i in (50,80,95)],marker="o",color=c,label=m)
        ax.plot([.45,1],[.45,1],ls=":",color="black");ax.set_xlim(.45,1);ax.set_ylim(0,1.02);ax.set_title(LABEL[k]);ax.set_xlabel("Nominal coverage")
    axes[0].set_ylabel("Observed coverage");axes[-1].legend(fontsize=7)
    save(fig,"06_probability","calibration_14d","14-day coverage calibration",prob/"probability_metrics.csv","Reliability of central intervals on exposed evaluation; not independent validation.")
    fig,axes=plt.subplots(2,3,figsize=(11,6),sharex=True,sharey=True)
    for ax,h in zip(axes.flat,HORIZONS):
        for m,c in zip(METHODS,COLORS):
            a=[float(x["pit_midrank"]) for x in pred if int(x["horizon"])==h and x["policy"]==m]
            if a:ax.hist(a,bins=np.linspace(0,1,11),weights=np.ones(len(a))/len(a),histtype="step",color=c,label=m)
        ax.axhline(.1,color="black",ls=":");ax.set_title(str(h)+" days")
    axes.flat[-1].axis("off");axes.flat[-1].legend(*axes.flat[0].get_legend_handles_labels(),loc="center",fontsize=8)
    fig.suptitle("Pooled descriptive ensemble PIT histograms")
    save(fig,"06_probability","pit","PIT diagnostics",prob/"probability_predictions.csv","Midrank PIT, pooled same-unit dependent stations; uniformity is a diagnostic, not a formal calibration test.")
    fans=read(prob/"fan_quantiles.csv");sample=read(prob/"sample_paths.csv")
    for o in sorted({x["origin"] for x in fans}):
        fig,axes=plt.subplots(3,1,figsize=(10,8),sharex=True)
        for ax,k in zip(axes,TARGETS):
            rr=[x for x in fans if x["origin"]==o and x["target"]==k and x["policy"]=="coupled_joint"]
            d=[int(x["day"]) for x in rr]
            for lo,hi,a in (("q025","q975",.12),("q10","q90",.23)):
                ax.fill_between(d,[float(x[lo]) for x in rr],[float(x[hi]) for x in rr],color=COLORS[0],alpha=a)
            for draw in sorted({x["draw"] for x in sample if x["origin"]==o and x["target"]==k})[:10]:
                ss=[x for x in sample if x["origin"]==o and x["target"]==k and x["draw"]==draw]
                ax.plot([int(x["day"]) for x in ss],[float(x["temperature"]) for x in ss],color=COLORS[0],alpha=.13,lw=.7)
            ax.plot(d,[float(x["median"]) for x in rr],color=COLORS[0],label="ensemble median")
            ax.plot(d,[float(x["actual"]) if x["actual"] else np.nan for x in rr],color="black",marker=".",label="observed")
            ax.set_ylabel("°C");ax.set_title(LABEL[k],loc="left",fontsize=10)
        axes[0].legend(fontsize=8);axes[-1].set_xlabel("Days after origin");fig.suptitle("Coupled ensemble — "+o)
        save(fig,"06_probability","fan_"+o,"Ensemble fan "+o,prob/"fan_quantiles.csv","First eligible monthly origin; shaded pointwise 80%/95% intervals, sample trajectories, not simultaneous bands.")
    transitions=read(cal/"transition_matrix.csv");res=read(cal/"residence_times.csv");sm=read(prob/"state_metrics.csv")
    for k in TARGETS:
        mat=np.asarray([[float(next(x["probability"] for x in transitions if x["target"]==k and x["from_state"]==a and x["to_state"]==z)) for z in STATES] for a in STATES])
        fig,ax=plt.subplots(figsize=(6,5));im=ax.imshow(mat,vmin=0,vmax=1,cmap="Blues")
        ax.set_xticks(range(4),STATES,rotation=30,ha="right");ax.set_yticks(range(4),STATES)
        for i in range(4):
            for j in range(4):ax.text(j,i,f"{mat[i,j]:.2f}",ha="center",va="center",color="white" if mat[i,j]>.55 else "black")
        ax.set_xlabel("Next state");ax.set_ylabel("Current state");ax.set_title(LABEL[k]+" transition probabilities");fig.colorbar(im,ax=ax)
        sid=k.split("|")[0].rsplit("-",1)[-1]
        save(fig,"07_states","matrix_"+sid,LABEL[k]+" Markov matrix",cal/"transition_matrix.csv","Laplace-smoothed consecutive-day transitions, 2024–25.")
        fig,ax=plt.subplots(figsize=(7,6));ax.axis("off");ax.set_xlim(-1.5,1.5);ax.set_ylim(-1.35,1.35)
        pos=[(-.8,.75),(.8,.75),(.8,-.75),(-.8,-.75)]
        for i,(x,y) in enumerate(pos):
            ax.text(x,y,STATES[i]+"\nself: "+f"{mat[i,i]:.2f}",ha="center",va="center",bbox=dict(boxstyle="round",fc="#e9f4fb",ec="#1768a5"))
            for j,(xx,yy) in enumerate(pos):
                if i==j or mat[i,j]<.08:continue
                ax.add_patch(FancyArrowPatch((x,y),(xx,yy),connectionstyle="arc3,rad=.16",arrowstyle="-|>",mutation_scale=12,shrinkA=36,shrinkB=36,color="#1768a5",alpha=.65,lw=.6+4*mat[i,j]))
        ax.set_title(LABEL[k]+" thermal state network")
        save(fig,"07_states","network_"+sid,LABEL[k]+" state transition network",cal/"transition_matrix.csv","Arrow width reflects transition probability; links below 0.08 omitted visually only. Self-transition shown at each node.")
        fig,axes=plt.subplots(1,2,figsize=(10,4))
        for i,s in enumerate(STATES):
            rr=[int(x["duration_days"]) for x in res if x["target"]==k and x["state"]==s and x["left_censored"]=="False" and x["right_censored"]=="False"]
            if rr:axes[0].scatter([i]*len(rr),rr,s=9,alpha=.3,color=COLORS[0])
        axes[0].set_xticks(range(4),STATES,rotation=25,ha="right");axes[0].set_ylabel("Completed spell (days)")
        for m,c in zip(("coupled_joint","local_joint","markov","state_persistence"),COLORS):
            rr=sorted([x for x in sm if x["target"]==k and x["policy"]==m],key=lambda x:int(x["horizon"]))
            if rr:axes[1].plot([int(x["horizon"]) for x in rr],[float(x["brier"]) for x in rr],marker="o",label=m,color=c)
        axes[1].set_xticks(HORIZONS);axes[1].set_xlabel("Days");axes[1].set_ylabel("Multiclass Brier score");axes[1].legend(fontsize=7)
        fig.suptitle(LABEL[k])
        save(fig,"07_states","duration_skill_"+sid,LABEL[k]+" state duration and skill",prob/"state_metrics.csv","Completed spells only; censored spells remain in residence-time table. Lower Brier is better.")
    scenario=read(prob/"scenario_sensitivity.csv")
    for o in sorted({x["origin"] for x in scenario}):
        fig,axes=plt.subplots(3,1,figsize=(10,8),sharex=True)
        for ax,k in zip(axes,TARGETS):
            for name,c in zip(SCENARIOS,COLORS):
                rr=[x for x in scenario if x["origin"]==o and x["target"]==k and x["scenario"]==name]
                d=[int(x["day"]) for x in rr]
                ax.plot(d,[float(x["paired_delta_median"]) for x in rr],color=c,label=name)
                ax.fill_between(d,[float(x["paired_delta_q10"]) for x in rr],[float(x["paired_delta_q90"]) for x in rr],color=c,alpha=.10)
            ax.set_ylabel("Δ °C");ax.set_title(LABEL[k],loc="left",fontsize=10)
        axes[0].legend(fontsize=8,ncol=2);axes[-1].set_xlabel("Days");fig.suptitle("Conditional sensitivity — "+o)
        save(fig,"08_scenarios","scenario_"+o,"Scenario sensitivity "+o,prob/"scenario_sensitivity.csv","Paired common-random-number differences versus baseline; prescribed forcing offsets are not causal interventions.")
    from .m15_dynamics import table
    table(p/"figure_catalog.csv",catalog)
    # Optional links to the earlier full cross-system and temporal atlases.
    earlier=[("M13 cross-system atlas",root/"data/m13/coupling_v1/atlas.html")]
    temporal=root/"data/m14/temporal_v1"
    if (temporal/"checkpoint.json").exists():
        from .regional_pipeline import json_at
        earlier.append(("M14 temporal atlas",temporal/json_at(temporal/"checkpoint.json")["stages"]["integration"]["path"]/"atlas.html"))
    earlier=[(label,path) for label,path in earlier if path.is_file()]
    esc=html.escape
    h=['<!doctype html><html><head><meta charset="utf-8"><title>M15 visual evidence atlas</title><style>body{font:15px system-ui;max-width:1180px;margin:auto;padding:28px;color:#20344a}nav{display:flex;flex-wrap:wrap;gap:12px}a{color:#1768a5}section{margin-top:36px;border-top:1px solid #ccd5dc}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:24px}figure{margin:0;padding:12px;border:1px solid #d7dfe5;border-radius:6px}img{width:100%;height:auto}figcaption{font-size:13px;color:#536474}</style></head><body>',
       '<h1>M15 — coastal thermal visual evidence atlas</h1><p>2026 exposed retrospective development. Historical partly in-sample residual library; no independent, causal or operational claim.</p><p><a href="figure_catalog.csv">Figure catalog</a> | <a href="'+esc(relative(prior_vis/"atlas.html",p))+'">Original deterministic atlas</a></p><nav>']
    for label,path in earlier:h.append(f'<a href="{esc(relative(path,p))}">{esc(label)}</a>')
    for cat,title in CATEGORIES.items():h.append(f'<a href="#{cat}">{esc(title)}</a>')
    h.append("</nav>")
    for cat,title in CATEGORIES.items():
        h.append(f'<section id="{cat}"><h2>{esc(title)}</h2><div class="grid">')
        for x in [r for r in catalog if r["category"]==cat]:
            h.append(f'<figure><h3>{esc(x["title"])}</h3><a href="{esc(x["svg"])}"><img loading="lazy" src="{esc(x["svg"])}" alt="{esc(x["title"])}"></a><figcaption>{esc(x["caption"])}<p><a href="{esc(x["png"])}">PNG</a> | <a href="{esc(x["svg"])}">SVG</a> | <a href="{esc(x["evidence"])}">Evidence table</a></p></figcaption></figure>')
        h.append("</div></section>")
    h.append("</body></html>");(p/"atlas.html").write_text("\n".join(h),encoding="utf-8")
