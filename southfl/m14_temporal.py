"""M14.3–6: chronological residual experts, frozen holdout, regime mixtures."""
from collections import defaultdict
from datetime import date,timedelta
from pathlib import Path
import json,math
import numpy as np
from .m13_alignment import Archive,Series,write_csv
from .m13_coupling import fit_fixed,predict,choose_gate,paired,distance_km,group_for
from .regional_pipeline import Stages,save,sha,json_at

DAY=timedelta(days=1)
M13="data/m13/coupling_v1"
PROTOCOL="m14_temporal_v1"
MIN=(35,15,15)
EPS=1e-10
PRIORITIES=("NOAA-COOPS-8723214|water_temperature","NOAA-COOPS-8723970|water_temperature","NOAA-COOPS-8724580|water_temperature","NOAA-NDBC-42095|wave_height")
FOLDS={
 "marine":[("2024-01-01","2024-08-31","2024-10-31","2024-12-31","2025-03-31"),
 ("2024-01-01","2024-11-30","2025-01-31","2025-03-31","2025-06-30"),
 ("2024-01-01","2025-02-28","2025-04-30","2025-06-30","2025-09-30"),
 ("2024-01-01","2025-05-31","2025-07-31","2025-09-30","2025-12-31")],
 "bay_reef":[("2023-01-01","2023-08-31","2023-10-31","2023-12-31","2024-03-31"),
 ("2023-01-01","2023-11-30","2024-01-31","2024-03-31","2024-06-30"),
 ("2023-01-01","2024-02-29","2024-04-30","2024-06-30","2024-09-30"),
 ("2023-01-01","2024-05-31","2024-07-31","2024-09-30","2024-12-31")],
 "usgs":[("2025-11-01","2026-07-15","2026-08-05","2026-08-25","2026-09-24"),
 ("2025-11-01","2026-08-15","2026-09-05","2026-09-24","2026-10-31")]}
FINAL=("2024-01-01","2025-08-31","2025-10-31","2025-12-31","2026-10-31")
PF="cohort fold target date scope policy actual previous prediction regime season fallback_weight external_available".split()
SF="cohort fold target status train_pairs tune_pairs gate_pairs test_pairs matched_test_pairs external_features".split()
IDENT=("site","region","environment","concept","unit","datum","placement")

def bounds(bb):
    b=tuple(date.fromisoformat(x) for x in bb)
    if len(b)!=5 or list(b)!=sorted(set(b)):raise ValueError("invalid split")
    return b

def phase(t,b):return next(i for i,z in enumerate(b[1:]) if t<=z)

def cohort(s):
    if s.site.startswith(("NOAA-COOPS-","NOAA-NDBC-","NOAA-NCEI-")):return "marine"
    if s.site.startswith(("NOAA-NDBC_OCEAN-","USGS-CREST-")):return "bay_reef"
    if s.site.startswith("USGS-"):return "usgs"
    raise ValueError("unknown station family")

def source(a,sync,cp,stage,name):
    st=cp["stages"][stage]
    if st["status"]!="complete":raise ValueError("incomplete source")
    return (sync/st["path"]/name).relative_to(a.root).as_posix(),st["files"][name]

def read_series(rows,meta,reserved=False):
    ss={};basis={}
    for r in rows:
        site,c=r["site_id"],r["concept"];k=site+"|"+c
        d=date.fromisoformat(r["date"]);v=float(r["value"])
        if reserved:
            if r["role"]!="reserved_marine_candidate" or not date(2026,1,1)<=d<=date(2026,10,31):raise ValueError("reserved role/date")
        elif r["role"] not in ("development","development_m13_exposed"):raise ValueError("reserved in development")
        md=meta.get(k,{})
        s=Series(site,r["region"],r["environment"],c,r["unit"],r["datum"],r["placement"],"m14",r["source_task"],md.get("latitude",""),md.get("longitude",""))
        tb=r["time_basis"]
        if not math.isfinite(v) or not s.unit or tb not in ("UTC","source_local_day_label_lag_at_least_2"):raise ValueError("invalid observation")
        if tb!="UTC" and not site.startswith("NOAA-NCEI-"):raise ValueError("local time basis")
        if reserved and cohort(s)!="marine":raise ValueError("nonmarine holdout")
        if not reserved and cohort(s)=="marine" and d.year>2025:raise ValueError("future marine development")
        if k not in ss:ss[k]=s;basis[k]=tb
        elif any(getattr(ss[k],f)!=getattr(s,f) for f in IDENT) or basis[k]!=tb:raise ValueError("metadata drift "+k)
        if d in ss[k].values:raise ValueError("duplicate series/day")
        ss[k].values[d]=v
    return ss,basis

