"""M14.1–2: read-only scientific evidence audit and bounded archive extensions."""
from __future__ import annotations
import calendar
import csv
import hashlib
import json
import math
import time
from collections import defaultdict
from datetime import date, timedelta, datetime, timezone
from pathlib import Path

from .m13_alignment import Archive as Snapshot, load_sources, write_csv
from .marine_sources import COOPS, NDBC, STATIONS, windows, coops_url, coops_rows, ndbc_rows, daily
from .marine_recovery import ocean_netcdf, reef_rows, reef_daily, REEF_URL, REEFS
from .m10_forcing import weather_rows, WEATHER
from .net import AcquisitionError, get_bytes, url_with_params
from .regional_pipeline import Stages, save, sha, json_at

M13="data/m13/coupling_v1"
M12="data/m12/recovery_v1"
DAY=timedelta(days=1)
PROTOCOL="m14_sync_v1"
FIELDS="site_id region environment concept unit datum placement date value n time_basis role source_task".split()
YEARS=(2023,2024,2025,2026)
LIMIT=498
EPS=1e-10
CORE_MET=("ATMP","PRES","WSPD")
ROLES={2023:"development",2024:"development_m13_exposed",2025:"development_m13_exposed",2026:"reserved_marine_candidate"}
AIRPORTS={"USW00012839":"north_biscayne","USW00012897":"southwest_everglades_coast"}
WEATHER_UNITS=dict(zip(WEATHER,("mm","m/s","degC","degC")))


def emit(p, rows, fields):
    write_csv(p,rows,fields)


def interval_status(rows):
    if len(rows)!=3 or {int(x["block_days"]) for x in rows}!={3,7,14}:
        return "insufficient"
    if all(float(x["ci_high"]) < -EPS for x in rows): return "all_configurations_favor"
    if all(float(x["ci_low"]) > EPS for x in rows): return "all_configurations_worse"
    return "mixed_or_inconclusive"


