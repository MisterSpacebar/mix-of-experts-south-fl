"""M12.7: recover missing marine scopes without rerunning M12 or USGS."""
import argparse
import json
import os
import sys
from pathlib import Path
from html import escape
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from southfl.marine_sources import Archive,STATIONS
from southfl.marine_recovery import (ocean_url,ocean_netcdf,bay_panel,met_panel,
    REEFS,REEF_URL,REEF_METADATA,reef_download,reef_rows,reef_daily)
from southfl.reef_baselines import reef_experiment
from southfl.marine_regional import evaluate_bay
from southfl.regional_pipeline import Stages,sha,json_at,save
from southfl.audit import read_csv
from southfl.net import AcquisitionError
from scripts.run_m11_regime_audit import completed
from scripts.run_m12_marine import export,evaluate,score

OLD=Path("data/m12/marine_v1")
MET=["LONF1","SANF1","SMKF1"]
BAY=[s for s in STATIONS if s["source"]=="ndbc_ocean"]
MET_CONCEPTS=["air_temperature","air_pressure","wind_speed"]
MET_UNITS={"air_temperature":"degC","air_pressure":"hPa","wind_speed":"m/s"}

def source_state(old):
    cp=json_at(old/"checkpoint.json")
    final=completed(old,cp,"integration")
    if final is None: raise ValueError("completed M12 integration required")
    if cp["config"]["protocol"]!="m12_noaa_archive_2025_v1": raise ValueError("unexpected M12 protocol")
    return cp,final

def verify_record(root,m):
    p=root/m["cache_key"]
    if json_at(p/"manifest.json")!=m or sha(p/"response.bin")!=m["sha256"]:
        raise ValueError("raw archive drift: "+m["cache_key"])

def fit_station(p,record,rows,cs,units):
    p.mkdir(parents=True,exist_ok=True)
    models={}; preds=[]
    if rows:
        try:
            models,preds=evaluate(rows,cs)
            record["status"]="evaluated"
        except ValueError as exc:
            if "insufficient observed chronological pairs" not in str(exc): raise
            record.update(status="insufficient_pairs",reason=str(exc))
    record.update(complete_days=len(rows),concepts=cs,units=units)
    preds=[dict(site_id=record["site_id"],region=record["station"]["region"],unit=units[x["concept"]],**x) for x in preds]
    export(p/"daily.csv",rows,["date","site_id",*cs,*["n_"+c for c in cs]])
    export(p/"predictions.csv",preds)
    save(p/"models.json",models); save(p/"manifest.json",record)