def feature(ss,bs,target,f,t,start):
    key,lag,mode=f
    if lag<1:raise ValueError("nonpositive lag")
    if key not in ss:return None
    if bs[key]!="UTC" and lag<2:raise ValueError("local-day lag <2")
    d=t-DAY*lag
    if d<start:return None
    v=ss[key].values
    if mode in ("sin_year","cos_year"):
        angle=2*math.pi*(d.timetuple().tm_yday-1)/365.25
        return math.sin(angle) if mode=="sin_year" else math.cos(angle)
    if d not in v:return None
    if mode=="level":return v[d]
    if mode=="change":return v[d]-v[d-DAY] if d-DAY>=start and d-DAY in v else None
    if mode in ("mean7","sum7"):
        ds=[d-DAY*i for i in range(7)]
        if min(ds)<start or any(x not in v for x in ds):return None
        total=sum(v[x] for x in ds)
        return total/7 if mode=="mean7" else total
    if mode=="air_water_gap":
        if target.concept!="water_temperature" or ss[key].concept!="air_temperature" or ss[key].site!=target.site or ss[key].unit!=target.unit:raise ValueError("invalid contrast")
        return v[d]-target.values[d] if d in target.values else None
    raise ValueError("unknown feature mode")

def schedule(target,b):
    return [t for t in sorted(target.values) if b[0]<t<=b[-1] and t-DAY in target.values]

def design(ss,bs,target,fs,days,b):
    out=[[],[],[],[]]
    for t in days:
        xx=[feature(ss,bs,target,f,t,b[0]) for f in fs]
        if all(x is not None for x in xx):out[phase(t,b)].append((t,target.values[t-DAY],target.values[t],xx))
    return out

def ready(rr):return all(len(rr[i])>=MIN[i] for i in range(3))

def project(rr,all_fs,fs):
    ix=[all_fs.index(f) for f in fs]
    return [[(t,p,y,[xx[i] for i in ix]) for t,p,y,xx in part] for part in rr]

def fit(rr,fs,bounded=True):
    if not ready(rr):raise ValueError("insufficient inner coverage")
    if max(r[0] for r in rr[0])>=min(r[0] for r in rr[1]) or max(r[0] for r in rr[1])>=min(r[0] for r in rr[2]):raise ValueError("split overlap")
    options=[]
    for alpha in (.1,1.,10.,50.):
        m=fit_fixed(rr[0],fs,alpha,bounded)
        m.update(tune_mae=float(np.mean([abs(predict(m,r[1],r[3])-r[2]) for r in rr[1]])),tune_end=max(r[0] for r in rr[1]).isoformat(),tune_pairs=len(rr[1]),gate_pairs=len(rr[2]))
        options.append(m)
    return min(options,key=lambda m:(m["tune_mae"],m["alpha"]))

def pred(m,ss,bs,target,t,start):
    xx=[feature(ss,bs,target,f,t,start) for f in m["features"]]
    if any(x is None for x in xx):return None
    v=predict(m,target.values[t-DAY],xx)
    if not math.isfinite(v):raise ValueError("nonfinite prediction")
    return v

def volatility(target,t,start):
    d=t-DAY
    return abs(target.values[d]-target.values[d-DAY]) if d-DAY>=start and d-DAY in target.values else None

def regime(target,t,start,threshold):
    v=volatility(target,t,start)
    return "unknown" if v is None or threshold is None else ("high_change" if v>threshold else "low_change")

