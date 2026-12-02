"""M15.1–2: exact frozen coastal thermal recursion, origin-safe hindcasts."""
from collections import defaultdict
from datetime import date,timedelta
from pathlib import Path
import math
import json
import numpy as np
from .m13_alignment import Archive,write_csv
from .m13_coupling import predict,paired
from .m14_temporal import read_series,source,IDENT
from .regional_pipeline import Stages,save,sha,json_at

DAY=timedelta(days=1)
PROTOCOL="m15_thermal_dynamics_v1"
HORIZONS=(1,2,3,7,14)
NAMES=("Virginia Key","Vaca Key","Key West")
TARGETS=tuple("NOAA-COOPS-"+s+"|water_temperature" for s in ("8723214","8723970","8724580"))
POLICIES=("persistence","seasonal_climatology","self_recursive","local_recursive","coupled_persistence_forcing","coupled_seasonal_forcing","direct_ridge")
ORACLE="conditional_observed_forcing"
LOW,HIGH=-2.,45.  # diagnostic bounds, not hard clipping or biological thresholds
EPS=1e-10
BOOT_REPS=400
BLOCKS=(7,14,28)
MODEL_NAMES=("coupled","local_matched","self_matched")


def table(p,rows,fields=None):
    write_csv(p,rows,fields or (list(rows[0]) if rows else ["empty"]))


def load_inputs(root):
    a=Archive(root)
    sync=root/"data/m14/sync_v1"
    temporal=root/"data/m14/temporal_v1"
    sc=a.json((sync/"checkpoint.json").relative_to(root).as_posix())
    tc=a.json((temporal/"checkpoint.json").relative_to(root).as_posix())
    if sc["config"]["protocol"]!="m14_sync_v1" or tc["config"]["protocol"]!="m14_temporal_v1":
        raise ValueError("wrong source protocol")
    meta={r["key"]:r for r in a.rows("data/m13/alignment_v1/series_inventory.csv")}
    dev,db=read_series(a.rows(*source(a,sync,sc,"integration","development_daily.csv")),meta)
    evaluation,eb=read_series(a.rows(*source(a,sync,sc,"integration","reserved_marine_daily.csv")),meta,True)
    bundle=a.json(*source(a,temporal,tc,"prepare","frozen_bundle.json"))
    evidence=a.rows(*source(a,temporal,tc,"integration","reserved_evidence.csv"))
    models={k:{n:bundle["m13_frozen"]["2025_marine_met|"+k][n] for n in MODEL_NAMES} for k in TARGETS}
    closure=closure_audit(models,dev,db,evaluation,eb)
    for k in TARGETS[1:]:
        hit=[x for x in evidence if x["fold"]=="m13_frozen_2026" and x["target"]==k]
        if len(hit)!=1 or hit[0]["all_three_baselines_all_block_configs"]!="True":
            raise ValueError("prior priority evidence changed")
    replay=[x for x in a.rows(*source(a,temporal,tc,"reserved","reserved_predictions.csv"))
            if x["fold"]=="m13_frozen_2026" and x["target"] in TARGETS]
    if not replay:raise ValueError("missing M14 frozen replay")
    return models,closure,dev,evaluation,replay,a.lineage


