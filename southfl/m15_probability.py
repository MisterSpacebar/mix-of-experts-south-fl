"""M15.3–6: joint innovation simulation, empirical comparators and thermal states."""
from collections import defaultdict
from datetime import date
from pathlib import Path
import math,json
import numpy as np
from .m13_alignment import Archive
from .m13_coupling import predict
from .m14_temporal import source
from .regional_pipeline import Stages,save,sha,json_at
from .m15_dynamics import (DAY,TARGETS,HORIZONS,LOW,HIGH,table,load_inputs,initial,
    rollout,climatology,direct_predict,forcing_value,centered_blocks)

PROTOCOL="m15_probability_v1"
DRAWS=400
BLOCK=7
START=date(2024,1,1)
END=date(2025,12,31)
STATES=("stable","warming","elevated_anomaly","cooling")
METHODS=("coupled_joint","local_joint","direct_empirical","climatology_empirical","persistence_empirical")
SCENARIOS={"baseline":(0.,0.),"air_plus_2C":(2.,0.),"level_plus_0_2m":(0.,.2),"combined":(2.,.2)}
EPS=1e-10

def keys_for(b):return b["closure"]["states"]+b["closure"]["forcing"]

def model_features(m,prev,older,index):
    return np.column_stack([prev[:,index[k]] if mode=="level" else prev[:,index[k]]-older[:,index[k]]
        for k,lag,mode in m["features"]])

def batched_predict(m,prev,x):
    z=(x-np.asarray(m["means"]))/np.asarray(m["scales"])
    delta=m["weights"][0]+z@np.asarray(m["weights"][1:])
    if m["bounded"]:delta=np.clip(delta,-3.,3.)
    return prev+delta*m["delta_scale"]

def historical_library(b,values):
    """Paired conditional one-step residuals and forcing AR innovations.
    Entire 2024–25 library is pre-2026 but partly in-sample; not OOS calibration.
    """
    keys=keys_for(b);rows=[]
    for t in sorted(values[keys[0]]):
        if not START+2*DAY<=t<=END:continue
        o=t-DAY
        hist=initial(values,keys,o)
        if hist is None or any(t not in values[k] for k in keys):continue
        cc=rollout(b,hist,o,1,"coupled","seasonal")
        ll=rollout(b,hist,o,1,"local_matched","seasonal")
        residuals=[values[k][t]-cc[k][t] for k in TARGETS]
        local=[values[k][t]-ll[k][t] for k in TARGETS]
        forcing=[values[k][t]-forcing_value(b["seasonal"][k],values[k][o],o,t,"seasonal") for k in b["closure"]["forcing"]]
        rows.append((t,residuals+local+forcing))
    if len(rows)<90:raise ValueError("insufficient joint innovation library")
    return rows

def sample_blocks(rows,horizon,n,rng,block=BLOCK):
    """Full contiguous blocks only; no bridging gaps inside a sampled block.
    Independent block joins are intentional; report eligible starts.
    """
    if not rows or block<1 or horizon<1 or n<1:raise ValueError("invalid block request")
    ds=[r[0] for r in rows];a=np.asarray([r[1] for r in rows],float)
    if ds!=sorted(set(ds)) or not np.isfinite(a).all():raise ValueError("invalid library")
    starts=[i for i in range(len(ds)-block+1) if ds[i+block-1]-ds[i]==DAY*(block-1)]
    if not starts:raise ValueError("no full contiguous residual block")
    chunks=(horizon+block-1)//block
    ix=rng.choice(starts,size=(n,chunks))[:,:,None]+np.arange(block)
    return a[ix.reshape(n,-1)[:,:horizon]],len(starts)

def simulate(b,hist,o,noise,model="coupled",scenario=(0.,0.)):
    keys=keys_for(b);index={k:i for i,k in enumerate(keys)}
    n,h,d=noise.shape
    if d!=6+len(b["closure"]["forcing"]):raise ValueError("innovation shape")
    if any(x>o for v in hist.values() for x in v):raise ValueError("future in history")
    prev=np.tile([hist[k][o] for k in keys],(n,1))
    older=np.tile([hist[k][o-DAY] for k in keys],(n,1))
    out=np.empty((n,h+1,len(keys)));out[:,0]=prev
    offset=0 if model=="coupled" else 3
    name="coupled" if model=="coupled" else "local_matched"
    # Maintain a separate unperturbed forcing path; scenario is a level
    # perturbation, not a daily cumulative addition.
    forcing_base=prev[:,3:].copy()
    for step in range(1,h+1):
        t=o+DAY*step;next_=np.empty_like(prev)
        for i,k in enumerate(TARGETS):
            m=b["models"][k][name]
            next_[:,i]=batched_predict(m,prev[:,i],model_features(m,prev,older,index))+noise[:,step-1,offset+i]
        for j,k in enumerate(b["closure"]["forcing"]):
            s=b["seasonal"][k]
            forcing_base[:,j]=climatology(s,t)+s["rho"]*(forcing_base[:,j]-climatology(s,t-DAY))+noise[:,step-1,6+j]
            amount=scenario[0] if k.endswith("|air_temperature") else scenario[1]
            next_[:,3+j]=forcing_base[:,j]+amount*min(step/3.,1.)
        if not np.isfinite(next_).all():raise ValueError("nonfinite simulation")
        out[:,step]=next_;older,prev=prev,next_
    return out

