"""M13.3–5: sparse, target-specific retrospective coupled residual experts.

External feature dates are strictly prior to the prediction target. No pooling
of native levels or source units; all models predict one target in native units.
"""
from __future__ import annotations
import csv
import hashlib
import io
import itertools
import json
import math
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from .m13_alignment import Archive, load_sources, write_csv

DAY = timedelta(days=1)
WINDOWS = {
    "2024_bay_reef": ("2024-01-01", "2024-07-08"),
    "2025_marine_met": ("2025-01-01", "2025-12-31"),
    "2026_usgs": ("2026-05-29", "2026-10-31"),
}
LAGS = (1, 2, 3, 7)
ALPHAS = (.1, 1., 10., 50.)
MIN_TRAIN, MIN_VAL, MIN_TEST = 35, 15, 15
BLOCKS = (3, 7, 14)
N_BOOT = 200
EPS = 1e-10
# A feature is (station-concept key, strictly positive lag, level/change).
PERSIST = "persistence"


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_alignment(root, aligned):
    """Rebuild original series, verify alignment values and source lineage."""
    a = Archive(root)
    aligned = Path(aligned).resolve()
    def rel(name):
        return (aligned / name).relative_to(a.root).as_posix()
    m = a.json(rel("manifest.json"))
    if m["protocol"] != "m13_alignment_v1" or m["models_trained"] != 0:
        raise ValueError("unexpected alignment protocol")
    series, rebuilt = load_sources(root)
    if set(rebuilt) != set(m["lineage"]):
        raise ValueError("alignment lineage path drift")
    for path, old in m["lineage"].items():
        # Verify the recorded checkout digest, allowing only newline conversion.
        a.read(path, old["sha256"])
    inventory = a.rows(rel("series_inventory.csv"))
    if len(inventory) != len(series) or {r["key"] for r in inventory} != set(series):
        raise ValueError("inventory key mismatch")
    for row in inventory:
        s = series[row["key"]]
        for field in ("site", "region", "environment", "category", "concept", "unit", "datum", "placement", "source", "path", "latitude", "longitude"):
            if row[field] != str(getattr(s, field)):
                raise ValueError(f"inventory metadata drift {s.key} {field}")
        if int(row["observed_days"]) != len(s.values):
            raise ValueError("inventory count drift")
    rows = a.rows(rel("observed_daily_long.csv"))
    seen = set()
    for row in rows:
        key, d = row["key"], date.fromisoformat(row["date"])
        if (key, d) in seen or series[key].values.get(d) != float(row["value"]):
            raise ValueError("aligned value mismatch")
        seen.add((key, d))
    if len(seen) != sum(len(s.values) for s in series.values()) or len(seen) != m["observed_values"]:
        raise ValueError("alignment value count mismatch")
    # Prior pair-specific correlations must never be used to select these models.
    for name in ("pair_overlap.csv", "lag_screen.csv"):
        a.read(rel(name))
    return series, a.lineage