def audit(root,p):
    a=Snapshot(root)
    m=a.json(M13+"/manifest.json")
    if m["protocol"]!="m13_coupling_v1": raise ValueError("unexpected M13 protocol")
    def read(name):
        return a.rows(M13+"/"+name,m["outputs"][name])
    targets=read("target_status.csv")
    metrics=read("metrics.csv")
    paired=read("paired_comparisons.csv")
    gates=read("mixture_weights.csv")
    edges=read("edge_stability.csv")
    prior=read("prior_expert_registry.csv")
    new=read("coupled_expert_registry.csv")
    old=a.json(M12+"/checkpoint.json")
    old_path=M12+"/"+old["stages"]["integration"]["path"]+"/expert_registry.csv"
    original=a.rows(old_path,old["stages"]["integration"]["files"]["expert_registry.csv"])
    if prior!=original: raise ValueError("prior registry changed")
    if len(prior)!=m["prior_registry_entries"] or len(new)!=m["new_policy_entries"] or len(targets)!=m["targets"]:
        raise ValueError("M13 registry count mismatch")
    idx={(x["window"],x["target"],x["scope"],x["model"]):x for x in metrics if x["regime"]=="all"}
    ci=defaultdict(list)
    for x in paired: ci[(x["window"],x["target"],x["scope"],x["model"],x["reference"])].append(x)
    weights=defaultdict(dict)
    for x in gates: weights[x["window"],x["target"]][x["policy"]]=float(x["weight"])
    findings=[]; priorities=[]
    for t in targets:
        k=t["window"],t["target"]
        def comp(scope,model,ref):return interval_status(ci[k+(scope,model,ref)])
        cm=idx.get(k+("matched","coupled"),{})
        mix=idx.get(k+("full","hierarchical_blend"),{})
        both=all(comp("matched","coupled",ref)=="all_configurations_favor" for ref in ("persistence","local_matched"))
        eligible=t["status"]=="evaluated_coupled"
        row=dict(window=k[0],target=k[1],region=t["region"],category=t["category"],
                 status=t["status"],matched_test_pairs=t["matched_test_pairs"],
                 coupled_skill=cm.get("skill_vs_persistence",""),mixture_skill=mix.get("skill_vs_persistence",""),
                 coupled_vs_persistence=comp("matched","coupled","persistence"),
                 coupled_vs_local=comp("matched","coupled","local_matched"),
                 coupled_vs_self_ar=comp("matched","coupled","self_matched"),
                 mixture_vs_persistence=comp("full","hierarchical_blend","persistence"),
                 mixture_vs_local=comp("full","hierarchical_blend","local_full"),
                 external_gate_weight=sum(weights[k].get(x,0.) for x in ("geography","subsystem","coupled")),
                 evidence_class="priority_retrospective_replication" if eligible and both else
                   "retrospective_coupled_evaluated" if eligible else t["status"],
                 independent_temporal_replication=False,causal_evidence=False)
        findings.append(row)
        if eligible and both: priorities.append(row)
    # Preserve existing M7–M12 model/evidence scopes via the integrated registry;
    # no new independent replication is inferred from registry membership.
    catalog=[]
    for i,x in enumerate(prior):
        catalog.append(dict(namespace="prior_m12_7",row_number=i+2,expert_id=x["expert_id"],
              region=x["region"],scope=x["level"],status=x["status"],
              evidence_class="inherited_scope_status_not_regraded",source=old_path,
              independently_replicated_by_m14=False,causal_evidence=False))
    for i,x in enumerate(new):
        catalog.append(dict(namespace="m13",row_number=i+2,expert_id=x["expert_id"],
              region=x["region"],scope="target_policy",status=x["status"],
              evidence_class="retrospective_policy",source=M13+"/coupled_expert_registry.csv",
              independently_replicated_by_m14=False,causal_evidence=False))
    p.mkdir(parents=True)
    emit(p/"evidence_registry.csv",catalog,list(catalog[0]))
    emit(p/"target_evidence.csv",findings,list(findings[0]))
    emit(p/"replication_priorities.csv",priorities,list(findings[0]))
    er=[]
    for x in edges:
        if x["source"].split("|")[0]==x["target"].split("|")[0]:continue
        er.append(dict(**x,sign_stable_90=float(x["sign_fraction"])>=.9,
                       interval_excludes_zero=float(x["ci_low"])>0 or float(x["ci_high"])<0,
                       evidence_class="conditional_coefficient_not_validated_edge",causal_evidence=False))
    emit(p/"external_edge_evidence.csv",er,list(er[0]))
    summary=dict(prior_registry_entries=len(prior),m13_policy_entries=len(new),targets=len(findings),
                 replication_priorities=len(priorities),external_coefficients=len(er),
                 independently_confirmed_new_edges=0,models_trained=0,lineage=a.lineage)
    save(p/"manifest.json",summary)
    return priorities


def make_plan():
    tasks=[]
    def add(kind,sid,year,start,end,url,**kw):
        task_id=f"{kind}_{sid}_{start}"+("_"+kw["product"] if "product" in kw else "")
        tasks.append(dict(task_id=task_id,kind=kind,sid=sid,year=year,start=start,end=end,url=url,**kw))
    for s in STATIONS:
        sid=s["id"]
        if s["source"]=="coops":
            for year in (2024,2026):
                end=f"{year}-12-31" if year==2024 else "2026-10-31"
                for product in ("water_temperature","water_level","air_temperature"):
                    for start,stop in windows(f"{year}-01-01",end,14):
                        add("coops",sid,year,start,stop,coops_url(sid,product,start,stop),product=product)
        elif s["source"]=="ndbc":
            add("ndbc",sid,2024,"2024-01-01","2024-12-31",
                f"https://www.ndbc.noaa.gov/data/historical/stdmet/{sid.lower()}h2024.txt.gz")
            for month in range(1,11):
                code="123456789abc"[month-1]
                start=f"2026-{month:02d}-01";stop=f"2026-{month:02d}-{calendar.monthrange(2026,month)[1]:02d}"
                add("ndbc",sid,2026,start,stop,
                    f"https://www.ndbc.noaa.gov/data/stdmet/{calendar.month_abbr[month]}/{sid.lower()}{code}2026.txt.gz")
        elif s["source"]=="ndbc_ocean":
            low=sid.lower()
            add("bay",sid,2023,"2023-01-01","2023-12-31",
                f"https://dods.ndbc.noaa.gov/thredds/fileServer/data/ocean/{low}/{low}o2023.nc")
    add("reef","CREST",2023,"2023-01-01","2023-12-31",REEF_URL)
    for sid in AIRPORTS:
        for year in (2024,2025,2026):
            start=f"{year}-01-01";stop=f"{year}-12-31" if year!=2026 else "2026-10-31"
            url=url_with_params("https://www.ncei.noaa.gov/access/services/data/v1",
                 dict(dataset="daily-summaries",stations=sid,startDate=start,endDate=stop,
                      dataTypes="PRCP,AWND,TMIN,TMAX",units="metric",includeAttributes="true",format="json"))
            add("weather",sid,year,start,stop,url)
    if len(tasks)>LIMIT or len({t["task_id"] for t in tasks})!=len(tasks) or len({t["url"] for t in tasks})!=len(tasks):
        raise ValueError("acquisition budget/identity conflict")
    return tasks