def add_ready(ss,bs,target,fs,f,days,b):
    if f in fs:return False
    rr=design(ss,bs,target,fs+[f],days,b)
    if ready(rr) and np.std([r[3][-1] for r in rr[0]])>EPS:fs.append(f);return True
    return False

def select(ss,bs,target,days,b):
    self_fs=[(target.key,1,"level")];simple=list(self_fs)
    for s in sorted(ss.values(),key=lambda s:s.key):
        if s.site==target.site and s.key!=target.key:add_ready(ss,bs,target,simple,(s.key,1,"level"),days,b)
    local=list(simple)
    for f in [(target.key,1,m) for m in ("change","mean7","sin_year","cos_year")]:
        add_ready(ss,bs,target,local,f,days,b)
    k=target.site+"|air_temperature"
    if target.concept=="water_temperature" and k in ss and ss[k].unit==target.unit:add_ready(ss,bs,target,local,(k,1,"air_water_gap"),days,b)
    ranked=[]
    for s in sorted(ss.values(),key=lambda s:s.key):
        g=group_for(s,target)
        if not g:continue
        km=distance_km(s,target)
        if km is not None and km<1:continue
        lag=1 if bs[s.key]=="UTC" else 2
        fs=[(s.key,lag,"level"),(s.key,lag,"mean7")]+[(s.key,l,"change") for l in (lag,3,7)]
        if s.concept=="rain_mm":fs.append((s.key,lag,"sum7"))
        for f in dict.fromkeys(fs):
            rr=design(ss,bs,target,[f],days,b)
            if not ready(rr):continue
            x=np.asarray([r[3][0] for r in rr[0]]);y=np.asarray([r[2]-r[1] for r in rr[0]])
            if np.std(x)<=EPS or np.std(y)<=EPS:continue
            r=float(np.corrcoef(x,y)[0,1])
            if math.isfinite(r):ranked.append((-abs(r),f,g,r))
    selected=[];sites=set();joint=list(local)
    for _,f,g,r in sorted(ranked):
        site=ss[f[0]].site
        if site in sites or sum(x["group"]==g for x in selected)>=2 or len(selected)>=4:continue
        if add_ready(ss,bs,target,joint,f,days,b):selected.append(dict(feature=list(f),group=g,train_r=r));sites.add(site)
    return self_fs,simple,local,selected

def components(bundle,ss,bs,target,t,start):
    p=target.values[t-DAY];ans={"persistence":p};avail={"persistence":True}
    for k in ("self_ar","local_basic","local_enhanced","geography","subsystem","coupled"):
        if k not in bundle["models"]:continue
        v=pred(bundle["models"][k],ss,bs,target,t,start);avail[k]=v is not None
        fallback=ans.get("local_enhanced",p) if k in ("geography","subsystem","coupled") else p
        ans[k]=fallback if v is None else v
    return ans,avail

def gate_fit(rows,ps,names,regimes):
    y=[r[2] for r in rows];w=choose_gate(ps,y,names)
    result={"global":w,"regimes":{},"counts":{}}
    for g in ("high_change","low_change","unknown"):
        ix=[i for i,v in enumerate(regimes) if v==g];result["counts"][g]=len(ix)
        if g!="unknown" and len(ix)>=15:
            q=choose_gate([ps[i] for i in ix],[y[i] for i in ix],names)
            result["regimes"][g]={k:(q[k]+w[k])/2 for k in names}
    return result

def gate_predict(gate,ps,avail,g,dynamic):
    w=gate["regimes"].get(g,gate["global"]) if dynamic else gate["global"]
    return sum(w[k]*ps[k] for k in w),sum(w[k] for k in w if not avail[k])

