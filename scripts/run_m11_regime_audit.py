"""Read-only M11.5 offline experiments; also usable on an interrupted checkpoint."""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean
from math import sqrt,isclose
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from southfl.audit import read_csv
from southfl.net import write_csv
from southfl.regional_pipeline import sha,save,json_at
from southfl.temporal_integrity import verify_historical_hash
from southfl.environment_regimes import scope,experiment
from scripts.audit_m10_regional_cohort import load_snapshot

DEFAULT=Path("data/m11/biscayne_v1")

def completed(root,state,key,verify_raw=False):
    v=state["stages"].get(key,{})
    if v.get("status")!="complete": return None
    p=root/v["path"]
    if not p.resolve().is_relative_to(root.resolve()):
        raise ValueError("unsafe checkpoint path")
    for name,digest in v["files"].items():
        f=p/name
        if not f.resolve().is_relative_to(p.resolve()) or not f.is_file():
            raise ValueError("missing or unsafe checkpoint file")
        if name=="observations.csv" and not verify_raw: continue
        verify_historical_hash(f,digest)
    for dep,files in v["dependencies"].items():
        if state["stages"][dep]["status"]!="complete" or files!=state["stages"][dep]["files"]:
            raise ValueError("checkpoint dependency mismatch")
    return p

def run(root,out,verify_raw=False):
    root,out=Path(root),Path(out)
    if out.resolve().is_relative_to(root.resolve()):
        raise ValueError("offline output must be outside official checkpoint root")
    if out.exists() and any(out.iterdir()): raise ValueError("new/empty output required")
    digest=sha(root/"checkpoint.json"); state=json_at(root/"checkpoint.json")
    inv=completed(root,state,"inventory",verify_raw) or completed(root,state,"discovery",verify_raw)
    plan=completed(root,state,"plan",verify_raw)
    if not inv or not plan: raise ValueError("completed inventory and plan required")
    inventory={r["site_id"]:r for r in read_csv(inv/"stations.csv") if r["dataset_id"]=="usgs_water"}
    shortlist={r["site_id"]:r for r in read_csv(plan/"shortlist.csv")}
    sites=[]; preds=[]; fits={}; redundancy=[]; lineage={}; cohorts=defaultdict(list); hints=defaultdict(list)
    for key in sorted(state["stages"]):
        if not key.endswith("_daily"): continue
        base=key.removesuffix("_daily")
        d,h,i=[completed(root,state,base+"_"+k,verify_raw) for k in ("daily","history","identity")]
        if not all((d,h,i)): continue
        rr,ln=load_snapshot(d,h,i,verify_raw)
        if len(rr)!=1: raise ValueError("expected one station snapshot")
        r=rr[0]; site=r["site_id"]; region=r["primary_region"]; cs=r["concepts"].split(";")
        lineage[site]=ln
        positions=dict(x.split("=",1) for x in r["sensor_positions"].split(";"))
        meta=scope({**shortlist[site],**inventory[site]},positions)
        record=dict(site_id=site,region=region,site_name=shortlist[site]["site_name"],
                    **meta,days=r["complete_days"],pairs=r["consecutive_pairs"],
                    official_near_bottom_compatible=r["water_quality_compatible"])
        # Candidate counts never authorize pooling: explicit source type, position,
        # unit/statistic and chronology are independently required.
        if meta["pool_key"]:
            cohorts[region,meta["pool_key"]].append(site)
        hints[region,meta["environment"],meta["salinity_position"],meta["temperature_position"]].append(site)
        layer=completed(root,state,region+"_layers",verify_raw)
        original=None; original_rows=[]
        if layer:
            model_path=layer/"levels"/"dataset"/r["panel_id"]/"fcm_model.json"
            if model_path.is_file():
                original=json_at(model_path)
                original_rows=read_csv(model_path.parent/"heldout_predictions.csv")
        try:
            models,pr,corr=experiment(r["_rows"],cs,original)
        except ValueError as exc:
            if "insufficient observed chronological pairs" not in str(exc): raise
            record.update(status="insufficient_pairs",reason=str(exc)); sites.append(record); continue
        if original:
            expected={(x["date"],x["concept"]):x for x in original_rows}
            replay=[x for x in pr if x["model"]=="original_fcm"]
            if len(replay)!=len(expected) or any(not isclose(x["prediction"],float(expected[x["date"],x["concept"]]["fcm"]),abs_tol=1e-8,rel_tol=1e-10) or not isclose(x["actual"],float(expected[x["date"],x["concept"]]["actual"]),abs_tol=1e-8,rel_tol=1e-10) for x in replay):
                raise ValueError("original FCM replay mismatch")
            for x in replay:
                ref=expected[x["date"],x["concept"]]
                pr.append(dict(x,model="original_self_ar",prediction=float(ref["self_ar"])))
        fits[site]=models
        for x in pr: preds.append(dict(site_id=site,region=region,**x))
        record.update(status="evaluated",reason="",original_replayed=bool(original),
                      persistence_only_targets=";".join(c for j,c in enumerate(cs) if j not in models["residual_bounded"]["targets"]))
        sites.append(record)
        if corr is not None: redundancy.append(dict(site_id=site,training_level_pearson=corr,
                         interpretation="association only; conductance may contribute to reported salinity"))
    groups=defaultdict(list)
    for p in preds: groups[p["site_id"],p["concept"],p["model"]].append(p)
    scores=[]
    for (site,c,m),rows in sorted(groups.items()):
        e=[x["prediction"]-x["actual"] for x in rows]
        pm=mean(abs(x["previous"]-x["actual"]) for x in rows)
        scores.append(dict(site_id=site,concept=c,model=m,n=len(rows),mae=mean(map(abs,e)),
            rmse=sqrt(mean(x*x for x in e)),persistence_mae=pm,delta_mae=mean(map(abs,e))-pm))
    # Explicitly matched contrasts, no pooled native-unit error across concepts or unmatched sites.
    comparisons=[]
    from southfl.regional_fcm import paired_block
    for (site,c,m),rows in sorted(groups.items()):
        baselines={"activation_ablation":"original_fcm","residual_no_conductance":"residual_bounded",
                   "residual_blend":"residual_bounded"}.get(m)
        for b in ("persistence",baselines):
            if not b or b==m or (site,c,b) not in groups: continue
            lookup={x["date"]:x for x in groups[site,c,b]}
            if set(lookup)!={x["date"] for x in rows}: raise ValueError("unmatched targets")
            paired=[dict(site_id=site,concept=c,date=x["date"],actual=x["actual"],regional_fcm=x["prediction"],persistence=lookup[x["date"]]["prediction"]) for x in rows]
            delta=mean(abs(x["regional_fcm"]-x["actual"])-abs(x["persistence"]-x["actual"]) for x in paired)
            row=dict(site_id=site,concept=c,model=m,baseline=b,n=len(rows),delta_mae=delta,ci_low="",ci_high="")
            try:
                ci=paired_block(paired,"persistence",7,2000)
                row.update(ci_low=ci["ci_low"],ci_high=ci["ci_high"])
            except ValueError: pass
            comparisons.append(row)
    out.mkdir(parents=True,exist_ok=True)
    def export(name,rows,empty):
        write_csv(out/name,rows,list(dict.fromkeys(k for r in rows for k in r)) or empty)
    export("environment_inventory.csv",sites,["site_id","region","status"])
    export("predictions.csv",preds,["site_id","date","concept","model","prediction"])
    export("metrics.csv",scores,["site_id","concept","model","mae"])
    export("paired_comparisons.csv",comparisons,["site_id","concept","model","baseline","delta_mae"])
    export("redundancy.csv",redundancy,["site_id","training_level_pearson"])
    candidates=[dict(region=r,scope=k,n_sites=len(v),sites=";".join(v),
                     status="requires_full_readiness_audit" if len(v)>=4 else "insufficient_sites")
                for (r,k),v in sorted(cohorts.items())]
    export("cohort_candidates.csv",candidates,["region","scope","n_sites","status"])
    export("environment_placement_counts.csv",[dict(region=r,environment=e,salinity_position=a,temperature_position=b,n_sites=len(v),sites=";".join(v),status="descriptive_only") for (r,e,a,b),v in sorted(hints.items())],["region","environment","n_sites"])
    save(out/"models.json",fits)
    # Compact storage inventory; no destructive migration of frozen inputs.
    sizes=[(f.stat().st_size,f.relative_to(root).as_posix()) for f in root.rglob("*") if f.is_file()]
    storage=dict(total_bytes=sum(n for n,_ in sizes),raw_observation_bytes=sum(n for n,p in sizes if p.endswith("/observations.csv")),
                 largest_files=[dict(path=p,bytes=n) for n,p in sorted(sizes,reverse=True)[:10]])
    save(out/"storage_report.json",storage)
    if sha(root/"checkpoint.json")!=digest: raise ValueError("official checkpoint changed during offline analysis")
    report=dict(checkpoint_sha256=digest,source_root=str(root),n_sites=len(sites),n_evaluated=len(fits),
                n_original_replayed=sum(bool(x.get("original_replayed")) for x in sites),
                n_predictions=len(preds),n_metrics=len(scores),n_regional_fits=0,
                n_candidate_scopes=len(candidates),raw_reverified=verify_raw,source_lineage=lineage,
                exploratory_reused_test_period=True,model_selection_on_test=False,deployed=False,
                outputs_sha256={p.name:sha(p) for p in out.iterdir() if p.is_file()})
    lines=["# M11.5–6 — offline regime and station residual audit","",
           f"{len(sites)} completed station snapshots; {len(fits)} station experiments; {report['n_original_replayed']} original full FCMs replayed.",
           "No source requests, regional pooling, cross-system transport or deployment.","",
           "| Station | Environment | Evidence | Placement (S/T) | Constant-target fallback |","|---|---|---|---|---|"]
    for s in sites:
        lines.append(f"| {s['site_id']} | {s['environment']} | {s['environment_evidence']} | {s['salinity_position']}/{s['temperature_position']} | {s.get('persistence_only_targets','')} |")
    lines+=["","Name hints are provisional, never pooling authorization. Same test dates are exploratory.",
            "See metrics.csv, paired_comparisons.csv, redundancy.csv, cohort_candidates.csv and storage_report.json."]
    (out/"INDEX.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    report["outputs_sha256"]["INDEX.md"]=sha(out/"INDEX.md")
    save(out/"manifest.json",report)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,default=DEFAULT)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--verify-raw",action="store_true")
    a=p.parse_args(); r=run(a.source,a.out,a.verify_raw)
    print(f"{r['n_sites']} stations; {r['n_evaluated']} experiments; {r['n_predictions']} predictions")
if __name__=="__main__": main()