def endpoint_library(b,values):
    keys=keys_for(b);result={}
    for h in HORIZONS:
        rows=[]
        for o in sorted(values[TARGETS[0]]):
            t=o+DAY*h
            if o<START+DAY or t>END:continue
            hist=initial(values,keys,o)
            if hist is None or any(t not in values[k] for k in TARGETS):continue
            rr=[]
            for method in ("direct_empirical","climatology_empirical","persistence_empirical"):
                for k in TARGETS:
                    p=endpoint(b,hist,keys,k,o,h,method)
                    rr.append(values[k][t]-p)
            rows.append((o,rr))
        if len(rows)<90:raise ValueError("insufficient endpoint residuals")
        result[h]=rows
    return result

def endpoint(b,hist,keys,k,o,h,method):
    if method=="direct_empirical":return direct_predict(b["direct"][k][str(h)],hist,keys,k,o)
    if method=="climatology_empirical":return climatology(b["seasonal"][k],o+DAY*h)
    if method=="persistence_empirical":return hist[k][o]
    raise ValueError("unknown endpoint policy")

def empirical_draws(b,hist,o,h,library,rng,n=DRAWS):
    # Joint across stations at a given horizon. Not coherent trajectories
    # across different horizons; do not use for Markov or scenarios.
    keys=keys_for(b);a=np.asarray([r[1] for r in library[h]])
    noise=a[rng.integers(len(a),size=n)]
    ans={}
    for j,m in enumerate(METHODS[2:]):
        centers=[endpoint(b,hist,keys,k,o,h,m) for k in TARGETS]
        ans[m]=np.asarray(centers)+noise[:,3*j:3*j+3]
    return ans

def crps(samples,y):
    a=np.sort(np.asarray(samples,float));n=len(a)
    return float(np.mean(abs(a-y))-np.dot(2*np.arange(n)-n+1,a)/(n*n))

def summarize(x,y):
    q=np.quantile(x,[.025,.1,.25,.5,.75,.9,.975])
    return dict(mean=float(np.mean(x)),q025=float(q[0]),q10=float(q[1]),q25=float(q[2]),
        median=float(q[3]),q75=float(q[4]),q90=float(q[5]),q975=float(q[6]),
        crps=crps(x,y),outside_bound_fraction=float(np.mean((x<LOW)|(x>HIGH))),
        pit_midrank=float((np.sum(x<y)+.5*np.sum(x==y))/len(x)))

def classify(temp,previous,mu,threshold):
    # Exclusive states; elevated anomaly takes precedence. Not biological stress.
    temp=np.asarray(temp);change=temp-previous
    return np.where(temp-mu>threshold["anomaly"],2,
        np.where(change>threshold["change"],1,np.where(change<-threshold["change"],3,0)))

def state_library(b,values):
    thresholds={};matrices={};state_rows=[];runs=[]
    for k in TARGETS:
        v=values[k];ds=sorted(d for d in v if START<=d<=END)
        anomalies=[v[d]-climatology(b["seasonal"][k],d) for d in ds]
        changes=[abs(v[d]-v[d-DAY]) for d in ds if d-DAY in v and d-DAY>=START]
        th=dict(anomaly=float(np.quantile(anomalies,.75)),change=float(np.quantile(changes,.75)))
        thresholds[k]=th
        labels={d:int(classify(v[d],v[d-DAY],climatology(b["seasonal"][k],d),th))
                for d in ds if d-DAY in v and d-DAY>=START}
        counts=np.zeros((4,4),int)
        for d,l in labels.items():
            if d-DAY in labels:counts[labels[d-DAY],l]+=1
            state_rows.append(dict(target=k,date=d.isoformat(),state=STATES[l]))
        p=(counts+1)/(counts+1).sum(axis=1,keepdims=True)
        matrices[k]=dict(counts=counts.tolist(),probability=p.tolist())
        run=[]
        def flush(run,right_censored):
            if run:
                first,last=run[0],run[-1];left=first-DAY not in labels
                runs.append(dict(target=k,state=STATES[labels[first]],start=first.isoformat(),end=last.isoformat(),
                       duration_days=len(run),left_censored=left,right_censored=right_censored))
        for d,l in labels.items():
            if run and (d-run[-1]!=DAY or l!=labels[run[-1]]):
                flush(run,d-run[-1]!=DAY);run=[]
            run.append(d)
        flush(run,True)
    return thresholds,matrices,state_rows,runs