def train_bundle(ss,bs,target,bb):
    b=bounds(bb);days=[t for t in schedule(target,b) if t<=b[3]]
    base=design(ss,bs,target,[],days,b)
    info=dict(target=target.key,bounds=list(bb),counts=[len(x) for x in base[:3]],status="abstain_insufficient_calibration",models={},selected=[],gates={},regime_threshold=None)
    if not ready(base):return info
    self_fs,simple,local,selected=select(ss,bs,target,days,b);models=info["models"]
    for k,fs,bounded in (("self_ar",self_fs,False),("local_basic",simple,True),("local_enhanced",local,True)):
        models[k]=fit(design(ss,bs,target,fs,days,b),fs,bounded)
    # Compare the richer local feature representation with basic local
    # levels on the exact same calibration and evaluation dates.
    local_rows=design(ss,bs,target,local,days,b)
    models["local_basic_matched"]=fit(project(local_rows,local,simple),simple)
    info["selected"]=selected;ext=[tuple(x["feature"]) for x in selected]
    if ext:
        all_fs=local+ext;rr=design(ss,bs,target,all_fs,days,b)
        configs={"matched_self":self_fs,"matched_local":local,"external_only":ext,"coupled":all_fs,"coupled_linear":all_fs}
        for g in ("geography","subsystem"):
            fs=[tuple(x["feature"]) for x in selected if x["group"]==g]
            if fs:configs[g]=local+fs
        for k,fs in configs.items():models[k]=fit(project(rr,all_fs,fs),fs,k not in ("matched_self","coupled_linear"))
    vv=[volatility(target,r[0],b[0]) for r in base[0]];vv=[v for v in vv if v is not None]
    threshold=float(np.quantile(vv,.75)) if vv else None;info["regime_threshold"]=threshold
    pp=[components(info,ss,bs,target,r[0],b[0])[0] for r in base[2]]
    rr=[regime(target,r[0],b[0],threshold) for r in base[2]]
    names=["persistence","self_ar","local_basic","local_enhanced"]
    info["gates"]["local"]=gate_fit(base[2],pp,names,rr)
    info["gates"]["full"]=gate_fit(base[2],pp,names+[k for k in ("geography","subsystem","coupled") if k in models],rr)
    info["status"]="coupled" if ext else "local_only"
    return info

def row(co,fold,target,t,scope,policy,p,g,fallback,available):
    return dict(cohort=co,fold=fold,target=target.key,date=t.isoformat(),scope=scope,policy=policy,actual=target.values[t],previous=target.values[t-DAY],prediction=p,regime=g,season="wet_calendar" if 5<=t.month<=10 else "dry_calendar",fallback_weight=fallback,external_available=available)

def evaluate(bundle,ss,bs,co,fold,start_override=None):
    key=bundle["target"];b=bounds(bundle["bounds"]);start=start_override or b[0];target=ss.get(key)
    days=[] if target is None else [t for t in schedule(target,b) if t>b[3] and t-DAY>=start]
    rows=[];matched=0
    if bundle["models"]:
        for t in days:
            g=regime(target,t,start,bundle["regime_threshold"]);pp,aa=components(bundle,ss,bs,target,t,start)
            av=bool(aa.get("coupled",False))
            for k,p in pp.items():rows.append(row(co,fold,target,t,"full",k,p,g,float(not aa[k]),av))
            for scope,gate in bundle["gates"].items():
                for dyn in (False,True):
                    p,w=gate_predict(gate,pp,aa,g,dyn)
                    rows.append(row(co,fold,target,t,"full",scope+("_regime" if dyn else "_static"),p,g,w,av))
            if aa["local_enhanced"]:
                basic=pred(bundle["models"]["local_basic_matched"],ss,bs,target,t,start)
                if basic is None:raise ValueError("local matched feature absent")
                for policy,p in (("persistence",pp["persistence"]),("local_basic_matched",basic),("local_enhanced",pp["local_enhanced"])):
                    rows.append(row(co,fold,target,t,"local_matched",policy,p,g,0.,av))
            if av:
                matched+=1;rows.append(row(co,fold,target,t,"matched","persistence",pp["persistence"],g,0.,True))
                for k in ("matched_self","matched_local","external_only","coupled","coupled_linear","geography","subsystem"):
                    if k not in bundle["models"]:continue
                    p=pred(bundle["models"][k],ss,bs,target,t,start)
                    if p is None:raise ValueError("matched feature absent")
                    rows.append(row(co,fold,target,t,"matched",k,p,g,0.,True))
    st=dict(cohort=co,fold=fold,target=key,status=bundle["status"],train_pairs=bundle["counts"][0],tune_pairs=bundle["counts"][1],gate_pairs=bundle["counts"][2],test_pairs=len(days),matched_test_pairs=matched,external_features=len(bundle["selected"]))
    minimum=30 if fold=="reserved_2026" else 15
    if bundle["models"] and len(days)<minimum:st["status"]="insufficient_test"
    elif bundle["selected"] and matched<minimum:st["status"]="coupled_insufficient_matched_test"
    return rows,st