def closure_audit(models,dev,db,ev,eb):
    state=set(models)
    if state!=set(TARGETS):raise ValueError("unexpected dynamic state")
    edges=[];forcing=set()
    for k in TARGETS:
        if dev[k].unit!="degC" or ev[k].unit!="degC":raise ValueError("temperature units")
        for name,m in models[k].items():
            if name not in MODEL_NAMES:raise ValueError("unexpected model")
            fs=m["features"]
            if len(m["weights"])!=len(fs)+1 or len(m["means"])!=len(fs) or len(m["scales"])!=len(fs):
                raise ValueError("model dimension mismatch")
            if any(not math.isfinite(float(x)) for x in [*m["weights"],*m["means"],*m["scales"],m["delta_scale"]]) or min(m["scales"])<=0 or m["delta_scale"]<=0:
                raise ValueError("invalid scaler")
            for i,(src,lag,mode) in enumerate(fs):
                if lag!=1 or mode not in ("level","change"):raise ValueError("unsupported frozen feature")
                if src not in dev or src not in ev or db[src]!="UTC" or eb[src]!="UTC":raise ValueError("unresolved state/forcing")
                if any(getattr(dev[src],f)!=getattr(ev[src],f) for f in IDENT):raise ValueError("metadata mismatch "+src)
                if src not in state:
                    if dev[src].concept not in ("air_temperature","water_level"):raise ValueError("unsupported forcing")
                    forcing.add(src)
                edges.append(dict(target=k,model=name,source=src,lag=lag,mode=mode,role="endogenous" if src in state else "exogenous",
                     standardized_weight=m["weights"][i+1],native_residual_slope=m["weights"][i+1]*m["delta_scale"]/m["scales"][i],
                     source_unit=dev[src].unit,target_unit=dev[k].unit,datum=dev[src].datum,
                     interpretation="predictive_not_causal"))
    return dict(states=list(TARGETS),forcing=sorted(forcing),edges=edges,history_days=2)


def harmonic(d):
    a=2*math.pi*(d.timetuple().tm_yday-1)/365.25
    return np.asarray([1.,math.sin(a),math.cos(a),math.sin(2*a),math.cos(2*a)])


def climatology(m,d):return float(harmonic(d)@np.asarray(m["coef"]))


def seasonal_fit(values):
    dates=sorted(d for d in values if date(2024,1,1)<=d<=date(2025,12,31))
    if len(dates)<90:raise ValueError("insufficient forcing development observations")
    X=np.asarray([harmonic(d) for d in dates]);y=np.asarray([values[d] for d in dates])
    w=np.linalg.lstsq(X,y,rcond=None)[0]
    residual={d:float(values[d]-harmonic(d)@w) for d in dates}
    pairs=[(residual[d-DAY],residual[d]) for d in dates if d-DAY in residual]
    x,y=np.asarray(pairs).T
    rho=float(np.clip(np.dot(x,y)/np.dot(x,x),0.,1.)) if np.dot(x,x)>EPS else 0.
    return dict(coef=w.tolist(),rho=rho,observations=len(dates),pairs=len(pairs),train_end=dates[-1].isoformat())


def direct_features(history,keys,origin):
    return [history[k][origin] for k in keys]+[history[k][origin]-history[k][origin-DAY] for k in keys]+harmonic(origin)[1:].tolist()


def initial(values,keys,origin):
    if any(origin not in values[k] or origin-DAY not in values[k] for k in keys):return None
    # No future observations are copied into the simulator.
    return {k:{origin-DAY:values[k][origin-DAY],origin:values[k][origin]} for k in keys}


def direct_fit(values,keys,target,h):
    # Fixed ridge alpha, no tuning against exposed 2026 values.
    rows=[]
    for origin in sorted(values[target]):
        end=origin+DAY*h
        if origin<date(2024,1,2) or end>date(2025,12,31) or end not in values[target]:continue
        hist=initial(values,keys,origin)
        if hist is None:continue
        rows.append((direct_features(hist,keys,origin),values[target][end]-values[target][origin]))
    if len(rows)<90:raise ValueError("insufficient direct model coverage")
    x=np.asarray([r[0] for r in rows]);y=np.asarray([r[1] for r in rows])
    mu=x.mean(0);sd=x.std(0);sd=np.where(sd>EPS,sd,1.)
    X=np.column_stack((np.ones(len(x)),(x-mu)/sd))
    reg=np.diag([0.]+[10.] * x.shape[1])
    w=np.linalg.solve(X.T@X+reg,X.T@y)
    return dict(means=mu.tolist(),scales=sd.tolist(),weights=w.tolist(),n=len(rows),alpha=10.,fit_through="2025-12-31")