def state_probs(b,paths,k,i,o,h,th):
    x=classify(paths[:,h,i],paths[:,h-1,i],climatology(b["seasonal"][k],o+DAY*h),th)
    return np.bincount(x,minlength=4)/len(x)

def evaluate(b,ev,origins,library,endpoints,thresholds,matrices,draws=DRAWS):
    keys=keys_for(b);v={k:ev[k].values for k in keys}
    rows=[];states=[];paths_rows=[];scenario_rows=[];scenario_samples=[];months=set()
    for j,origin in enumerate(origins):
        if origin["status"]!="initialized":continue
        o=date.fromisoformat(origin["origin"]);hmax=int(origin["max_horizon"])
        hist=initial(v,keys,o)
        if hist is None:raise ValueError("origin ledger drift")
        rng=np.random.default_rng(150300+j)
        noise,_=sample_blocks(library,hmax,draws,rng)
        cc=simulate(b,hist,o,noise);ll=simulate(b,hist,o,noise,"local")
        for h in HORIZONS:
            if h>hmax:continue
            t=o+DAY*h
            ans={"coupled_joint":cc[:,h,:3],"local_joint":ll[:,h,:3],
                **empirical_draws(b,hist,o,h,endpoints,rng,draws)}
            for i,k in enumerate(TARGETS):
                if t not in v[k]:continue
                y=v[k][t]
                for m,x in ans.items():
                    rows.append(dict(origin=o.isoformat(),target_date=t.isoformat(),target=k,horizon=h,policy=m,
                        actual=y,draws=draws,**summarize(x[:,i],y)))
                if t-DAY not in v[k]:continue
                th=thresholds[k]
                actual=int(classify(y,v[k][t-DAY],climatology(b["seasonal"][k],t),th))
                initial_state=int(classify(v[k][o],v[k][o-DAY],climatology(b["seasonal"][k],o),th))
                transition=np.linalg.matrix_power(np.asarray(matrices[k]["probability"]),h)[initial_state]
                naive=np.eye(4)[initial_state]
                for policy,prob in (("coupled_joint",state_probs(b,cc,k,i,o,h,th)),("local_joint",state_probs(b,ll,k,i,o,h,th)),("markov",transition),("state_persistence",naive)):
                    states.append(dict(origin=o.isoformat(),target_date=t.isoformat(),target=k,horizon=h,policy=policy,
                        actual_state=STATES[actual],initial_state=STATES[initial_state],
                        **{"p_"+s:float(prob[z]) for z,s in enumerate(STATES)},
                        brier=float(np.sum((prob-np.eye(4)[actual])**2)),
                        log_loss=float(-np.log(max(1e-12,prob[actual]))),correct=int(np.argmax(prob)==actual)))
        # Fixed first full-horizon origin of each month for scenarios and fan plots.
        if hmax>=14 and o.month not in months:
            months.add(o.month)
            for step in range(15):
                for i,k in enumerate(TARGETS):
                    for m,paths in (("coupled_joint",cc),("local_joint",ll)):
                        x=paths[:,step,i];q=np.quantile(x,[.025,.1,.5,.9,.975])
                        paths_rows.append(dict(origin=o.isoformat(),target=k,day=step,policy=m,
                            actual=v[k].get(o+DAY*step,""),q025=q[0],q10=q[1],median=q[2],q90=q[3],q975=q[4]))
                    for draw in range(min(30,draws)):
                        scenario_samples.append(dict(origin=o.isoformat(),target=k,day=step,draw=draw,temperature=cc[draw,step,i]))
            for name,perturb in SCENARIOS.items():
                ss=cc if name=="baseline" else simulate(b,hist,o,noise,scenario=perturb)
                for i,k in enumerate(TARGETS):
                    for step in range(15):
                        x=ss[:,step,i];delta=x-cc[:,step,i];q=np.quantile(x,[.1,.5,.9]);dq=np.quantile(delta,[.1,.5,.9])
                        scenario_rows.append(dict(origin=o.isoformat(),target=k,day=step,scenario=name,
                            air_offset_C=perturb[0],level_offset_m=perturb[1],q10=q[0],median=q[1],q90=q[2],
                            paired_delta_q10=dq[0],paired_delta_median=dq[1],paired_delta_q90=dq[2],
                            outside_bound_fraction=float(np.mean((x<LOW)|(x>HIGH))),
                            interpretation="conditional_sensitivity_not_causal"))
    return rows,states,paths_rows,scenario_rows,scenario_samples