def frozen_replay(models,hold,bs):
    rows=[];status=[];start=date(2026,1,1);end=date(2026,10,31)
    for key in PRIORITIES:
        mm=models["2025_marine_met|"+key];target=hold.get(key)
        ds=[] if target is None else [t for t in sorted(target.values) if start<t<=end and t-DAY in target.values]
        n=0
        for t in ds:
            pp={k:pred(mm[old],hold,bs,target,t,start) for k,old in (("coupled","coupled"),("matched_local","local_matched"),("matched_self","self_matched"))}
            if any(v is None for v in pp.values()):continue
            n+=1;pp["persistence"]=target.values[t-DAY]
            for k,v in pp.items():rows.append(row("marine","m13_frozen_2026",target,t,"matched",k,v,"unknown",0.,True))
        status.append(dict(cohort="marine",fold="m13_frozen_2026",target=key,status="frozen_replay" if n>=30 else "insufficient_test",train_pairs="",tune_pairs="",gate_pairs="",test_pairs=len(ds),matched_test_pairs=n,external_features=""))
    return rows,status

def metrics(rows):
    groups=defaultdict(list)
    for x in rows:
        for strat in ("all",x["regime"],x["season"]):groups[x["cohort"],x["fold"],x["target"],x["scope"],x["policy"],strat].append(x)
    out=[]
    for (co,fold,target,scope,policy,strat),rr in sorted(groups.items()):
        err=np.asarray([float(r["prediction"])-float(r["actual"]) for r in rr])
        base=np.mean([abs(float(r["previous"])-float(r["actual"])) for r in rr]);mae=float(np.mean(abs(err)))
        out.append(dict(cohort=co,fold=fold,target=target,scope=scope,policy=policy,stratum=strat,n=len(rr),mae=mae,rmse=float(np.sqrt(np.mean(err**2))),skill_vs_persistence=1-mae/float(base) if base>EPS else "",fallback_days=sum(float(r["fallback_weight"])>EPS for r in rr),mean_fallback_weight=float(np.mean([float(r["fallback_weight"]) for r in rr])),eligible=len(rr)>=(30 if fold in ("reserved_2026","m13_frozen_2026") else 15)))
    return out

COMPS=(("local_matched","local_enhanced","local_basic_matched"),("local_matched","local_enhanced","persistence"),("full","local_static","persistence"),("full","local_regime","persistence"),("full","full_static","local_static"),("full","full_regime","local_regime"),("full","full_regime","full_static"),("full","local_regime","local_static"),("full","full_regime","persistence"),("full","full_static","persistence"),("matched","coupled","matched_local"),("matched","coupled","matched_self"),("matched","coupled","persistence"),("matched","coupled","coupled_linear"),("matched","coupled","external_only"))
def compare(rows):
    by=defaultdict(dict)
    for x in rows:
        k=(x["cohort"],x["fold"],x["target"],x["scope"],x["policy"])
        if x["date"] in by[k]:raise ValueError("duplicate prediction")
        by[k][x["date"]]=x
    out=[]
    for i,(co,fold,target) in enumerate(sorted({k[:3] for k in by})):
        for scope,model,ref in COMPS:
            a=by.get((co,fold,target,scope,model),{});b=by.get((co,fold,target,scope,ref),{})
            if not a or not b:continue
            if set(a)!=set(b):raise ValueError("unmatched dates")
            ds=sorted(a)
            if len(ds)<(30 if fold in ("reserved_2026","m13_frozen_2026") else 15):continue
            if any(float(a[d]["actual"])!=float(b[d]["actual"]) for d in ds):raise ValueError("actual mismatch")
            e=lambda r:abs(float(r["prediction"])-float(r["actual"]))
            dd=[e(a[d])-e(b[d]) for d in ds]
            for p in paired([date.fromisoformat(d) for d in ds],dd,14000+i):
                out.append(dict(cohort=co,fold=fold,target=target,scope=scope,policy=model,reference=ref,**p))
    return out