class RawCache:
    """Certify bytes before parsing so schema failures need not re-download."""
    def __init__(self,root,old_raw,offline=False,fetch=None):
        self.root=Path(root);self.old_raw=Path(old_raw);self.offline=offline;self.fetch=fetch
        self.requests=0
    def read(self,url,expected=None,allow_fetch=True):
        key=hashlib.sha256(url.encode()).hexdigest()
        for base in (self.root,self.old_raw):
            p=base/key
            if (p/"manifest.json").exists():
                m=json_at(p/"manifest.json")
                if m["url"]!=url or m["sha256"]!=sha(p/"response.bin") or (expected and m["sha256"]!=expected):
                    raise ValueError("cache identity/hash mismatch")
                return (p/"response.bin").read_bytes(),m
        if self.offline or not allow_fetch:raise AcquisitionError("certified cache miss: "+key)
        self.requests+=1
        if self.fetch is None:
            time.sleep(.25)
            raw=get_bytes(url,max_bytes=100_000_000 if url==REEF_URL else 18_000_000)
        else:raw=self.fetch(url)
        h=hashlib.sha256(raw).hexdigest()
        if expected and h!=expected:raise ValueError("historical reef release digest changed")
        p=self.root/key;p.mkdir(parents=True,exist_ok=True)
        tmp=p/"response.tmp";tmp.write_bytes(raw);tmp.replace(p/"response.bin")
        m=dict(url=url,sha256=h,bytes=len(raw),cache_key=key,retrieved_at_utc=datetime.now(timezone.utc).isoformat())
        save(p/"manifest.json",m)
        return raw,m


def task_rows(task,raw,inventory):
    kind,sid,year=task["kind"],task["sid"],task["year"]
    start,end=task["start"],task["end"]
    rows=[]
    def add(site,concept,unit,datum,placement,d,v,n,basis="UTC"):
        if not start<=d<=end:raise ValueError("archive outside requested window")
        if not math.isfinite(v) or n<=0:raise ValueError("invalid daily observation")
        meta=inventory.get(site)
        if meta is None and kind!="weather":raise ValueError("unregistered station")
        region=meta["region"] if meta else AIRPORTS[sid]
        env=meta["environment"] if meta else "airport_weather_proxy"
        role=ROLES[year] if kind!="weather" else ("reserved_marine_candidate" if year==2026 else ROLES[year])
        rows.append(dict(site_id=site,region=region,environment=env,concept=concept,unit=unit,
                         datum=datum,placement=placement,date=d,value=v,n=n,time_basis=basis,
                         role=role,source_task=task["task_id"]))
    if kind=="coops":
        product=task["product"];concept,unit,_=COOPS[product]
        v=coops_rows(json.loads(raw),sid,product,start,end)
        for d,(x,n) in daily(v,144).items():
            add("NOAA-COOPS-"+sid,concept,unit,"MSL" if product=="water_level" else "","",d,x,n)
    elif kind=="ndbc":
        groups=ndbc_rows(raw,year)
        codes=("WTMP","WVHT") if sid=="42095" else CORE_MET
        if any(not start<=t.date().isoformat()<=end for vs in groups.values() for t,_ in vs):
            raise ValueError("NDBC monthly archive date mismatch")
        for code in codes:
            concept,unit,*_=NDBC[code]
            for d,(x,n) in daily(groups.get(code,[]),18).items():
                add("NOAA-NDBC-"+sid,concept,unit,"","",d,x,n)
    elif kind=="bay":
        meta,groups=ocean_netcdf(raw,sid,year=year)
        site="NOAA-NDBC_OCEAN-"+sid
        # Preserve the exact previously observed reported depth, do not choose
        # a stratum on future data or interpret the depth reference as verified.
        reference=inventory[site]
        if abs(meta["latitude"]-float(reference["latitude"]))>.01 or abs(meta["longitude"]-float(reference["longitude"]))>.01:
            raise ValueError("bay station coordinate drift")
        depth=1.5
        if depth in groups:
            for concept,values in groups[depth].items():
                for d,(x,n) in daily(values,18).items():
                    add(site,concept,"psu" if concept=="salinity" else "degC","","reported 1.5 m; reference unverified",d,x,n)
    elif kind=="reef":
        groups=reef_rows(raw,year=year)
        for name,values in groups.items():
            site="USGS-CREST-"+name.upper().replace(" ","-")
            for row in reef_daily(site,values):
                add(site,"water_temperature","degC","","reported site depth "+str(REEFS[name][3])+" ft; not verified sensor depth",
                    row["date"],row["water_temperature"],row["n_water_temperature"])
    elif kind=="weather":
        for d,row in weather_rows(json.loads(raw),start,end,sid).items():
            for concept,x in row.items():
                add("NOAA-NCEI-"+sid,concept,WEATHER_UNITS[concept],"","",d,x,1,"source_local_day_label_lag_at_least_2")
    else:raise ValueError("unknown archive kind")
    return rows