def probability_metrics(rows):
    groups=defaultdict(list);seen=set()
    for r in rows:
        key=(r["target"],r["horizon"],r["origin"],r["policy"])
        if key in seen:raise ValueError("duplicate probabilistic prediction")
        seen.add(key);groups[(r["target"],r["horizon"],r["policy"])].append(r)
    out=[]
    for (k,h,m),rr in sorted(groups.items()):
        other=groups[k,h,METHODS[0]]
        if {(x["origin"],x["actual"]) for x in rr}!={(x["origin"],x["actual"]) for x in other}:raise ValueError("unmatched probability rows")
        mean=lambda x:float(np.mean(x))
        result=dict(target=k,horizon=h,policy=m,n=len(rr),crps=mean([x["crps"] for x in rr]),
            median_mae=mean([abs(x["median"]-x["actual"]) for x in rr]),mean_bias=mean([x["mean"]-x["actual"] for x in rr]),
            mean_outside_bound_fraction=mean([x["outside_bound_fraction"] for x in rr]))
        for level,lo,hi in ((50,"q25","q75"),(80,"q10","q90"),(95,"q025","q975")):
            result["coverage_"+str(level)]=mean([x[lo]<=x["actual"]<=x[hi] for x in rr])
            result["width_"+str(level)]=mean([x[hi]-x[lo] for x in rr])
        out.append(result)
    return out

def paired_scores(rows,field,baseline,policies):
    by=defaultdict(dict)
    for r in rows:
        key=(r["target"],r["horizon"],r["policy"])
        if r["origin"] in by[key]:raise ValueError("duplicate score origin")
        by[key][r["origin"]]=r
    result=[]
    for i,((k,h,m),aa) in enumerate(sorted(by.items())):
        if m not in policies or m==baseline:continue
        bb=by[k,h,baseline]
        if set(aa)!=set(bb):raise ValueError("unmatched paired scores")
        ds=sorted(aa)
        if len(ds)<30:continue
        diff=[aa[o][field]-bb[o][field] for o in ds]
        for block in (7,14,28):
            result.append(dict(target=k,horizon=h,policy=m,reference=baseline,score=field,
                block_at_least_horizon=block>=h,**centered_blocks([date.fromisoformat(o) for o in ds],diff,block,15300+i+block)))
    return result

def state_metrics(rows):
    groups=defaultdict(list)
    for r in rows:groups[r["target"],r["horizon"],r["policy"]].append(r)
    out=[]
    for (k,h,m),rr in sorted(groups.items()):
        if {x["origin"] for x in rr}!={x["origin"] for x in groups[k,h,"markov"]}:raise ValueError("unmatched state evaluation")
        out.append(dict(target=k,horizon=h,policy=m,n=len(rr),brier=float(np.mean([x["brier"] for x in rr])),
            log_loss=float(np.mean([x["log_loss"] for x in rr])),accuracy=float(np.mean([x["correct"] for x in rr]))))
    return out