def classify(ci,co,fold,target,model,refs,scope):
    for ref in refs:
        rr=[r for r in ci if (r["cohort"],r["fold"],r["target"],r["scope"],r["policy"],r["reference"])==(co,fold,target,scope,model,ref)]
        if len(rr)!=3 or {r["block_days"] for r in rr}!={3,7,14} or not all(r["ci_high"]<-EPS for r in rr):return False
    return True

def table(p,rows,fields=None):
    write_csv(p,rows,fields or (list(rows[0]) if rows else ["empty"]))

def prepare(p,a,sync,cp):
    meta={r["key"]:r for r in a.rows("data/m13/alignment_v1/series_inventory.csv")}
    dev,db=read_series(a.rows(*source(a,sync,cp,"integration","development_daily.csv")),meta)
    m=a.json(*source(a,sync,cp,"integration","manifest.json"))
    if sum(len(s.values) for s in dev.values())!=m["development_values"]:raise ValueError("development count")
    prior=a.json(M13+"/manifest.json");old=a.json(M13+"/models.json",prior["outputs"]["models.json"])
    frozen={k:old[k] for k in ("2025_marine_met|"+t for t in PRIORITIES)}
    bundles={};status=[];preds=[]
    for co,folds in FOLDS.items():
        ss={k:v for k,v in dev.items() if cohort(v)==co}
        for i,bb in enumerate(folds):
            fold=f"rolling_{i+1}"
            for k,target in sorted(ss.items()):
                if db[k]!="UTC":continue
                b=train_bundle(ss,db,target,bb);bundles[co+"|"+fold+"|"+k]=b
                rr,st=evaluate(b,ss,db,co,fold);preds.extend(rr);status.append(st)
        if co=="marine":
            for k,target in sorted(ss.items()):
                if db[k]=="UTC":bundles[co+"|reserved_2026|"+k]=train_bundle(ss,db,target,FINAL)
    p.mkdir(parents=True)
    save(p/"frozen_bundle.json",dict(protocol=PROTOCOL,bundles=bundles,m13_frozen=frozen,development_metadata={k:{**{f:getattr(s,f) for f in IDENT},"time_basis":db[k]} for k,s in dev.items()},input_lineage=a.lineage,folds=FOLDS,final_bounds=FINAL,reserved_read=False,selection_uses_reserved=False))
    table(p/"rolling_predictions.csv",preds,PF);table(p/"rolling_status.csv",status,SF)