def direct_predict(m,hist,keys,target,origin):
    z=(np.asarray(direct_features(hist,keys,origin))-m["means"])/m["scales"]
    return float(hist[target][origin]+m["weights"][0]+np.dot(m["weights"][1:],z))


def prepare(models,closure,dev):
    keys=closure["states"]+closure["forcing"]
    v={k:dev[k].values for k in keys}
    return dict(protocol=PROTOCOL,models=models,closure=closure,
        seasonal={k:seasonal_fit(v[k]) for k in keys},
        direct={k:{str(h):direct_fit(v,keys,k,h) for h in HORIZONS} for k in TARGETS},
        evaluation_role="m14_exposed_retrospective_development",
        independent_validation=False)


def forcing_value(m,initial_value,origin,d,policy):
    if policy=="persistence":return initial_value
    if policy=="seasonal":return climatology(m,d)+(initial_value-climatology(m,origin))*m["rho"]**((d-origin).days)
    raise ValueError("unknown forcing policy")


def rollout(bundle,hist,origin,horizon,model_name,forcing_policy,oracle=None):
    # Snapshot history only. Calculate all target updates from the same
    # previous day before committing any next-day values.
    closure=bundle["closure"];keys=closure["states"]+closure["forcing"]
    state={k:dict(hist[k]) for k in keys}
    if any(d>origin for v in state.values() for d in v):raise ValueError("future in origin history")
    for step in range(1,horizon+1):
        t=origin+DAY*step;prev=t-DAY;older=prev-DAY
        updates={}
        for k in closure["states"]:
            m=bundle["models"][k][model_name]
            xx=[]
            for src,lag,mode in m["features"]:
                if lag!=1:raise ValueError("unexpected lag")
                v=state[src][prev]
                xx.append(v if mode=="level" else v-state[src][older])
            updates[k]=predict(m,state[k][prev],xx)
        for k in closure["forcing"]:
            if forcing_policy=="observed":
                if oracle is None:raise ValueError("missing conditional input")
                # At final step no future forcing value is needed for targets.
                if step==horizon:continue
                if t not in oracle[k]:return None
                updates[k]=oracle[k][t]
            else:updates[k]=forcing_value(bundle["seasonal"][k],state[k][origin],origin,t,forcing_policy)
        if not all(math.isfinite(x) for x in updates.values()):raise ValueError("nonfinite recursion")
        for k,x in updates.items():state[k][t]=x
    return state


def evaluate(bundle,ev):
    keys=bundle["closure"]["states"]+bundle["closure"]["forcing"]
    values={k:ev[k].values for k in keys}
    predictions=[];forcing_rows=[];origins=[]
    start=date(2026,1,2);last=date(2026,10,30)
    for i in range((last-start).days+1):
        origin=start+DAY*i
        hist=initial(values,keys,origin)
        if hist is None:
            origins.append(dict(origin=origin.isoformat(),status="missing_initial_history",max_horizon=0));continue
        hmax=min(max(HORIZONS),(date(2026,10,31)-origin).days)
        origins.append(dict(origin=origin.isoformat(),status="initialized",max_horizon=hmax))
        runs={
          "self_recursive":rollout(bundle,hist,origin,hmax,"self_matched","seasonal"),
          "local_recursive":rollout(bundle,hist,origin,hmax,"local_matched","seasonal"),
          "coupled_persistence_forcing":rollout(bundle,hist,origin,hmax,"coupled","persistence"),
          "coupled_seasonal_forcing":rollout(bundle,hist,origin,hmax,"coupled","seasonal")}
        for h in HORIZONS:
            if h>hmax:continue
            d=origin+DAY*h
            conditional=rollout(bundle,hist,origin,h,"coupled","observed",values)
            for k in TARGETS:
                if d not in values[k]:continue
                actual=values[k][d]
                pp={"persistence":hist[k][origin],"seasonal_climatology":climatology(bundle["seasonal"][k],d),
                    "direct_ridge":direct_predict(bundle["direct"][k][str(h)],hist,keys,k,origin)}
                pp.update({policy:run[k][d] for policy,run in runs.items()})
                def append(scope,policy,v):
                    predictions.append(dict(origin=origin.isoformat(),target_date=d.isoformat(),target=k,horizon=h,
                         scope=scope,policy=policy,actual=actual,prediction=v,initial=hist[k][origin],
                         outside_diagnostic_bounds=not LOW<=v<=HIGH))
                for policy,v in pp.items():append("origin_safe",policy,v)
                if conditional is not None:
                    for policy,v in pp.items():append("conditional_matched",policy,v)
                    append("conditional_matched",ORACLE,conditional[k][d])
            for k in bundle["closure"]["forcing"]:
                if d in values[k]:
                    for policy in ("persistence","seasonal"):
                        forcing_rows.append(dict(origin=origin.isoformat(),target_date=d.isoformat(),source=k,unit=ev[k].unit,horizon=h,policy=policy,actual=values[k][d],prediction=forcing_value(bundle["seasonal"][k],hist[k][origin],origin,d,policy)))
    return predictions,forcing_rows,origins


