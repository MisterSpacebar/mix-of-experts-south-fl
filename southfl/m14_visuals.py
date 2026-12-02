"""Offline M14 atlas, diagnostic figures, and reserved hindcasts."""
from collections import defaultdict
from datetime import date
import html
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

def render(p,rows,metrics,status,evidence,weights):
    v=p/"visuals";v.mkdir()
    def save(fig,name):
        fig.tight_layout();fig.savefig(v/(name+".svg"),bbox_inches="tight")
        fig.savefig(v/(name+".png"),dpi=130,bbox_inches="tight");plt.close(fig)
    for label,reserved in (("rolling_skill",False),("reserved_skill",True)):
        fig,ax=plt.subplots(figsize=(10,5));names=[];data=[]
        for co in (("marine",) if reserved else ("marine","bay_reef","usgs")):
            for policy in ("local_static","local_regime","full_static","full_regime"):
                r=[x["skill_vs_persistence"] for x in metrics if x["cohort"]==co and (x["fold"]=="reserved_2026" if reserved else x["fold"].startswith("rolling")) and x["scope"]=="full" and x["policy"]==policy and x["stratum"]=="all" and x["eligible"] and x["skill_vs_persistence"]!=""]
                if r:names.append(co+"\n"+policy);data.append(r)
        if data:ax.boxplot(data);ax.set_xticks(range(1,len(names)+1),names,rotation=25,ha="right")
        ax.axhline(0,color="black",lw=.7);ax.set_ylabel("Skill vs persistence");ax.set_title("Reserved 2026, no refits" if reserved else "Rolling development — M13-informed")
        save(fig,label)
    fig,ax=plt.subplots(figsize=(8,4))
    names=["persistence","self_ar","local_basic","local_enhanced","geography","subsystem","coupled"]
    for g in ("global","high_change","low_change"):
        rr=[w for w in weights if w["fold"]=="reserved_2026" and w["gate"]=="full" and w["regime"]==g]
        n=len({w["target"] for w in rr})
        if n:ax.plot(names,[sum(w["weight"] for w in rr if w["policy"]==k)/n for k in names],marker="o",label=g)
    ax.tick_params(axis="x",rotation=25);ax.set_ylabel("Mean gate weight");ax.set_title("Frozen full gate — available calibrated regimes");ax.legend()
    save(fig,"regime_weights")
    grouped=defaultdict(list)
    for x in rows:
        if x["fold"] in ("reserved_2026","m13_frozen_2026"):grouped[x["fold"],x["target"]].append(x)
    links={}
    for i,((fold,key),rr) in enumerate(sorted(grouped.items())):
        scope="matched" if fold=="m13_frozen_2026" else "full"
        actual=[x for x in rr if x["scope"]==scope and x["policy"]=="persistence"]
        if not actual:continue
        fig,ax=plt.subplots(figsize=(10,3))
        def line(values,field,label):
            dd=[];vv=[];prev=None
            for x in values:
                d=date.fromisoformat(x["date"])
                if prev and (d-prev).days>1:dd.append(d);vv.append(float("nan"))
                dd.append(d);vv.append(float(x[field]));prev=d
            ax.plot(dd,vv,label=label,lw=.9)
        line(actual,"actual","observed")
        for name in (("persistence","matched_local","coupled") if scope=="matched" else ("persistence","local_regime","full_regime")):
            q=[x for x in rr if x["scope"]==scope and x["policy"]==name]
            if q:line(q,"prediction",name)
        ax.set_title(key+" / "+fold,fontsize=9);ax.legend(fontsize=7,ncol=2);fig.autofmt_xdate()
        name=f"reserved_{i:03d}";save(fig,name);links[fold,key]=name
    esc=html.escape
    h=['<!doctype html><html><head><meta charset="utf-8"><title>M14 evidence</title><style>body{font:15px system-ui;max-width:1100px;margin:auto;padding:24px}table{border-collapse:collapse;width:100%}td,th{padding:6px;border-bottom:1px solid #ddd;text-align:left}img{max-width:100%}</style></head><body>',
    '<h1>M14: temporal generalization and regime-aware experts</h1><p>Rolling development folds are not independent confirmation. Reserved evaluation uses frozen models; sensor continuity and as-issued availability unverified. No causal or operational claims.</p>',
    '<p><a href="metrics.csv">Metrics</a> | <a href="paired_comparisons.csv">Paired intervals</a> | <a href="feature_weights.csv">Predictors</a> | <a href="mixture_weights.csv">Gates</a> | <a href="target_status.csv">Readiness</a> | <a href="prior_evidence_registry.csv">Prior evidence</a></p>']
    for name in ("rolling_skill","reserved_skill","regime_weights"):h.append(f'<img src="visuals/{name}.svg" alt="{name}">')
    h.append('<h2>Reserved evaluation evidence</h2><table><tr><th>Target</th><th>Protocol</th><th>Days</th><th>Evidence</th><th>Hindcast</th></tr>')
    for x in evidence:
        name=links.get((x["fold"],x["target"]));link=f'<a href="visuals/{name}.svg">Figure</a>' if name else ""
        h.append("<tr>"+"".join("<td>"+esc(str(x[k]))+"</td>" for k in ("target","fold","n","evidence_class"))+"<td>"+link+"</td></tr>")
    h.append("</table></body></html>");(p/"atlas.html").write_text("\n".join(h),encoding="utf-8")
