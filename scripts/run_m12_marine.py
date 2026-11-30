"""M12: resumable coastal and marine research expansion, external raw archive."""
import argparse
import json
import os
import sys
from collections import defaultdict
from html import escape
from pathlib import Path
from datetime import date,timedelta
from statistics import mean
from math import sqrt
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from southfl.marine_sources import Archive,STATIONS,START,END,acquire_station
from southfl.marine_regional import evaluate_bay
from southfl.regional_pipeline import Stages,sha,save,json_at
from southfl.audit import read_csv
from southfl.net import write_csv
from southfl.fcm_model import fit_preview,NotReadyError
from southfl.environment_regimes import experiment,predict,partitions
from southfl.regional_fcm import paired_block
from southfl.temporal_integrity import verify_historical_hash
from visuals.hierarchy import classify

M11=Path("data/m11/biscayne_v1")
AUDIT=Path("data/m11/regime_audit_v1")
REGIONS=["florida_bay","upper_keys","middle_keys","lower_keys","dry_tortugas"]
# Catalog entries are access leads, never acquired observations.
LEADS=[
 ("NPS","Florida Bay Monitoring Program","https://www.nps.gov/ever/learn/nature/flbaymon.htm","salinity;temperature;water level;rainfall","NDBC ocean archive integrated; full NPS original archive export pending"),
 ("FDEP","Aquatic Preserve continuous monitoring","https://data.florida-seacar.org/programs/details/10004","salinity;temperature;DO;pH;turbidity","15-minute program; agency export adapter pending"),
 ("SFWMD","DBHYDRO","https://sfwmd.gov/science-data/dbhydro","salinity;hydrology;water quality","source-specific export and QA pending"),
 ("FKNMS/FIU","Water Quality Monitoring Project","https://gis.myfwc.com/FKNMS_WQPP/waterqualitymonitoring.htm","nutrients;salinity;DO;chlorophyll","monthly/quarterly surveys; not daily FCM targets"),
 ("NOAA","Sanctuary monitoring programs","https://sanctuaries.noaa.gov/science/monitoring/mi_fknms.html","coral condition;reef temperature;physical monitoring","direct ecological and reef-depth observations not acquired"),
]
def export(p,rows,fields=None):
    write_csv(p,rows,fields or list(dict.fromkeys(k for r in rows for k in r)) or ["status"])

def evaluate(rows,cs):
    try: original=fit_preview(rows,cs)
    except NotReadyError: original=None
    models,preds,corr=experiment(rows,cs,original)
    if original:
        for p in original["predictions"]:
            preds.append(dict(date=p["date"],concept=p["concept"],model="original_self_ar",
                              actual=p["actual"],previous=p["persistence"],prediction=p["self_ar"]))
    return dict(residual=models,original=original),preds

def score(preds):
    groups=defaultdict(list)
    for p in preds: groups[p["site_id"],p["concept"],p["model"]].append(p)
    metrics=[]; paired=[]
    for (site,c,m),rows in sorted(groups.items()):
        errors=[r["prediction"]-r["actual"] for r in rows]
        pm=mean(abs(r["previous"]-r["actual"]) for r in rows)
        mae=mean(map(abs,errors))
        metrics.append(dict(site_id=site,concept=c,unit=rows[0]["unit"],model=m,n=len(rows),
                           mae=mae,rmse=sqrt(mean(e*e for e in errors)),persistence_mae=pm,delta_mae=mae-pm))
        for b in ("persistence",{"activation_ablation":"original_fcm","residual_blend":"residual_bounded",
                                "residual_no_conductance":"residual_bounded"}.get(m)):
            if not b or b==m or (site,c,b) not in groups: continue
            lookup={r["date"]:r for r in groups[site,c,b]}
            if set(lookup)!={r["date"] for r in rows}: raise ValueError("unmatched contrast")
            prs=[dict(site_id=site,date=r["date"],concept=c,actual=r["actual"],
                      regional_fcm=r["prediction"],persistence=lookup[r["date"]]["prediction"]) for r in rows]
            delta=mean(abs(r["regional_fcm"]-r["actual"])-abs(r["persistence"]-r["actual"]) for r in prs)
            q=dict(site_id=site,concept=c,model=m,baseline=b,n=len(prs),delta_mae=delta,ci_low="",ci_high="")
            try:
                ci=paired_block(prs,"persistence",7,2000); q.update(ci_low=ci["ci_low"],ci_high=ci["ci_high"])
            except ValueError: pass
            paired.append(q)
    return metrics,paired