def evaluate_reserved(p,a,sync,cp,prepared):
    path=prepared/"frozen_bundle.json";h=sha(path);f=json_at(path)
    if f["protocol"]!=PROTOCOL or f["reserved_read"] is not False:raise ValueError("invalid frozen bundle")
    # First read of reserved values, after prepare stage persisted and hashed.
    meta={r["key"]:r for r in a.rows("data/m13/alignment_v1/series_inventory.csv")}
    hold,hb=read_series(a.rows(*source(a,sync,cp,"integration","reserved_marine_daily.csv")),meta,True)
    m=a.json(*source(a,sync,cp,"integration","manifest.json"))
    if sum(len(s.values) for s in hold.values())!=m["reserved_values"]:raise ValueError("reserved count")
    for k,s in hold.items():
        if k not in f["development_metadata"]:continue
        d=f["development_metadata"][k]
        if any(d[x]!=getattr(s,x) for x in IDENT) or d["time_basis"]!=hb[k]:raise ValueError("development/reserved metadata mismatch "+k)
    rows=[];status=[]
    for k,b in sorted(f["bundles"].items()):
        if "|reserved_2026|" not in k:continue
        rr,st=evaluate(b,hold,hb,"marine","reserved_2026",date(2026,1,1));rows.extend(rr);status.append(st)
    rr,st=frozen_replay(f["m13_frozen"],hold,hb);rows.extend(rr);status.extend(st)
    if sha(path)!=h:raise ValueError("frozen bundle changed")
    p.mkdir(parents=True);table(p/"reserved_predictions.csv",rows,PF);table(p/"reserved_status.csv",status,SF)
    save(p/"manifest.json",dict(frozen_sha256=h,reserved_values=m["reserved_values"],refits=0,selection_uses_reserved=False,lineage=a.lineage))

def integrate(p,prepared,evaluated,a,sync,cp):
    from .m14_visuals import render
    p.mkdir(parents=True)
    read=lambda path:a.rows(path.relative_to(a.root).as_posix())
    rows=read(prepared/"rolling_predictions.csv")+read(evaluated/"reserved_predictions.csv")
    status=read(prepared/"rolling_status.csv")+read(evaluated/"reserved_status.csv")
    mm=metrics(rows);ci=compare(rows)
    table(p/"metrics.csv",mm);table(p/"paired_comparisons.csv",ci);table(p/"target_status.csv",status,SF)
    bundle=json_at(prepared/"frozen_bundle.json");h=sha(prepared/"frozen_bundle.json")
    weights=[];features=[];registry=[]
    for ident,b in sorted(bundle["bundles"].items()):
        co,fold,_=ident.split("|",2)
        for name,m in b["models"].items():
            registry.append(dict(cohort=co,fold=fold,target=b["target"],policy=name,status=b["status"],model_artifact=prepared.relative_to(p.parents[2]).as_posix()+"/frozen_bundle.json",frozen_sha256=h,deployable=False))
            for f,w in zip(m["features"],m["weights"][1:]):features.append(dict(cohort=co,fold=fold,target=b["target"],policy=name,source=f[0],lag=f[1],mode=f[2],weight=w))
        for scope,g in b["gates"].items():
            for label,ww in [("global",g["global"]),*g["regimes"].items()]:
                for name,w in ww.items():weights.append(dict(cohort=co,fold=fold,target=b["target"],gate=scope,regime=label,policy=name,weight=w,threshold=b["regime_threshold"],calibration_n=sum(g["counts"].values()) if label=="global" else g["counts"][label]))
    table(p/"expert_registry.csv",registry);table(p/"feature_weights.csv",features);table(p/"mixture_weights.csv",weights)
    prior=a.rows(*source(a,sync,cp,"evidence","evidence_registry.csv"));table(p/"prior_evidence_registry.csv",prior)
    # Separate test-level policy differences from robust interval support.
    # Do not average native errors across concepts or different date masks.
    lookup={(m["cohort"],m["fold"],m["target"],m["scope"],m["policy"],m["stratum"]):m for m in mm}
    differences=[]
    for s in status:
        co,fold,key=s["cohort"],s["fold"],s["target"]
        for scope,policy,ref in COMPS:
            for strat in ("all","high_change","low_change","unknown","wet_calendar","dry_calendar"):
                x=lookup.get((co,fold,key,scope,policy,strat));y=lookup.get((co,fold,key,scope,ref,strat))
                if not x or not y:continue
                if x["n"]!=y["n"]:raise ValueError("stratum count mismatch")
                differences.append(dict(cohort=co,fold=fold,target=key,scope=scope,policy=policy,reference=ref,stratum=strat,
                    n=x["n"],mae_delta=x["mae"]-y["mae"],
                    skill_delta=x["skill_vs_persistence"]-y["skill_vs_persistence"] if x["skill_vs_persistence"]!="" and y["skill_vs_persistence"]!="" else "",
                    eligible=x["eligible"] and y["eligible"]))
    table(p/"skill_differences.csv",differences)
    evidence=[]
    for s in status:
        co,fold,key=s["cohort"],s["fold"],s["target"]
        if fold not in ("reserved_2026","m13_frozen_2026"):continue
        frozen=fold=="m13_frozen_2026"
        model,scope,refs=("coupled","matched",("persistence","matched_local","matched_self")) if frozen else ("full_regime","full",("persistence","local_regime","full_static"))
        flags=[classify(ci,co,fold,key,model,(ref,),scope) for ref in refs]
        ok=all(flags)
        external_static=classify(ci,co,fold,key,"full_static",("local_static",),"full") if not frozen else None
        evidence.append(dict(cohort=co,fold=fold,target=key,n=s["matched_test_pairs"] if frozen else s["test_pairs"],evidence_class="reserved_temporal_predictive_support_conditional" if ok else "reserved_evaluated_not_robust_or_insufficient",
             candidate_policy=model,baseline_1=refs[0],baseline_1_all_blocks=flags[0],baseline_2=refs[1],baseline_2_all_blocks=flags[1],baseline_3=refs[2],baseline_3_all_blocks=flags[2],
             static_external_increment_all_blocks=external_static,all_three_baselines_all_block_configs=ok,historical_sensor_continuity_verified=False,independent_station_replication=False,causal_or_operational_claim=False))
    table(p/"reserved_evidence.csv",evidence)
    render(p,rows,mm,status,evidence,weights)
    summary=dict(protocol=PROTOCOL,rolling_target_folds=sum(s["fold"].startswith("rolling") for s in status),frozen_m13_targets=len(PRIORITIES),reserved_redesigned_targets=sum(s["fold"]=="reserved_2026" for s in status),prediction_rows=len(rows),metric_rows=len(mm),paired_interval_rows=len(ci),model_artifacts=len(registry),prior_evidence_entries=len(prior),reserved_conditional_support=sum(x["all_three_baselines_all_block_configs"] for x in evidence),frozen_bundle_sha256=h,network_requests=0,holdout_refits=0,historical_sensor_continuity_verified=False,causal_or_operational_claim=False)
    save(p/"manifest.json",summary);return summary