def replay_check(rows,replay):
    """Verify exact one-step equivalence on the common stricter closure mask."""
    mapping={"coupled_seasonal_forcing":"coupled","coupled_persistence_forcing":"coupled",
             "local_recursive":"matched_local","self_recursive":"matched_self"}
    lookup={(r["target"],r["date"],r["policy"]):r for r in replay}
    if len(lookup)!=len(replay):raise ValueError("duplicate M14 replay")
    groups=defaultdict(list)
    for r in rows:
        if r["scope"]!="origin_safe" or r["horizon"]!=1 or r["policy"] not in mapping:continue
        old=lookup.get((r["target"],r["target_date"],mapping[r["policy"]]))
        if old is None:raise ValueError("M15 closure origin absent from M14 matched replay")
        if abs(float(old["actual"])-r["actual"])>1e-9:raise ValueError("M14 target drift")
        diff=abs(float(old["prediction"])-r["prediction"])
        if diff>1e-9:raise ValueError("frozen one-step replay drift")
        groups[r["target"],r["policy"]].append(diff)
    if len(groups)!=len(TARGETS)*len(mapping):raise ValueError("incomplete frozen replay coverage")
    return [dict(target=k,policy=p,n=len(v),max_abs_prediction_difference=max(v))
            for (k,p),v in sorted(groups.items())]


def stability(bundle,ev,origins):
    # Finite-difference Jacobian of the six-dimensional augmented state:
    # [three current temperatures, three previous temperatures]. Fixed forcing.
    keys=bundle["closure"]["states"]+bundle["closure"]["forcing"]
    values={k:ev[k].values for k in keys}
    out=[];stress=[]
    eligible=[date.fromisoformat(x["origin"]) for x in origins if x["status"]=="initialized"]
    first={}
    for o in eligible:first.setdefault(o.month,o)
    for o in eligible:
        hist=initial(values,keys,o)
        def step(z):
            hh={k:dict(v) for k,v in hist.items()}
            for i,k in enumerate(TARGETS):hh[k][o]=z[i];hh[k][o-DAY]=z[i+3]
            a=rollout(bundle,hh,o,1,"coupled","persistence")
            return np.asarray([a[k][o+DAY] for k in TARGETS]+list(z[:3]))
        z=np.asarray([hist[k][o] for k in TARGETS]+[hist[k][o-DAY] for k in TARGETS])
        eye=np.eye(6)*1e-4
        J=np.column_stack([(step(z+v)-step(z-v))/(2e-4) for v in eye])
        radius=float(max(abs(np.linalg.eigvals(J))))
        out.append(dict(origin=o.isoformat(),spectral_radius=radius,local_radius_above_one=radius>1+1e-6,
                        interpretation="local_linearization_not_global_stability"))
    for o in first.values():
        hist=initial(values,keys,o)
        for policy in ("persistence","seasonal"):
            run=rollout(bundle,hist,o,90,"coupled",policy)
            for k in TARGETS:
                arr=[run[k][o+DAY*i] for i in range(91)]
                stress.append(dict(origin=o.isoformat(),target=k,forcing=policy,horizon=90,min_temperature=min(arr),
                     max_temperature=max(arr),max_abs_daily_change=max(abs(np.diff(arr))),
                     outside_diagnostic_bounds=any(not LOW<=v<=HIGH for v in arr),
                     final_temperature=arr[-1],interpretation="unvalidated_stress_trajectory"))
    return out,stress