def previous_registry():
    cp=json_at(M11/"checkpoint.json")
    p=M11/cp["stages"]["integration"]["path"]
    from scripts.run_m11_regime_audit import completed
    if completed(M11,cp,"integration")!=p: raise ValueError("M11 integration missing")
    m=json_at(AUDIT/"manifest.json")
    verify_historical_hash(M11/"checkpoint.json",m["checkpoint_sha256"])
    for f,h in m["outputs_sha256"].items(): verify_historical_hash(AUDIT/f,h)
    reg=read_csv(p/"expert_registry.csv")
    inv={r["site_id"]:r for r in read_csv(AUDIT/"environment_inventory.csv")}
    for r in reg:
        if r["site_id"] in inv:
            i=inv[r["site_id"]]; r.update(environment=i["environment"],environment_evidence=i["environment_evidence"],
                                           sensor_placement=i["salinity_position"]+"/"+i["temperature_position"])
    for site,models in json_at(AUDIT/"models.json").items():
        i=inv[site]
        for k,v in models.items():
            reg.append(dict(expert_id="m11:"+site+":"+k,bundle="m11_residual",site_id=site,region=i["region"],
                            environment=i["environment"],environment_evidence=i["environment_evidence"],
                            kind="residual_component",level="station",concepts=json.dumps(v["concepts"]),
                            status="retrospective_exploratory",source=str(AUDIT/"models.json"),source_selector=json.dumps([site,k]),
                            alias_of=("m11:"+site+":residual_bounded" if k=="residual_no_conductance" and models[k]==models["residual_bounded"] else ""),deployable="False"))
        reg.append(dict(expert_id="m11:"+site+":residual_blend",bundle="m11_residual",site_id=site,region=i["region"],
                        kind="mixture",level="station",concepts=json.dumps(models["residual_bounded"]["concepts"]),
                        status="retrospective_exploratory",source=str(AUDIT/"models.json"),source_selector=json.dumps([site,"residual_bounded"]),deployable="False"))
    return reg,dict(m11_checkpoint_sha256=sha(M11/"checkpoint.json"),m11_registry_sha256=sha(p/"expert_registry.csv"),
                    m11_audit_manifest_sha256=sha(AUDIT/"manifest.json")),p