def run(root,out,resume=False):
    root,out=Path(root).resolve(),Path(out).resolve()
    if out.parent!=root/"data/m15" or out.name=="thermal_v1":raise ValueError("choose new M15 output")
    a=Archive(root);prior=root/"data/m15/thermal_v1"
    cp=a.json((prior/"checkpoint.json").relative_to(root).as_posix())
    if cp["config"]["protocol"]!="m15_thermal_dynamics_v1":raise ValueError("wrong deterministic protocol")
    b=a.json(*source(a,prior,cp,"closure","dynamic_bundle.json"))
    origins=a.rows(*source(a,prior,cp,"deterministic","origins.csv"))
    deterministic=a.rows(*source(a,prior,cp,"deterministic","metrics.csv"))
    m=a.json(*source(a,prior,cp,"deterministic","manifest.json"))
    if m["frozen_bundle_sha256"]!=cp["stages"]["closure"]["files"]["dynamic_bundle.json"]:raise ValueError("bundle lineage")
    models,closure,dev,ev,replay,lineage=load_inputs(root)
    if models!=b["models"] or closure!=b["closure"]:raise ValueError("dynamic source drift")
    config=dict(protocol=PROTOCOL,draws=DRAWS,block=BLOCK,prior_checkpoint=sha(prior/"checkpoint.json"),
                lineage={k:v["sha256"] for k,v in {**a.lineage,**lineage}.items()},independent_validation=False)
    stages=Stages(out,config,resume)
    def prepare(p):
        p.mkdir(parents=True);v={k:dev[k].values for k in keys_for(b)}
        lib=historical_library(b,v);end=endpoint_library(b,v)
        th,mat,sr,runs=state_library(b,v)
        _,n=sample_blocks(lib,14,1,np.random.default_rng(0))
        save(p/"probability_bundle.json",dict(innovations=[(d.isoformat(),x) for d,x in lib],
            endpoints={str(h):[(d.isoformat(),x) for d,x in rr] for h,rr in end.items()},thresholds=th,matrices=mat,
            innovation_days=len(lib),eligible_block_starts=n,calibration="2024-25_partly_in_sample",independent_validation=False))
        columns=["coupled:"+k for k in TARGETS]+["local:"+k for k in TARGETS]+["forcing:"+k for k in b["closure"]["forcing"]]
        table(p/"joint_innovations.csv",[dict(date=d.isoformat(),**dict(zip(columns,x))) for d,x in lib])
        table(p/"state_history.csv",sr);table(p/"residence_times.csv",runs)
        table(p/"transition_matrix.csv",[dict(target=k,from_state=STATES[i],to_state=STATES[j],count=mat[k]["counts"][i][j],probability=mat[k]["probability"][i][j]) for k in TARGETS for i in range(4) for j in range(4)])
    p=stages.run("calibration",prepare)
    def evaluate_stage(q):
        q.mkdir(parents=True);f=json_at(p/"probability_bundle.json")
        lib=[(date.fromisoformat(d),x) for d,x in f["innovations"]]
        end={int(h):[(date.fromisoformat(d),x) for d,x in rr] for h,rr in f["endpoints"].items()}
        rr,ss,paths,sc,draws=evaluate(b,ev,origins,lib,end,f["thresholds"],f["matrices"])
        mm=probability_metrics(rr);sm=state_metrics(ss)
        expected={(x["target"],int(x["horizon"])):int(x["n"]) for x in deterministic if x["scope"]=="origin_safe" and x["policy"]=="persistence"}
        actual={(x["target"],x["horizon"]):x["n"] for x in mm if x["policy"]=="coupled_joint"}
        if expected!=actual:raise ValueError("deterministic/probability coverage mismatch")
        comparisons=paired_scores(rr,"crps","coupled_joint",METHODS[1:])+paired_scores(ss,"brier","markov",("coupled_joint","local_joint","state_persistence"))
        for name,rows in (("probability_predictions",rr),("probability_metrics",mm),("state_predictions",ss),("state_metrics",sm),("paired_score_intervals",comparisons),
                          ("fan_quantiles",paths),("scenario_sensitivity",sc),("sample_paths",draws)):
            table(q/(name+".csv"),rows)
        save(q/"manifest.json",dict(protocol=PROTOCOL,forecast_distribution_rows=len(rr),state_prediction_rows=len(ss),
            scenarios=len(SCENARIOS),simulation_draws_per_origin=DRAWS,forecast_origins=sum(x["status"]=="initialized" for x in origins),
            recursive_ensemble_paths=2*DRAWS*sum(x["status"]=="initialized" for x in origins),
            scenario_rows=len(sc),paired_score_rows=len(comparisons),innovation_days=f["innovation_days"],eligible_block_starts=f["eligible_block_starts"],
            calibration_sha256=sha(p/"probability_bundle.json"),network_requests=0,independent_validation=False,causal_or_operational_claim=False))
    q=stages.run("probability",evaluate_stage,dependencies=("calibration",))
    def visuals(z):
        from .m15_probability_visuals import render
        z.mkdir(parents=True);render(z,p,q,prior,cp,b,root)
    z=stages.run("atlas",visuals,dependencies=("calibration","probability"))
    summary=json_at(q/"manifest.json")
    summary["figure_count"]=len(list((z/"figures").rglob("*.svg")))
    (out/"INDEX.md").write_text("# M15.3–6 probabilistic thermal dynamics\n\n"+"\n".join(f"- {k}: {v}" for k,v in summary.items())+
        "\n\n[Organized visual atlas]("+z.relative_to(out).as_posix()+"/atlas.html) · [Figure catalog]("+z.relative_to(out).as_posix()+"/figure_catalog.csv)\n\nRetrospective 2026 development; historical partly in-sample innovation library. No independent or operational validation.\n",encoding="utf-8")
    return summary