def split_window(start, end):
    start, end = date.fromisoformat(start), date.fromisoformat(end)
    n = (end - start).days + 1
    return start, start + DAY * (n * 3 // 5 - 1), start + DAY * (n * 4 // 5 - 1), end


def partition(t, bounds):
    return 0 if t <= bounds[1] else 1 if t <= bounds[2] else 2


def value(series, f, t, start):
    key, lag, mode = f
    if lag < 1 or mode not in ("level", "change"):
        raise ValueError("invalid lag feature")
    d = t - DAY * lag
    v = series[key].values
    if d < start or d not in v:
        return None
    if mode == "level":
        return v[d]
    if d - DAY < start or d - DAY not in v:
        return None
    return v[d] - v[d - DAY]


def schedule(target, bounds):
    start, _, _, end = bounds
    return [t for t in sorted(target.values) if start < t <= end and t - DAY in target.values]


def rows_for(series, target, features, days, bounds):
    """Rows: date, previous target, observed target, lagged features."""
    result = [[], [], []]
    for t in days:
        xx = [value(series, f, t, bounds[0]) for f in features]
        if all(x is not None for x in xx):
            result[partition(t, bounds)].append((t, target.values[t-DAY], target.values[t], xx))
    return result


def adequate(rows):
    return len(rows[0]) >= MIN_TRAIN and len(rows[1]) >= MIN_VAL


def corr(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    if len(x) < MIN_TRAIN or np.std(x) <= EPS or np.std(y) <= EPS:
        return None
    return float(np.corrcoef(x, y)[0, 1])


def distance_km(a, b):
    try:
        p1,p2 = math.radians(float(a.latitude)),math.radians(float(b.latitude))
        dp,dl = p2-p1, math.radians(float(b.longitude)-float(a.longitude))
        z = math.sin(dp/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
        return 12742*math.asin(min(1., math.sqrt(z)))
    except (TypeError, ValueError):
        return None


def group_for(source, target):
    if source.site == target.site:
        return None
    if source.category != target.category or source.environment != target.environment:
        return "subsystem"
    if source.region != target.region and "unknown" not in (source.region, target.region):
        return "geography"
    return None


def plan_target(series, target, bounds):
    days = schedule(target, bounds)
    base = rows_for(series, target, [], days, bounds)
    plan = {"target": target.key, "bounds": [d.isoformat() for d in bounds],
            "counts": [len(x) for x in base], "local": [], "external": [],
            "status": "planned", "screen": []}
    if not adequate(base):
        plan["status"] = "insufficient_train_validation"
        return plan
    # Local state always includes previous target. Add other measured concepts
    # at the same station only if train/validation coverage survives.
    local = [(target.key, 1, "level")]
    for s in sorted(series.values(), key=lambda x:x.key):
        if s.site != target.site or s.key == target.key:
            continue
        f = (s.key, 1, "level")
        rr = rows_for(series, target, local+[f], days, bounds)
        if adequate(rr) and np.std([r[3][-1] for r in rr[0]]) > EPS:
            local.append(f)
    plan["local"] = local
    # Recompute all candidate lags using THIS window's training only. Validation
    # counts may screen coverage, but validation outcomes never rank candidates.
    candidates = []
    for s in sorted(series.values(), key=lambda x:x.key):
        group = group_for(s, target)
        if not group:
            continue
        km = distance_km(s, target)
        # Avoid very close instruments serving as apparently independent donors.
        if km is not None and km < 1:
            plan["screen"].append(dict(source=s.key, group=group, lag=0,
                                      train_pairs=0, validation_pairs=0, train_r=None,
                                      status="within_1km_excluded", distance_km=km))
            continue
        for lag in LAGS:
            f = (s.key, lag, "change")
            rr = rows_for(series,target,local+[f],days,bounds)
            r = corr([v[3][-1] for v in rr[0]], [v[2]-v[1] for v in rr[0]])
            ok = adequate(rr) and r is not None
            plan["screen"].append(dict(source=s.key, group=group,lag=lag,
                                      train_pairs=len(rr[0]),validation_pairs=len(rr[1]),
                                      train_r=r,status="screened" if ok else "insufficient_or_constant",
                                      distance_km=km))
            if ok:
                candidates.append((-abs(r), s.key, lag, group, r))
    # At most two external features per group, at most one per donor site
    # across groups. Greedy joint coverage on TRAIN/VAL only; test outcomes
    # and test availability do not influence the choice.
    selected, sites = [], set()
    for _, key, lag, group, r in sorted(candidates):
        if series[key].site in sites or sum(x["group"]==group for x in selected)>=2:
            continue
        f = (key, lag, "change")
        rr = rows_for(series,target,local+[x["feature"] for x in selected]+[f],days,bounds)
        if not adequate(rr):
            continue
        if np.std([v[3][-1] for v in rr[0]]) <= EPS:
            continue
        selected.append(dict(feature=f, group=group, train_r=r))
        sites.add(series[key].site)
    plan["external"] = selected
    if not selected:
        plan["status"] = "local_only_no_external"
    return plan


def fit_fixed(rows, features, alpha, bounded=True):
    x = np.asarray([r[3] for r in rows], dtype=float)
    delta = np.asarray([r[2]-r[1] for r in rows], dtype=float)
    mu, sd = x.mean(axis=0), x.std(axis=0)
    sd = np.where(sd > EPS, sd, 1.)
    ds = float(np.sqrt(np.mean(delta**2)))
    if ds <= EPS:
        ds = 1.
    z = (x-mu)/sd
    X = np.column_stack((np.ones(len(x)),z))
    reg = np.diag([0.]+[alpha]*len(features))
    w = np.linalg.solve(X.T@X+reg,X.T@(delta/ds))
    if bounded:
        w[1:] = np.clip(w[1:],-1.,1.)
    return dict(features=[list(f) for f in features], means=mu.tolist(),
                scales=sd.tolist(),delta_scale=ds,weights=w.tolist(),
                alpha=alpha,bounded=bounded,train_pairs=len(rows),
                train_end=max(r[0] for r in rows).isoformat())


def predict(model, prev, xx):
    z=(np.asarray(xx)-model["means"])/model["scales"]
    w=model["weights"]
    d=float(w[0]+np.dot(w[1:],z))
    if model["bounded"]:
        d=max(-3.,min(3.,d))
    return float(prev+d*model["delta_scale"])


def fit(rows, features, bounded=True):
    if not adequate(rows):
        raise ValueError("insufficient train/validation")
    if max(r[0] for r in rows[0]) >= min(r[0] for r in rows[1]):
        raise ValueError("split overlap")
    models=[]
    for alpha in ALPHAS:
        m=fit_fixed(rows[0],features,alpha,bounded)
        m["validation_mae"]=float(np.mean([abs(predict(m,r[1],r[3])-r[2]) for r in rows[1]]))
        m["validation_end"]=max(r[0] for r in rows[1]).isoformat()
        m["validation_pairs"]=len(rows[1])
        models.append(m)
    return min(models,key=lambda m:(m["validation_mae"],m["alpha"]))


def project(rows, all_features, features):
    idx=[all_features.index(f) for f in features]
    return [[(d,p,y,[xx[i] for i in idx]) for d,p,y,xx in part] for part in rows]


def predict_on(model, series, target, t, start):
    xx=[value(series,f,t,start) for f in model["features"]]
    if any(x is None for x in xx):
        return None
    return predict(model,target.values[t-DAY],xx)


def simplex(n, total=4):
    if n==1:
        yield (total,)
    else:
        for i in range(total+1):
            for rest in simplex(n-1,total-i):
                yield (i,)+rest


def choose_gate(predictions, actual, names):
    # Name order is persistence, local, geography, subsystem, coupled.
    # Exact ties prefer the simpler earlier policy.
    y=np.asarray(actual,float)
    X=np.asarray([[p[k] for k in names] for p in predictions],float)
    def loss(w):
        return float(np.mean(np.abs(X@np.asarray(w)/4-y)))
    best=min(simplex(len(names)),key=lambda w:(loss(w),tuple(-v for v in w)))
    return dict(zip(names,[v/4 for v in best]))


def policy_predictions(models, series, target, t, start):
    prev=target.values[t-DAY]
    local=predict_on(models["local_full"],series,target,t,start)
    self_ar=predict_on(models["self_full"],series,target,t,start)
    local_available=local is not None
    local=prev if local is None else local
    ans={PERSIST:prev,"self_full":prev if self_ar is None else self_ar,"local_full":local}
    available={"local_full":local_available,"self_full":self_ar is not None}
    for name in ("geography","subsystem","coupled"):
        if name in models:
            pred=predict_on(models[name],series,target,t,start)
            available[name]=pred is not None
            ans[name]=local if pred is None else pred
    return ans,available


def block_indices(days, block, rng):
    """Moving contiguous calendar blocks; never bridge missing dates."""
    n=len(days)
    if n==0:
        raise ValueError("empty bootstrap")
    runs=[]
    run=[0]
    for i in range(1,n):
        if days[i]-days[i-1]==DAY:
            run.append(i)
        else:
            runs.append(run);run=[i]
    runs.append(run)
    candidates=[run[i:i+block] for run in runs for i in range(max(1,len(run)-block+1))]
    result=[]
    while len(result)<n:
        result.extend(candidates[int(rng.integers(len(candidates)))])
    return np.asarray(result[:n]),max(map(len,candidates))


def paired(dates, differences, seed):
    diff=np.asarray(differences,float)
    out=[]
    if len(diff)<MIN_TEST:
        return out
    for b in BLOCKS:
        rng=np.random.default_rng(seed+b)
        draws=[]; max_len=0
        for _ in range(N_BOOT):
            idx,max_len=block_indices(dates,b,rng)
            draws.append(float(diff[idx].mean()))
        lo,hi=np.quantile(draws,[.025,.975])
        out.append(dict(block_days=b,max_actual_block=max_len,n=len(diff),
                        mean_delta=float(diff.mean()),ci_low=float(lo),ci_high=float(hi),
                        interval_contains_point=bool(lo<=diff.mean()<=hi),
                        bootstrap_reps=N_BOOT))
    return out


def evaluate_target(series, target, plan, seed):
    bounds=tuple(date.fromisoformat(x) for x in plan["bounds"])
    days=schedule(target,bounds)
    local=[tuple(f) for f in plan["local"]]
    external=[tuple(e["feature"]) for e in plan["external"]]
    features=local+external
    models={}; predictions=[]; comparisons=[]; stability=[]; sensitivity=[]
    if plan["status"]=="insufficient_train_validation":
        return dict(models=models,predictions=predictions,comparisons=comparisons,
                    stability=stability,sensitivity=sensitivity,gate={},
                    status="abstain_insufficient_train_validation")
    self_f=local[:1]
    models["self_full"]=fit(rows_for(series,target,self_f,days,bounds),self_f,False)
    models["local_full"]=fit(rows_for(series,target,local,days,bounds),local)
    matched=rows_for(series,target,features,days,bounds)
    if external:
        scopes={
            "self_matched":self_f, "local_matched":local,
            "external_matched":external, "coupled":features,
            "coupled_linear":features,
        }
        for g in ("geography","subsystem"):
            ff=[tuple(e["feature"]) for e in plan["external"] if e["group"]==g]
            if ff: scopes[g]=local+ff
        for name,ff in scopes.items():
            models[name]=fit(project(matched,features,ff),ff,
                             name not in ("self_matched","coupled_linear"))
        # Ablation and scope specialists are all trained on identical dates.
        train=matched[0]
        rng=np.random.default_rng(seed)
        model=models["coupled"]
        samples=[]
        for _ in range(N_BOOT):
            idx,_=block_indices([r[0] for r in train],7,rng)
            m=fit_fixed([train[i] for i in idx],features,model["alpha"])
            samples.append(m["weights"][1:])
        draws=np.asarray(samples)
        for i,f in enumerate(features):
            w=model["weights"][i+1]
            lo,hi=np.quantile(draws[:,i],[.025,.975])
            stability.append(dict(source=f[0],lag=f[1],mode=f[2],weight=w,
                                  ci_low=float(lo),ci_high=float(hi),
                                  sign_fraction=float(np.mean(np.sign(draws[:,i])==np.sign(w))),
                                  bootstrap_reps=N_BOOT,conditional_on_selected_features=True))
        # Lag sensitivity: force selected donors to lag 1, fit both on the
        # intersection with original selected lag rows, never select on test.
        alt=local+[(f[0],1,f[2]) for f in external]
        union=list(dict.fromkeys(features+alt))
        both=rows_for(series,target,union,days,bounds)
        if adequate(both):
            orig=fit(project(both,union,features),features)
            lag1=fit(project(both,union,alt),alt)
            rr1=project(both,union,features)[2];rr2=project(both,union,alt)[2]
            for r1,r2 in zip(rr1,rr2):
                d,p,y,xx=r1
                sensitivity.append(dict(date=d.isoformat(),actual=y,selected_lag=predict(orig,p,xx),
                                        forced_lag1=predict(lag1,p,r2[3]),persistence=p))
    names=[PERSIST,"local_full"]+[k for k in ("geography","subsystem","coupled") if k in models]
    val=[t for t in days if partition(t,bounds)==1]
    gate=choose_gate([policy_predictions(models,series,target,t,bounds[0])[0] for t in val],
                     [target.values[t] for t in val],names)
    match_dates={r[0] for r in matched[2]} if external else set()
    for t in days:
        if partition(t,bounds)!=2:
            continue
        p=target.values[t-DAY];y=target.values[t]
        pp,avail=policy_predictions(models,series,target,t,bounds[0])
        pp["hierarchical_blend"]=sum(gate[k]*pp[k] for k in names)
        for k,v in pp.items():
            fallback=k in avail and not avail[k]
            missing_mass=sum(gate[k2] for k2 in gate if k2 in avail and not avail[k2]) if k=="hierarchical_blend" else float(fallback)
            predictions.append(dict(date=t.isoformat(),scope="full",model=k,actual=y,previous=p,
                                    prediction=v,fallback=bool(missing_mass),fallback_weight=missing_mass,
                                    season="wet_calendar" if 5<=t.month<=10 else "dry_calendar"))
        if t in match_dates:
            for k in (PERSIST,"self_matched","local_matched","external_matched","coupled","coupled_linear","geography","subsystem"):
                if k==PERSIST: v=p
                elif k not in models: continue
                else: v=predict_on(models[k],series,target,t,bounds[0])
                if v is None: raise ValueError("matched prediction missing")
                predictions.append(dict(date=t.isoformat(),scope="matched",model=k,actual=y,previous=p,
                                        prediction=v,fallback=False,fallback_weight=0.,
                                        season="wet_calendar" if 5<=t.month<=10 else "dry_calendar"))
    if len(sensitivity)>=MIN_TEST:
        dd=[abs(s["selected_lag"]-s["actual"])-abs(s["forced_lag1"]-s["actual"]) for s in sensitivity]
        for row in paired([date.fromisoformat(s["date"]) for s in sensitivity],dd,seed):
            comparisons.append(dict(scope="lag_sensitivity_matched",model="selected_lag",reference="forced_lag1",**row))
    for scope, model, ref in (("full","hierarchical_blend","local_full"),
                              ("full","hierarchical_blend",PERSIST),
                              ("matched","coupled","local_matched"),
                              ("matched","coupled","self_matched"),
                              ("matched","coupled",PERSIST),
                              ("matched","coupled","coupled_linear"),
                              ("matched","coupled","external_matched"),
                              ("matched","geography","local_matched"),
                              ("matched","subsystem","local_matched")):
        a={p["date"]:p for p in predictions if p["scope"]==scope and p["model"]==model}
        b={p["date"]:p for p in predictions if p["scope"]==scope and p["model"]==ref}
        if not a or not b: continue
        if set(a)!=set(b): raise ValueError("comparison date mismatch")
        dates=sorted(a)
        dd=[abs(a[d]["prediction"]-a[d]["actual"])-abs(b[d]["prediction"]-b[d]["actual"]) for d in dates]
        for row in paired([date.fromisoformat(d) for d in dates],dd,seed):
            comparisons.append(dict(scope=scope,model=model,reference=ref,**row))
    return dict(models=models,predictions=predictions,comparisons=comparisons,
                stability=stability,sensitivity=sensitivity,gate=gate,
                status="evaluated_coupled" if external and len(match_dates)>=MIN_TEST
                else "coupled_insufficient_test" if external else "local_only")


def metrics(predictions):
    groups={}
    for p in predictions:
        for regime in ("all",p["season"]):
            key=(p["window"],p["target"],p["scope"],p["model"],regime)
            groups.setdefault(key,[]).append(p)
    result=[]
    for (window,target,scope,model,regime),rows in sorted(groups.items()):
        err=np.asarray([p["prediction"]-p["actual"] for p in rows])
        persistence=float(np.mean([abs(p["previous"]-p["actual"]) for p in rows]))
        mae=float(np.mean(abs(err)))
        result.append(dict(window=window,target=target,scope=scope,model=model,regime=regime,
                           n=len(rows),mae=mae,rmse=float(np.sqrt(np.mean(err**2))),
                           persistence_mae=persistence,
                           skill_vs_persistence=1-mae/persistence if persistence>EPS else "",
                           fallback_days=sum(p["fallback"] for p in rows),
                           mean_fallback_weight=float(np.mean([p["fallback_weight"] for p in rows])),
                           status="eligible" if len(rows)>=MIN_TEST else "small_sample"))
    return result


def table(path, rows, fields=None):
    if fields is None:
        if not rows: raise ValueError(f"empty table needs schema: {path}")
        fields=list(rows[0])
    write_csv(path,rows,fields)


def run(root, aligned, out):
    root,out=Path(root).resolve(),Path(out).resolve()
    if out.exists(): raise FileExistsError(out)
    if (root/"data") in out.parents and (root/"data/m13") not in out.parents:
        raise ValueError("output must not modify earlier milestones")
    if Path(aligned).resolve() in out.parents:
        raise ValueError("output cannot be inside alignment snapshot")
    series,lineage=load_alignment(root,aligned)
    plans=[]
    for window,(start,end) in WINDOWS.items():
        bounds=split_window(start,end)
        for target in sorted(series.values(),key=lambda s:s.key):
            if not schedule(target,bounds): continue
            plan=plan_target(series,target,bounds)
            plan["window"]=window
            plans.append(plan)
    out.mkdir(parents=True)
    screen=[]
    for p in plans:
        for s in p.pop("screen"):
            screen.append(dict(window=p["window"],target=p["target"],**s))
    table(out/"candidate_screen.csv",screen)
    (out/"frozen_plan.json").write_text(json.dumps(plans,indent=2,sort_keys=True),encoding="utf-8")
    plan_hash=digest(out/"frozen_plan.json")
    predictions=[]; comparisons=[]; stability=[]; sensitivity=[]; gates=[]; results=[]; models={}
    for i,p in enumerate(plans):
        target=series[p["target"]]
        info=dict(window=p["window"],target=p["target"])
        result=evaluate_target(series,target,p,13000+i)
        model_id=p["window"]+"|"+p["target"]
        models[model_id]=result["models"]
        for k,items in (("predictions",predictions),("comparisons",comparisons),
                        ("stability",stability),("sensitivity",sensitivity)):
            items.extend(dict(**info,**r) for r in result[k])
        gates.extend(dict(**info,policy=k,weight=v) for k,v in result["gate"].items())
        results.append(dict(**info,region=target.region,category=target.category,unit=target.unit,
                            status=result["status"],train_pairs=p["counts"][0],validation_pairs=p["counts"][1],
                            test_pairs=p["counts"][2],external_features=len(p["external"]),
                            matched_test_pairs=sum(r["scope"]=="matched" and r["model"]==PERSIST for r in result["predictions"])))
    if digest(out/"frozen_plan.json")!=plan_hash: raise ValueError("frozen plan drift")
    (out/"models.json").write_text(json.dumps(models,indent=2,sort_keys=True),encoding="utf-8")
    for name,items in (("predictions",predictions),("paired_comparisons",comparisons),
                       ("edge_stability",stability),("lag_sensitivity",sensitivity),
                       ("mixture_weights",gates),("target_status",results)):
        schemas={
            "predictions":"window target date scope model actual previous prediction fallback fallback_weight season",
            "paired_comparisons":"window target scope model reference block_days max_actual_block n mean_delta ci_low ci_high interval_contains_point bootstrap_reps",
            "edge_stability":"window target source lag mode weight ci_low ci_high sign_fraction bootstrap_reps conditional_on_selected_features",
            "lag_sensitivity":"window target date actual selected_lag forced_lag1 persistence",
            "mixture_weights":"window target policy weight",
            "target_status":"window target region category unit status train_pairs validation_pairs test_pairs external_features matched_test_pairs"}
        table(out/(name+".csv"),items,schemas[name].split())
    mm=metrics(predictions)
    table(out/"metrics.csv",mm)
    # Matched scale-free differences by target, with explicit zero-baseline abstention.
    skill_rows=[]
    lookup={(m["window"],m["target"],m["scope"],m["model"]):m for m in mm if m["regime"]=="all"}
    for r in results:
        for scope,model,ref in (("matched","coupled","local_matched"),("full","hierarchical_blend","local_full")):
            a=lookup.get((r["window"],r["target"],scope,model))
            b=lookup.get((r["window"],r["target"],scope,ref))
            if not a or not b:continue
            if a["n"]!=b["n"]:raise ValueError("unmatched metric counts")
            delta=a["mae"]-b["mae"]
            skill_rows.append(dict(window=r["window"],target=r["target"],region=r["region"],
                                   category=r["category"],scope=scope,model=model,reference=ref,n=a["n"],
                                   delta_mae=delta,delta_over_persistence=delta/a["persistence_mae"] if a["persistence_mae"]>EPS else "",
                                   status=a["status"]))
    table(out/"target_skill_differences.csv",skill_rows,
          "window target region category scope model reference n delta_mae delta_over_persistence status".split())
    # Preserve original registry rows separately, add explicitly new policy
    # inventory instead of claiming an incompatible frozen-router schema.
    a=Archive(root)
    prior_path="data/m12/recovery_v1/stages/integration/attempt_01/expert_registry.csv"
    prior=a.rows(prior_path)
    recovery=a.json("data/m12/recovery_v1/checkpoint.json")
    expected=recovery["stages"]["integration"]["files"]["expert_registry.csv"]
    a.read(prior_path,expected)
    table(out/"prior_expert_registry.csv",prior)
    registry=[]
    for row in results:
        mid=row["window"]+"|"+row["target"]
        for name,m in models[mid].items():
            registry.append(dict(expert_id=mid+"|"+name,window=row["window"],target=row["target"],
                                 region=row["region"],category=row["category"],policy=name,
                                 status=row["status"],model_artifact="models.json",artifact_sha256=digest(out/"models.json"),
                                 deployable=False))
        if models[mid]:
            registry.append(dict(expert_id=mid+"|hierarchical_blend",window=row["window"],target=row["target"],
                                 region=row["region"],category=row["category"],policy="hierarchical_blend",
                                 status=row["status"],model_artifact="mixture_weights.csv",artifact_sha256=digest(out/"mixture_weights.csv"),
                                 deployable=False))
    table(out/"coupled_expert_registry.csv",registry)
    from .m13_visuals import render
    render(out,series,plans,results,predictions,mm,stability,gates)
    summary=dict(protocol="m13_coupling_v1",windows=WINDOWS,targets=len(results),
                 coupled_eligible=sum(r["status"]=="evaluated_coupled" for r in results),
                 target_status_counts={s:sum(r["status"]==s for r in results) for s in sorted({r["status"] for r in results})},
                 model_fits=sum(len(v) for v in models.values()),new_policy_entries=len(registry),
                 prior_registry_entries=len(prior),predictions=len(predictions),
                 paired_interval_rows=len(comparisons),selected_external_features=sum(r["external_features"] for r in results),
                 frozen_plan_sha256=plan_hash,raw_agency_bytes_reverified=False,network_requests=0,
                 causal_or_operational_claim=False,bootstrap_reps=N_BOOT,
                 lineage={**lineage,**a.lineage},
                 outputs={p.relative_to(out).as_posix():digest(p) for p in sorted(out.rglob("*")) if p.is_file()})
    (out/"manifest.json").write_text(json.dumps(summary,indent=2,sort_keys=True),encoding="utf-8")
    (out/"INDEX.md").write_text("# M13 — coupled ecosystem evidence\n\n"+
        "\n".join(f"- {k}: {v}" for k,v in summary.items() if k not in ("lineage","outputs"))+
        "\n\n[Interactive-free evidence atlas](atlas.html) · [Metrics](metrics.csv) · [Target readiness](target_status.csv)\n"+
        "\nExploratory retrospective target-specific experts; no causal transport, ecology, socioeconomic or operational model.\n",encoding="utf-8")
    return summary