def execute_task(p,task,cache,inventory,reef_digest):
    p.mkdir(parents=True)
    try:
        raw,m=cache.read(task["url"],reef_digest if task["kind"]=="reef" else None)
    except AcquisitionError as exc:
        if not str(exc).startswith("HTTP 404 "):raise
        emit(p/"daily.csv",[],FIELDS)
        save(p/"manifest.json",dict(task=task,status="archive_route_404",observed_values=0,raw=None))
        return
    rows=task_rows(task,raw,inventory)
    emit(p/"daily.csv",rows,FIELDS)
    save(p/"manifest.json",dict(task=task,status="observed" if rows else "no_accepted_daily_values",
                               observed_values=len(rows),raw=m))


def consolidate(p,root,series,stages,paths,priorities):
    p.mkdir(parents=True)
    rows=[];seen=set()
    def push(r):
        key=(r["site_id"],r["concept"],r["date"])
        if key in seen:raise ValueError("duplicate site/concept/date "+str(key))
        seen.add(key);rows.append(r)
    # Reuse existing immutable QA panels rather than reacquiring 2025 marine,
    # 2024 Florida Bay/reef or 2026 USGS observations.
    for s in series.values():
        for d,v in sorted(s.values.items()):
            role="development_m13_exposed"
            push(dict(site_id=s.site,region=s.region,environment=s.environment,concept=s.concept,
                      unit=s.unit,datum=s.datum,placement=s.placement,date=d.isoformat(),value=v,n="",
                      time_basis="UTC",role=role,source_task="reused_m13:"+s.path))
    status=[]
    for t,path in paths:
        m=json_at(path/"manifest.json")
        if m["task"]!=t:raise ValueError("task manifest mismatch")
        with (path/"daily.csv").open(encoding="utf-8",newline="") as f:
            rr=list(csv.DictReader(f))
        if len(rr)!=m["observed_values"]:raise ValueError("task count mismatch")
        for r in rr:push(r)
        status.append(dict(task_id=t["task_id"],kind=t["kind"],year=t["year"],status=m["status"],observed_values=len(rr),
                           url=t["url"],raw_sha256=m["raw"]["sha256"] if m["raw"] else ""))
    # Output values separately; reserved marine data is not access-controlled
    # and must not be read by future feature/parameter selection.
    rows.sort(key=lambda r:(r["site_id"],r["concept"],r["date"]))
    dev=[r for r in rows if r["role"]!="reserved_marine_candidate"]
    hold=[r for r in rows if r["role"]=="reserved_marine_candidate"]
    emit(p/"development_daily.csv",dev,FIELDS)
    emit(p/"reserved_marine_daily.csv",hold,FIELDS)
    emit(p/"task_status.csv",status,"task_id kind year status observed_values url raw_sha256".split())
    buckets=defaultdict(set)
    for r in rows:buckets[r["site_id"],r["concept"],r["date"][:4],r["role"],r["time_basis"]].add(date.fromisoformat(r["date"]))
    expected=defaultdict(set)
    for t,_ in paths:
        kind,sid,year=t["kind"],t["sid"],t["year"]
        basis="source_local_day_label_lag_at_least_2" if kind=="weather" else "UTC"
        if kind=="coops": pairs=[("NOAA-COOPS-"+sid,COOPS[t["product"]][0])]
        elif kind=="ndbc": pairs=[("NOAA-NDBC-"+sid,NDBC[x][0]) for x in (("WTMP","WVHT") if sid=="42095" else CORE_MET)]
        elif kind=="bay": pairs=[("NOAA-NDBC_OCEAN-"+sid,x) for x in ("salinity","water_temperature")]
        elif kind=="reef": pairs=[("USGS-CREST-"+x.upper().replace(" ","-"),"water_temperature") for x in REEFS]
        else: pairs=[("NOAA-NCEI-"+sid,x) for x in WEATHER]
        start,end=date.fromisoformat(t["start"]),date.fromisoformat(t["end"])
        for site,concept in pairs:
            key=(site,concept,str(year),ROLES[year],basis)
            expected[key].update(start+DAY*i for i in range((end-start).days+1))
            buckets.setdefault(key,set())
    coverage=[]
    for (site,concept,year,role,basis),days in sorted(buckets.items()):
        requested=expected.get((site,concept,year,role,basis))
        coverage.append(dict(site_id=site,concept=concept,year=year,role=role,time_basis=basis,
                             observed_days=len(days),consecutive_pairs=sum(d-DAY in days for d in days),
                             first_day=min(days) if days else "",last_day=max(days) if days else "",
                             requested_days=len(requested) if requested is not None else "",
                             missing_requested_days=len(requested-days) if requested is not None else ""))
    emit(p/"coverage.csv",coverage,"site_id concept year role time_basis observed_days consecutive_pairs first_day last_day requested_days missing_requested_days".split())
    a=Snapshot(root)
    m=a.json(M13+"/manifest.json")
    plans=a.json(M13+"/frozen_plan.json",m["outputs"]["frozen_plan.json"])
    dates_by_key=defaultdict(set)
    for r in rows:
        if r["time_basis"]=="UTC":
            dates_by_key[r["site_id"]+"|"+r["concept"]].add(date.fromisoformat(r["date"]))
    overlap=[]
    for f in priorities:
        match=[v for v in plans if v["window"]==f["window"] and v["target"]==f["target"]]
        if len(match)!=1:raise ValueError("priority plan mismatch")
        plan=match[0]
        for year in YEARS:
            start=date(year,1,1);end=date(year,10,31) if year==2026 else date(year,12,31)
            target=dates_by_key[f["target"]]
            possible={d for d in target if start<d<=end and d-DAY in target}
            features=[tuple(x) for x in plan["local"]]+[tuple(x["feature"]) for x in plan["external"]]
            common=set(possible)
            for key,lag,mode in features:
                v=dates_by_key[key]
                common={d for d in common if d-DAY*lag>=start and d-DAY*lag in v and
                        (mode!="change" or (d-DAY*(lag+1)>=start and d-DAY*(lag+1) in v))}
            overlap.append(dict(window=f["window"],target=f["target"],year=year,
                                observed_target_pairs=len(possible),matched_frozen_feature_pairs=len(common),
                                candidate_independent_period=year==2026 and f["window"]=="2025_marine_met",
                                status="coverage_only_not_skill"))
    emit(p/"priority_temporal_readiness.csv",overlap,"window target year observed_target_pairs matched_frozen_feature_pairs candidate_independent_period status".split())
    save(p/"manifest.json",dict(protocol=PROTOCOL,development_values=len(dev),reserved_values=len(hold),
          observed_tasks=sum(x["status"]=="observed" for x in status),unavailable_tasks=sum(x["status"]!="observed" for x in status),
          tasks=len(status),models_trained=0,holdout_values_used_for_model_selection=False,raw_usgs_reverified=False))
    return len(dev),len(hold)