def scores(rows,key_fields):
    groups=defaultdict(list)
    for r in rows:groups[tuple(r[k] for k in key_fields)].append(r)
    out=[]
    for k,rr in sorted(groups.items()):
        err=np.asarray([float(r["prediction"])-float(r["actual"]) for r in rr])
        x=dict(zip(key_fields,k))
        x.update(n=len(rr),mae=float(np.mean(abs(err))),rmse=float(np.sqrt(np.mean(err**2))),bias=float(err.mean()))
        if "initial" in rr[0]:
            baseline=float(np.mean([abs(float(r["initial"])-float(r["actual"])) for r in rr]))
            x.update(skill_vs_persistence=1-x["mae"]/baseline if baseline>EPS else "",outside_bounds=sum(r["outside_diagnostic_bounds"] in (True,"True") for r in rr))
        out.append(x)
    return out


def centered_blocks(ds,dd,block,seed):
    # Centered block multiplier bootstrap, contiguous nonoverlapping
    # calendar runs. Every observation contributes once per draw.
    if len(ds)!=len(dd) or not ds or ds!=sorted(set(ds)):raise ValueError("invalid block input")
    chunks=[];current=[]
    for i,d in enumerate(ds):
        if current and (d-ds[current[-1]]!=DAY or len(current)==block):chunks.append(current);current=[]
        current.append(i)
    if current:chunks.append(current)
    v=np.asarray(dd,float);mean=float(v.mean());sums=np.asarray([sum(v[ix]-mean) for ix in chunks])
    rng=np.random.default_rng(seed)
    draws=mean+(rng.choice((-1.,1.),size=(BOOT_REPS,len(chunks)))@sums)/len(v)
    lo,hi=np.quantile(draws,[.025,.975])
    return dict(block_days=block,n=len(v),block_count=len(chunks),max_actual_block=max(map(len,chunks)),mean_delta=mean,ci_low=float(lo),ci_high=float(hi),bootstrap_reps=BOOT_REPS,adequate_blocks=len(chunks)>=8)


def comparisons(rows):
    groups=defaultdict(dict)
    for r in rows:
        k=(r["scope"],r["target"],r["horizon"],r["policy"])
        if r["origin"] in groups[k]:raise ValueError("duplicate forecast")
        groups[k][r["origin"]]=r
    result=[]
    for i,((scope,target,h,policy),aa) in enumerate(sorted(groups.items())):
        refs=("persistence","local_recursive","direct_ridge") if policy.startswith("coupled_") or policy==ORACLE else ("persistence",)
        if policy==ORACLE:refs=refs+("coupled_seasonal_forcing","coupled_persistence_forcing")
        elif policy=="coupled_seasonal_forcing":refs=refs+("coupled_persistence_forcing",)
        if policy=="persistence":continue
        for ref in refs:
            bb=groups[(scope,target,h,ref)]
            if set(aa)!=set(bb):raise ValueError("unmatched forecast origins")
            ds=sorted(aa)
            if len(ds)<30:continue
            if any(aa[d]["actual"]!=bb[d]["actual"] for d in ds):raise ValueError("actual mismatch")
            dd=[abs(aa[d]["prediction"]-aa[d]["actual"])-abs(bb[d]["prediction"]-bb[d]["actual"]) for d in ds]
            dates=[date.fromisoformat(d) for d in ds]
            prefix=dict(scope=scope,target=target,horizon=h,policy=policy,reference=ref)
            for b in BLOCKS:
                result.append(dict(**prefix,method="centered_block_multiplier",block_at_least_horizon=b>=h,**centered_blocks(dates,dd,b,15000+i+b)))
            for row in paired(dates,dd,15000+i):
                row["block_count"]="";row["adequate_blocks"]=""
                result.append(dict(**prefix,method="legacy_moving_block",block_at_least_horizon=row["block_days"]>=h,**{k:v for k,v in row.items() if k!="interval_contains_point"}))
    return result