def run(out,raw,old=OLD,old_raw=Path("data/raw/m12_noaa_v1"),resume=False,offline=False,
        archive_factory=Archive):
    out,raw,old,old_raw=map(Path,(out,raw,old,old_raw))
    paths=[p.resolve() for p in (out,raw,old,old_raw)]
    if any(a.is_relative_to(b) or b.is_relative_to(a) for i,a in enumerate(paths) for b in paths[i+1:]):
        raise ValueError("M12, recovery outputs and both raw roots must be separate")
    cp,prior=source_state(old)
    if not old_raw.is_dir(): raise ValueError("M12 raw archive unavailable; restore the original external cache")
    frozen=dict(protocol="m12_7_recovery_v1",old_checkpoint_sha256=sha(old/"checkpoint.json"),
                old_registry_sha256=sha(prior/"expert_registry.csv"),raw_root=raw.as_posix(),
                old_raw_root=old_raw.as_posix(),bay_year=2024,met_year=2025,
                reef_version=9,reef_model_window=["2024-01-01","2024-05-31"])
    st=Stages(out,frozen,resume); st.verify_all()
    roots=[]; keys=[]
    for sid in MET:
        key="met_"+sid
        spec=next(s for s in STATIONS if s["source"]=="ndbc" and s["id"]==sid)
        orig=completed(old,cp,"ndbc_"+sid)
        if orig is None: raise ValueError("missing original NDBC stage")
        m=json_at(orig/"manifest.json")
        expected="https://www.ndbc.noaa.gov/data/historical/stdmet/"+sid.lower()+"h2025.txt.gz"
        matching=[a for a in m["raw_records"] if a["url"]==expected]
        if len(matching)!=1: raise ValueError("missing certified NDBC annual archive: "+sid)
        a=matching[0]; verify_record(old_raw,a)
        def met_stage(p):
            site=m["site_id"]
            rows,coverage=met_panel((old_raw/a["cache_key"]/"response.bin").read_bytes(),site)
            record=dict(site_id=site,station={**spec,"environment":"meteorological_platform"},
                        metadata=m["metadata"],status="insufficient_pairs",coverage=coverage,
                        raw_records=[a],raw_namespace="m12",regional_pooling_authorized=False,
                        selection="fixed meteorological concepts, full 2025 observed dates")
            fit_station(p,record,rows,MET_CONCEPTS,MET_UNITS)
            return True
        p=st.run(key,met_stage); roots.append(p); keys.append(key)
    for spec in BAY:
        sid=spec["id"]; key="bay_"+sid
        orig=completed(old,cp,"ndbc_ocean_"+sid)
        if orig is None: raise ValueError("missing original bay stage")
        prior_meta=json_at(orig/"manifest.json").get("metadata",{})
        def bay_stage(p):
            arc=archive_factory(raw,offline=offline)
            url=ocean_url(sid); site="NOAA-NDBC_OCEAN-"+sid
            record=dict(site_id=site,station=spec,status="annual_archive_not_found",
                        raw_namespace="recovery",source_url=url,regional_pooling_authorized=False)
            try:
                payload=arc.read(url,bytes)
            except AcquisitionError as exc:
                if not str(exc).startswith("HTTP 404 "): raise
                record.update(raw_records=[],metadata=prior_meta)
                fit_station(p,record,[],[],{})
                return True
            meta,groups=ocean_netcdf(payload,sid)
            # Original source location was verified by M12. Reject large coordinate drift.
            if prior_meta and (abs(meta["latitude"]-prior_meta["latitude"])>.02 or abs(meta["longitude"]-prior_meta["longitude"])>.02):
                raise ValueError("historical station coordinates disagree")
            rows,depth,coverage=bay_panel(meta,groups,site)
            meta["archive_reported_depth_m"]=depth
            record.update(metadata=meta,status="insufficient_train_coverage",depth_coverage=coverage,
                          raw_records=list(arc.records.values()),
                          selection="fixed training-window joint coverage; unknown depth is local only")
            cs=["salinity","water_temperature"] if rows else []
            fit_station(p,record,rows,cs,{"salinity":"psu","water_temperature":"degC"} if rows else {})
            return True
        p=st.run(key,bay_stage); roots.append(p); keys.append(key)
    def reef_stage(p):
        arc=archive_factory(raw,fetch=reef_download,offline=offline)
        data=reef_rows(arc.read(REEF_URL,bytes))
        p.mkdir(parents=True)
        inventory=[]; preds=[]; models={}; all_rows=[]
        for label,(region,lat,lon,feet) in REEFS.items():
            site="USGS-CREST-"+label.upper().replace(" ","-")
            rows=reef_daily(site,data[label]); model,pr=reef_experiment(rows)
            all_rows.extend(rows)
            if model: models[site]=model
            preds.extend(dict(site_id=site,region=region,unit="degC",**x) for x in pr)
            inventory.append(dict(site_id=site,source_column=label,region=region,environment="in_situ_reef",
                latitude=lat,longitude=lon,reported_site_depth_ft=feet,
                complete_days=len(rows),status="evaluated" if model else ("observed_only" if rows else "no_2024_complete_days"),
                samples_ge_30=sum(r["samples_ge_30"] for r in rows),
                samples_ge_31=sum(r["samples_ge_31"] for r in rows),
                samples_ge_32=sum(r["samples_ge_32"] for r in rows)))
        export(p/"daily.csv",all_rows); export(p/"predictions.csv",preds)
        export(p/"inventory.csv",inventory); save(p/"models.json",models)
        save(p/"manifest.json",dict(source=REEF_URL,metadata=REEF_METADATA,doi="10.5066/F71C1TZK",
            raw_records=list(arc.records.values()),raw_namespace="recovery",time_basis="fixed GMT-04 converted to UTC",
            thermal_counts_only=True,coral_health_inferred=False))
        return True
    rp=st.run("reef",reef_stage); keys.append("reef")
    for p in roots+[rp]:
        m=json_at(p/"manifest.json")
        for a in m["raw_records"]: verify_record(old_raw if m["raw_namespace"]=="m12" else raw,a)
    def integrate(p):
        p.mkdir(parents=True)
        reg=read_csv(prior/"expert_registry.csv"); inventory=[]; preds=[]; bay=[]
        old_count=len(reg)
        def register(site,region,env,kind,name,cs,model_path,selector,alias=""):
            reg.append(dict(expert_id="m12.7:"+site+":"+name,bundle="m12_7_recovery",site_id=site,
                region=region,environment=env,kind=kind,level="station",concepts=json.dumps(cs),
                status="retrospective_recovery",source=model_path.as_posix(),source_selector=json.dumps(selector),
                alias_of=alias,deployable="False"))
        def predictions(path):
            return [{**r,**{k:float(r[k]) for k in ("actual","previous","prediction")}}
                    for r in read_csv(path) if "prediction" in r]
        for d in roots:
            m=json_at(d/"manifest.json"); s=m["station"]; site=m["site_id"]; cs=m["concepts"]
            if s["source"]=="ndbc_ocean": bay.append((m,read_csv(d/"daily.csv")))
            inventory.append(dict(site_id=site,region=s["region"],environment=s["environment"],
                status=m["status"],complete_days=m["complete_days"],concepts=";".join(cs),
                reported_depth_m=m.get("metadata",{}).get("archive_reported_depth_m")))
            preds.extend(predictions(d/"predictions.csv"))
            models=json_at(d/"models.json")
            for k,v in models.get("residual",{}).items():
                alias="m12.7:"+site+":residual_bounded" if k=="residual_no_conductance" and v==models["residual"]["residual_bounded"] else ""
                register(site,s["region"],s["environment"],"residual_component",k,cs,d/"models.json",["residual",k],alias)
            if models:
                for k,kind,sel in (("persistence","persistence",[]),("residual_blend","mixture",["residual","residual_bounded"])):
                    register(site,s["region"],s["environment"],kind,k,cs,d/"models.json",sel)
                if models.get("original"):
                    register(site,s["region"],s["environment"],"station_fcm","original_fcm",cs,d/"models.json",["original"])
        reef_inv=read_csv(rp/"inventory.csv")
        reef_models=json_at(rp/"models.json")
        preds.extend(predictions(rp/"predictions.csv"))
        for r in reef_inv:
            site=r["site_id"]
            if site not in reef_models: continue
            for k in ("persistence","self_ar","ar_blend"):
                register(site,r["region"],r["environment"],"univariate_policy",k,["water_temperature"],
                         rp/"models.json",[site])
        fitted,bpred,baudit=evaluate_bay(bay)
        for site,f in fitted.items():
            for k in ("residual_regional","residual_local","residual_unbounded","level","zero_shot_gate","adapted_gate"):
                register(site,"florida_bay","nps_bay_monitoring","mixture" if k.endswith("gate") else "regional_fold_component",
                         "bay_"+k,["salinity","water_temperature"],p/"bay_fold_models.json",[site,"residual",k])
                reg[-1]["level"]="regional"
        if len(reg)!=len({r["expert_id"] for r in reg}): raise ValueError("duplicate registry identity")
        m,paired=score(preds); bm,bp=score(bpred)
        for row in inventory:
            row["regional_pooling"]="same_program_reported_depth_research_fold" if row["site_id"] in fitted else "not_authorized"
        for name,data in (("station_inventory.csv",inventory),("reef_inventory.csv",reef_inv),("expert_registry.csv",reg),
                          ("predictions.csv",preds),("metrics.csv",m),("paired_comparisons.csv",paired),
                          ("bay_cohort_audit.csv",baudit),("bay_predictions.csv",bpred),("bay_metrics.csv",bm),
                          ("bay_paired_comparisons.csv",bp)):
            export(p/name,data)
        save(p/"bay_fold_models.json",fitted)
        raw_records={}
        for r in roots+[rp]:
            m0=json_at(r/"manifest.json")
            for a in m0["raw_records"]: raw_records[m0["raw_namespace"]+":"+a["cache_key"]]=dict(a,namespace=m0["raw_namespace"])
        save(p/"raw_manifest.json",dict(records=list(raw_records.values()),
             new_raw_bytes=sum(a["bytes"] for a in raw_records.values() if a["namespace"]=="recovery"),
             reused_raw_bytes=sum(a["bytes"] for a in raw_records.values() if a["namespace"]=="m12")))
        # Retain all prior entries verbatim, explicit new scopes and original atlas link.
        def table(rows,fields):
            return "<table><tr>"+"".join("<th>"+escape(k)+"</th>" for k in fields)+"</tr>"+"".join("<tr>"+"".join("<td>"+escape(str(r.get(k,"")))+"</td>" for k in fields)+"</tr>" for r in rows)+"</table>"
        link=Path(os.path.relpath(prior/"atlas.html",p)).as_posix()
        html=["<!doctype html><html lang='en'><meta charset='utf-8'><title>M12.7 recovery</title>",
              "<style>body{font:15px system-ui;margin:32px;color:#18324b}td,th{padding:8px;border:1px solid #abc}table{border-collapse:collapse}</style>",
              "<h1>M12.7 — Bay, meteorology and reef evidence</h1>",
              '<p><a href="'+escape(link,quote=True)+'">Original M12 atlas</a> · <a href="expert_registry.csv">Integrated registry</a> · <a href="metrics.csv">Station metrics</a> · <a href="bay_metrics.csv">Regional metrics</a></p>',
              table(inventory,["site_id","region","environment","status","complete_days","reported_depth_m"]),
              "<h2>In-situ reef temperatures — not coral health or bleaching predictions</h2>",
              table(reef_inv,["site_id","region","status","complete_days","reported_site_depth_ft"]),
              "<h2>Bay cohort readiness</h2>",table(baudit,["site_id","depth_m","status","shared_test_dates"]),"</html>"]
        (p/"atlas.html").write_text("\n".join(html),encoding="utf-8")
        report=dict(n_prior_registry_entries=old_count,n_registry_entries=len(reg),
            n_new_registry_entries=len(reg)-old_count,n_new_raw_bytes=sum(a["bytes"] for a in raw_records.values() if a["namespace"]=="recovery"),
            n_reused_raw_bytes=sum(a["bytes"] for a in raw_records.values() if a["namespace"]=="m12"),
            n_met_evaluated=sum(r["status"]=="evaluated" and r["environment"]=="meteorological_platform" for r in inventory),
            n_bay_evaluated=sum(r["status"]=="evaluated" and r["environment"]=="nps_bay_monitoring" for r in inventory),
            n_reef_observed=sum(int(r["complete_days"])>0 for r in reef_inv),n_reef_evaluated=len(reef_models),
            n_regional_folds=len(fitted),n_station_predictions=len(preds),n_bay_predictions=len(bpred),
            n_station_metrics=len(m),no_deployment=True,coral_health_inferred=False,
            exact_depth_reference_verified=False,physical_connectivity_verified=False,test_based_selection=False,
            prior_lineage=frozen,outputs_sha256={f.name:sha(f) for f in p.iterdir() if f.is_file()})
        save(p/"manifest.json",report)
        return True
    final=st.run("integration",integrate,dependencies=keys)
    report=json_at(final/"manifest.json")
    if sha(old/"checkpoint.json")!=frozen["old_checkpoint_sha256"]: raise ValueError("M12 checkpoint changed")
    lines=["# M12.7 — Marine archive recovery","",
           f"Evaluated meteorological stations: {report['n_met_evaluated']}; bay stations: {report['n_bay_evaluated']}; reef baselines: {report['n_reef_evaluated']}.",
           f"Bay regional holdout folds: {report['n_regional_folds']}; integrated registry entries: {report['n_registry_entries']}.",
           "Reef exposure counts are descriptive; no coral health or physical transport model.","",
           f"[Evidence atlas]({(final/'atlas.html').relative_to(out).as_posix()})"]
    (out/"INDEX.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,default=Path("data/m12/recovery_v1"))
    p.add_argument("--raw",type=Path,default=Path("data/raw/m12_recovery_v1"))
    p.add_argument("--source",type=Path,default=OLD)
    p.add_argument("--source-raw",type=Path,default=Path("data/raw/m12_noaa_v1"))
    p.add_argument("--execute",action="store_true"); p.add_argument("--offline",action="store_true")
    p.add_argument("--resume",action="store_true")
    a=p.parse_args()
    if not a.execute and not a.offline:
        print("Dry run: 3 cached meteorological archives, 6 NDBC NetCDF files, 1 USGS reef ZIP. No requests."); return
    print(json.dumps(run(a.out,a.raw,a.source,a.source_raw,a.resume,a.offline),indent=2))
if __name__=="__main__": main()