def run(root,sync,out,resume=False,prepare_only=False):
    root,sync,out=map(lambda p:Path(p).resolve(),(root,sync,out))
    if not out.is_relative_to(root/"data/m14") or out==root/"data/m14" or out==sync or out.is_relative_to(sync) or sync.is_relative_to(out):raise ValueError("separate output required")
    a=Archive(root);cp=a.json((sync/"checkpoint.json").relative_to(root).as_posix())
    if cp["config"]["protocol"]!="m14_sync_v1":raise ValueError("unexpected sync protocol")
    config=json.loads(json.dumps(dict(protocol=PROTOCOL,sync_checkpoint_sha256=sha(sync/"checkpoint.json"),m13_manifest_sha256=sha(root/M13/"manifest.json"),folds=FOLDS,final_bounds=FINAL)))
    stages=Stages(out,config,resume)
    p=stages.run("prepare",lambda p:prepare(p,Archive(root),sync,cp))
    if prepare_only:return dict(protocol=PROTOCOL,stage="prepared",frozen_sha256=sha(p/"frozen_bundle.json"))
    e=stages.run("reserved",lambda q:evaluate_reserved(q,Archive(root),sync,cp,p),dependencies=("prepare",))
    i=stages.run("integration",lambda q:integrate(q,p,e,Archive(root),sync,cp),dependencies=("prepare","reserved"))
    m=json_at(i/"manifest.json")
    (out/"INDEX.md").write_text("# M14 temporal and regime-aware evidence\n\n"+"\n".join(f"- {k}: {v}" for k,v in m.items())+"\n\n[Atlas]("+i.relative_to(out).as_posix()+"/atlas.html) · [Reserved evidence]("+i.relative_to(out).as_posix()+"/reserved_evidence.csv)\n",encoding="utf-8")
    return m