def run(root,out,raw,old_raw,execute=False,resume=False,offline=False,fetch=None):
    root,out,raw,old_raw=map(lambda p:Path(p).resolve(),(root,out,raw,old_raw))
    if (not out.is_relative_to(root/"data/m14") or out==root/"data/m14" or
        raw.parent!=root/"data/raw" or not raw.name.startswith("m14_") or
        raw==old_raw or raw.is_relative_to(old_raw) or old_raw.is_relative_to(raw)):
        raise ValueError("use separate M14 output and raw roots")
    tasks=make_plan()
    # All observed values used from the earlier source must still match
    # the committed M13 alignment; verify without any agency calls.
    from .m13_coupling import load_alignment
    series,lineage=load_alignment(root,root/"data/m13/alignment_v1")
    prior=Snapshot(root)
    old=prior.json(M12+"/checkpoint.json")
    reef=prior.json(M12+"/"+old["stages"]["reef"]["path"]+"/manifest.json",old["stages"]["reef"]["files"]["manifest.json"])
    reef_digest=reef["raw_records"][0]["sha256"]
    config=dict(protocol=PROTOCOL,plan_sha256=hashlib.sha256(json.dumps(tasks,sort_keys=True).encode()).hexdigest(),
                m13_manifest_sha256=sha(root/M13/"manifest.json"),raw_root=str(raw.relative_to(root)),
                old_raw_root=str(old_raw.relative_to(root)) if old_raw.is_relative_to(root) else str(old_raw),
                source_lineage={k:v["sha256"] for k,v in lineage.items()},reef_sha256=reef_digest)
    stages=Stages(out,config,resume)
    ev=stages.run("evidence",lambda p:audit(root,p))
    def plan(p):
        p.mkdir(parents=True)
        save(p/"acquisition_plan.json",tasks)
        # Separate unresolved sources: not fake acquisition tasks.
        emit(p/"deferred_sources.csv",[
             dict(source="USGS Water Data",reason="targeted historical series identity and sensor continuity audit required; no water API calls in this phase"),
             dict(source="Florida Bay 2025–2026",reason="current-year and annual depth-specific schema/coverage not yet verified"),
             dict(source="Reef post-July 2024",reason="CREST V9 ends July 2024; independent new source required"),
             dict(source="DO/nutrients",reason="endpoint observations need cadence and source QA audit")],["source","reason"])
    stages.run("plan",plan,dependencies=("evidence",))
    if not execute:
        return dict(protocol=PROTOCOL,planned_tasks=len(tasks),network_requests=0,stage="plan_only")
    cache=RawCache(raw,old_raw,offline,fetch)
    inventory={}
    for s in series.values():
        inventory[s.site]=dict(region=s.region,environment=s.environment,latitude=s.latitude,longitude=s.longitude)
    paths=[]
    for t in tasks:
        key=t["task_id"]
        p=stages.run(key,lambda p,t=t:execute_task(p,t,cache,inventory,reef_digest),dependencies=("plan",))
        # Revalidate raw even when the stage is reused.
        m=json_at(p/"manifest.json")
        if m["raw"]:
            cache.read(t["url"],m["raw"]["sha256"],allow_fetch=False)
        paths.append((t,p))
    with (ev/"replication_priorities.csv").open(encoding="utf-8",newline="") as f: priorities=list(csv.DictReader(f))
    integ=stages.run("integration",lambda p:consolidate(p,root,series,stages,paths,priorities),
                     dependencies=("evidence","plan",*(t["task_id"] for t in tasks)))
    m=json_at(integ/"manifest.json")
    (out/"INDEX.md").write_text("# M14.1–2 synchronized archive evidence\n\n"+
         "\n".join(f"- {k}: {v}" for k,v in m.items())+
         "\n\n[Evidence registry]("+ev.relative_to(out).as_posix()+"/evidence_registry.csv) · [Coverage]("+integ.relative_to(out).as_posix()+"/coverage.csv) · [Priority readiness]("+integ.relative_to(out).as_posix()+"/priority_temporal_readiness.csv)\n\nReserved marine data are not independently validated until a frozen M14 modeling protocol evaluates them.\n",encoding="utf-8")
    return {**m,"network_requests_this_session":cache.requests}