def run(root,out,resume=False):
    root,out=Path(root).resolve(),Path(out).resolve()
    if out.parent!=root/"data/m15":raise ValueError("use a distinct data/m15 run directory")
    models,closure,dev,ev,replay,lineage=load_inputs(root)
    config=dict(protocol=PROTOCOL,lineage={k:v["sha256"] for k,v in lineage.items()},horizons=list(HORIZONS),evaluation_role="m14_exposed_retrospective_development")
    stages=Stages(out,config,resume)
    def fit_stage(p):
        p.mkdir(parents=True);b=prepare(models,closure,dev)
        save(p/"dynamic_bundle.json",b);table(p/"closure_edges.csv",closure["edges"])
        table(p/"state_inventory.csv",[dict(key=k,role="endogenous" if k in TARGETS else "exogenous",unit=dev[k].unit,datum=dev[k].datum,region=dev[k].region,latitude=dev[k].latitude,longitude=dev[k].longitude,
              development_days=sum(date(2024,1,1)<=d<=date(2025,12,31) for d in dev[k].values),evaluation_days=len(ev[k].values)) for k in closure["states"]+closure["forcing"]])
    prep=stages.run("closure",fit_stage)
    b=json_at(prep/"dynamic_bundle.json")
    def eval_stage(p):
        p.mkdir(parents=True)
        rr,ff,oo=evaluate(b,ev)
        if not rr:raise ValueError("no matched evaluation")
        checks=replay_check(rr,replay)
        ss,tt=stability(b,ev,oo)
        table(p/"one_step_replay_check.csv",checks)
        table(p/"predictions.csv",rr);table(p/"forcing_predictions.csv",ff);table(p/"origins.csv",oo)
        table(p/"metrics.csv",scores(rr,("scope","target","horizon","policy")))
        table(p/"forcing_metrics.csv",scores(ff,("source","unit","horizon","policy")))
        table(p/"paired_intervals.csv",comparisons(rr))
        table(p/"jacobian_stability.csv",ss);table(p/"stress_tests.csv",tt)
        save(p/"manifest.json",dict(protocol=PROTOCOL,forecast_rows=len(rr),forcing_rows=len(ff),eligible_origins=sum(x["status"]=="initialized" for x in oo),replay_check_rows=len(checks),stress_rows=len(tt),states=len(TARGETS),forcing_series=len(closure["forcing"]),frozen_bundle_sha256=sha(prep/"dynamic_bundle.json"),independent_validation=False,network_requests=0,monte_carlo_trajectories=0,causal_or_operational_claim=False))
    e=stages.run("deterministic",eval_stage,dependencies=("closure",))
    def visuals_stage(p):
        from .m15_visuals import render
        p.mkdir(parents=True);render(p,prep,e,b,ev)
    v=stages.run("visuals",visuals_stage,dependencies=("closure","deterministic"))
    m=json_at(e/"manifest.json");m["figure_files"]=len(list((v/"figures").glob("*")))
    (out/"INDEX.md").write_text("# M15 deterministic coastal thermal dynamics\n\n"+"\n".join(f"- {k}: {x}" for k,x in m.items())+"\n\n[Visual atlas]("+v.relative_to(out).as_posix()+"/atlas.html) · [Metrics]("+e.relative_to(out).as_posix()+"/metrics.csv)\n\n2026 is exposed retrospective development, not independent validation.\n",encoding="utf-8")
    return m