def run(out,raw,resume=False,offline=False,station_specs=None,archive_factory=Archive,include_usgs=False):
    out,raw=Path(out),Path(raw)
    if raw.resolve().is_relative_to(out.resolve()) or out.resolve().is_relative_to(raw.resolve()):
        raise ValueError("raw and tracked output roots must be separate")
    specs=STATIONS if station_specs is None else station_specs
    prior,lineage,prior_atlas=previous_registry()
    st=Stages(out,dict(protocol="m12_noaa_archive_2025_v1",start=START,end=END,stations=specs,
                       raw_root=str(raw),nps_archive_year=2024,include_usgs=include_usgs,**lineage),resume)
    st.verify_all()
    roots=[]; deps=[]
    for spec in specs:
        key=spec["source"]+"_"+spec["id"]
        def station_stage(p):
            archive=archive_factory(raw,offline=offline)
            report,rows,cs,units=acquire_station(spec,archive)
            p.mkdir(parents=True)
            report["raw_records"]=list(archive.records.values())
            export(p/"daily.csv",rows,["date","site_id",*cs,*["n_"+c for c in cs]])
            preds=[]; models={}
            if report["status"]=="observed_panel":
                try:
                    models,preds=evaluate(rows,cs); report["status"]="evaluated"
                except ValueError as exc:
                    if "insufficient observed chronological pairs" not in str(exc): raise
                    report.update(status="insufficient_pairs",reason=str(exc))
            preds=[dict(site_id=report["site_id"],region=spec["region"],unit=units[r["concept"]],**r) for r in preds]
            save(p/"models.json",models); export(p/"predictions.csv",preds)
            save(p/"manifest.json",report)
            return report
        p=st.run(key,station_stage)
        # Reuse verifies compact files plus the referenced raw bytes; no live calls.
        for m in json_at(p/"manifest.json")["raw_records"]:
            rp=raw/m["cache_key"]
            if json_at(rp/"manifest.json")!=m or sha(rp/"response.bin")!=m["sha256"]:
                raise ValueError("external raw archive drift")
        roots.append(p); deps.append(key)
    usgs_compact=None
    if include_usgs:
        from southfl.m12_estuary import prepare,execute,compact
        from southfl.net import monitor_usgs
        excluded={r["site_id"] for r in prior}
        with monitor_usgs(raw/"usgs_quota.jsonl"):
            prepared=st.run("usgs_location_screen",lambda p:prepare(p,raw,M11,excluded,offline))
            for a in json_at(prepared/"manifest.json")["raw_records"]:
                rp=raw/"location_metadata"/a["cache_key"]
                if sha(rp/"response.bin")!=a["sha256"]: raise ValueError("USGS metadata archive drift")
            if json_at(prepared/"manifest.json")["n_source_typed_estuary"]:
                ext,final=execute(prepared,raw,excluded,offline)
                usgs_compact=st.run("usgs_evidence",lambda p:compact(p,ext,final),dependencies=["usgs_location_screen"])
                deps.append("usgs_evidence")
            deps.append("usgs_location_screen")
    def integrate(p):
        p.mkdir(parents=True)
        inventory=[]; preds=[]; registry=list(prior); cov=[]; raw_records={}; bay=[]
        for r in roots:
            m=json_at(r/"manifest.json"); s=m["station"]; site=m["site_id"]
            if s["source"]=="ndbc_ocean": bay.append((m,read_csv(r/"daily.csv")))
            inventory.append(dict(site_id=site,source=s["source"],year=s.get("year",2025),region=s["region"],environment=s["environment"],
                                  status=m["status"],complete_days=m.get("complete_days",0),
                                  concepts=";".join(m.get("concepts",[])),pooling="not_authorized",
                                  pilot=json.dumps(m.get("pilot_complete_days",{})),metadata=json.dumps(m.get("metadata",{}))))
            for a in m["raw_records"]: raw_records[a["cache_key"]]=a
            rows=read_csv(r/"predictions.csv")
            for x in rows:
                if "prediction" not in x: continue
                preds.append({**x,**{k:float(x[k]) for k in ("actual","previous","prediction")}})
            models=json_at(r/"models.json")
            for k,v in models.get("residual",{}).items():
                registry.append(dict(expert_id="m12:"+site+":"+k,bundle="m12_marine",site_id=site,region=s["region"],
                     environment=s["environment"],kind="residual_component",level="station",concepts=json.dumps(v["concepts"]),
                     status="retrospective_station_fit",source=str(r/"models.json"),source_selector=json.dumps(["residual",k]),
                     alias_of=("m12:"+site+":residual_bounded" if k=="residual_no_conductance" and v==models["residual"]["residual_bounded"] else ""),deployable="False"))
            if models:
                for k,kind,selector in (("persistence","persistence",[]),("residual_blend","mixture",["residual","residual_bounded"])):
                    registry.append(dict(expert_id="m12:"+site+":"+k,bundle="m12_marine",site_id=site,region=s["region"],
                         environment=s["environment"],kind=kind,level="station",concepts=json.dumps(m["concepts"]),
                         status="retrospective_policy",source=str(r/"models.json"),source_selector=json.dumps(selector),deployable="False"))
                if models.get("original"):
                    registry.append(dict(expert_id="m12:"+site+":original_fcm",bundle="m12_marine",site_id=site,region=s["region"],
                        environment=s["environment"],kind="station_fcm",level="station",concepts=json.dumps(m["concepts"]),
                        status="retrospective_station_fit",source=str(r/"models.json"),source_selector=json.dumps(["original"]),deployable="False"))
            for c in m.get("concepts",[]):
                cat,sub=classify(c)
                if c in ("air_temperature","air_pressure"): cat,sub="oceanography","meteorological_forcing"
                cov.append(dict(site_id=site,region=s["region"],environment=s["environment"],concept=c,category=cat,
                                subcategory=sub,status=m["status"],regional_pooling=False))
        regional,regional_predictions,regional_audit=evaluate_bay(bay)
        for row in inventory:
            if row["site_id"] in regional: row["pooling"]="same_program_reported_depth_research_fold"
        for row in cov:
            if row["site_id"] in regional: row["regional_pooling"]=True
        save(p/"bay_fold_models.json",regional)
        export(p/"bay_cohort_audit.csv",regional_audit,["site_id","depth_m","status","shared_test_dates"])
        export(p/"bay_predictions.csv",regional_predictions)
        bm,bp=score(regional_predictions)
        export(p/"bay_metrics.csv",bm); export(p/"bay_paired_comparisons.csv",bp)
        for site,bundle in regional.items():
            # Register actual model artifacts, not a new cross-region gate.
            for k in ("residual_regional","residual_local","residual_unbounded","level","zero_shot_gate","adapted_gate"):
                registry.append(dict(expert_id="m12:bay:"+site+":"+k,bundle="m12_nps_regional",site_id=site,
                    region="florida_bay",environment="nps_bay_monitoring",kind="mixture" if k.endswith("gate") else "regional_fold_component",
                    level="regional",concepts=json.dumps(["salinity","water_temperature"]),
                    status="retrospective_fold_evidence",source=str(p/"bay_fold_models.json"),
                    source_selector=json.dumps([site,"residual",k]),deployable="False"))
        usgs_folds=0; usgs_registry=0; usgs_sites=0
        if usgs_compact:
            for x in read_csv(usgs_compact/"integration"/"expert_registry.csv"):
                if x["bundle"]=="m10_west": continue
                x.update(bundle="m12_usgs_"+x["bundle"],environment="estuary",environment_evidence="source_type")
                registry.append(x); usgs_registry+=1
            for a in usgs_compact.glob("*_atlas/manifest.json"):
                am=json_at(a); usgs_folds+=am["n_regional_holdout_folds"]; usgs_sites+=am["n_observed_stations"]
        if len({x["expert_id"] for x in registry})!=len(registry): raise ValueError("duplicate expert IDs")
        metrics,paired=score(preds)
        export(p/"expert_registry.csv",registry); export(p/"station_inventory.csv",inventory)
        export(p/"concept_coverage.csv",cov); export(p/"metrics.csv",metrics); export(p/"paired_comparisons.csv",paired)
        export(p/"source_leads.csv",[dict(agency=a,program=b,url=c,concepts=d,status=e) for a,b,c,d,e in LEADS])
        save(p/"raw_manifest.json",dict(records=list(raw_records.values()),raw_root=str(raw),total_bytes=sum(x["bytes"] for x in raw_records.values())))
        def table(headers,rows):
            return "<table><tr>"+"".join("<th>"+escape(str(h))+"</th>" for h in headers)+"</tr>"+"".join("<tr>"+"".join("<td>"+escape(str(v))+"</td>" for v in row)+"</tr>" for row in rows)+"</table>"
        html=["<!doctype html><html lang='en'><meta charset='utf-8'><title>M12 marine evidence</title>",
              "<style>body{font:15px system-ui;margin:32px;color:#18324b}td,th{padding:8px;border:1px solid #abc}table{border-collapse:collapse}</style>",
              "<h1>M12 — coastal and marine evidence</h1><p>Station-local and eligible bay regional retrospective research; no cross-site physical connectivity or reef health inference.</p>",
              '<p><a href="'+escape(Path(os.path.relpath(prior_atlas/"atlas.html",p)).as_posix(),quote=True)+'">M10/M11 atlas</a> · <a href="expert_registry.csv">Integrated registry</a> · <a href="source_leads.csv">Outstanding source programs</a> · <a href="bay_cohort_audit.csv">NPS bay readiness</a> · <a href="bay_metrics.csv">NPS regional metrics</a></p>',
              table(["Site","Region","Environment","Status","Complete days"],[[x[k] for k in ("site_id","region","environment","status","complete_days")] for x in inventory]),
              "<h2>Native-unit matched performance</h2>",table(["Site","Concept","Unit","Model","MAE","Persistence MAE"],[[x[k] for k in ("site_id","concept","unit","model","mae","persistence_mae")] for x in metrics]),"</html>"]
        (p/"atlas.html").write_text("\n".join(html),encoding="utf-8")
        if usgs_compact:
            export(p/"usgs_regional_policy_metrics.csv",[x for x in read_csv(usgs_compact/"integration"/"regional_policy_metrics.csv") if x["bundle"]!="m10_west"],["bundle","concept","policy","scope","mae","persistence_mae"])
            # Link to a compact local registry instead of external HTML links.
            html.insert(-1,'<p><a href="'+escape(Path(os.path.relpath(usgs_compact/"integration"/"expert_registry.csv",p)).as_posix(),quote=True)+'">USGS estuary evidence registry</a></p>')
            (p/"atlas.html").write_text("\n".join(html),encoding="utf-8")
        report=dict(n_candidates=len(inventory),n_evaluated=sum(x["status"]=="evaluated" for x in inventory),
                    n_registry_entries=len(registry),n_marine_registry_entries=sum(x.get("bundle")=="m12_marine" for x in registry),
                    n_predictions=len(preds),n_metrics=len(metrics),n_regional_fits=usgs_folds+len(regional),n_nps_regional_folds=len(regional),n_usgs_regional_folds=usgs_folds,n_bay_prediction_rows=len(regional_predictions),n_usgs_registry_entries=usgs_registry,n_usgs_observed_sites=usgs_sites,
                    no_deployment=True,physical_connectivity_verified=False,historical_depth_verified=False,
                    test_based_selection=False,source_lineage=lineage,raw_bytes=sum(x["bytes"] for x in raw_records.values()),
                    outputs_sha256={f.name:sha(f) for f in p.iterdir() if f.is_file()})
        save(p/"manifest.json",report)
        return report
    p=st.run("integration",integrate,dependencies=deps)
    report=json_at(p/"manifest.json")
    lines=["# M12 — NOAA coastal and marine archive expansion","",f"{report['n_evaluated']} evaluated NOAA sites of {report['n_candidates']} candidates; {report['n_registry_entries']} registry entries.",
           f"{report['n_predictions']} NOAA station prediction rows; {report['n_metrics']} station metrics; {report['n_nps_regional_folds']} NPS and {report['n_usgs_regional_folds']} USGS regional holdout folds; {report['n_usgs_observed_sites']} USGS observed sites.",
           "2025 NOAA physical stations and separate 2024 NPS bay archive. Not coral-health forecasts; exact depth reference/site equivalence not verified.",
           "",f"[Evidence atlas]({(p/'atlas.html').relative_to(out).as_posix()})","",
           "Full original NPS export, FDEP/SFWMD and direct ecological sources remain cataloged leads."]
    (out/"INDEX.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    return report

def infer(out,site,target_date,concept,policy):
    """Archive-only replay of evaluated NOAA or M11 residual experts."""
    if policy not in ("persistence","residual_bounded","residual_unbounded","residual_no_conductance","residual_blend"):
        raise ValueError("unknown archive-only residual policy")
    out=Path(out)
    from scripts.run_m11_regime_audit import completed
    if site.startswith("NOAA-"):
        state=json_at(out/"checkpoint.json")
        matches=[(k,out/v["path"]) for k,v in state["stages"].items()
                 if v["status"]=="complete" and k.startswith(("coops_","ndbc_")) and
                 json_at(out/v["path"]/"manifest.json")["site_id"]==site]
        if len(matches)!=1: raise ValueError("unknown NOAA station")
        key,p=matches[0]
        completed(out,state,key)
        m=json_at(p/"manifest.json"); rows=read_csv(p/"daily.csv")
        models=json_at(p/"models.json").get("residual",{}); units=m.get("units",{})
    else:
        previous_registry()
        state=json_at(M11/"checkpoint.json")
        p=completed(M11,state,site.replace("-","_")+"_daily")
        if p is None: raise ValueError("unknown M11 residual station")
        rows=read_csv(p/("m11_"+site.replace("-","_")+".csv"))
        models=json_at(AUDIT/"models.json")[site]
        ready=read_csv(p/"panel_readiness.csv")[0]
        units=dict(x.split("=",1) for x in ready["concept_units"].split(";"))
    if not models: raise ValueError("no evaluated residual model")
    m=models["residual_bounded" if policy in ("persistence","residual_blend") else policy]
    cs=m["concepts"]
    if concept not in cs: raise ValueError("unknown concept")
    d=date.fromisoformat(target_date); previous=(d-timedelta(days=1)).isoformat()
    if not m["validation_end"]<target_date<=max(r["date"] for r in rows):
        raise ValueError("outside archived holdout window")
    state=next((r for r in rows if r["date"]==previous),None)
    if state is None: raise ValueError("missing previous-day observation; abstain")
    x=[float(state[c]) for c in cs]; j=cs.index(concept)
    v=x if policy=="persistence" else predict(m,x,policy=="residual_blend")
    return dict(site_id=site,date=target_date,state_date=previous,concept=concept,unit=units[concept],
                policy=policy,prediction=v[j],persistence=x[j],research_only=True,as_issued_verified=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,default=Path("data/m12/marine_v1"))
    p.add_argument("--raw",type=Path,default=Path("data/raw/m12_noaa_v1"))
    p.add_argument("--execute",action="store_true"); p.add_argument("--resume",action="store_true")
    p.add_argument("--include-usgs",action="store_true",help="Also run bounded USGS estuary replication using existing M11 inventory")
    p.add_argument("--offline",action="store_true",help="Require all external raw responses already cached")
    p.add_argument("--query",nargs=3,metavar=("SITE","DATE","CONCEPT"))
    p.add_argument("--policy",default="persistence")
    a=p.parse_args()
    if a.query:
        print(json.dumps(infer(a.out,*a.query,a.policy),indent=2)); return
    if not a.execute and not a.offline:
        print(json.dumps(dict(start=START,end=END,candidates=STATIONS),indent=2)); return
    r=run(a.out,a.raw,a.resume,a.offline,include_usgs=a.include_usgs)
    print(json.dumps(r,indent=2))
if __name__=="__main__": main()
