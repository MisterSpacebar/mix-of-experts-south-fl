"""M12 targeted USGS estuary recruitment from immutable M11 metadata.

The existing M11 runner is reused in a separate raw root. Only source-typed
estuary candidates are admitted; the near-bottom compatibility gate remains
unchanged. No use of model errors to select sources.
"""
import json
import shutil
from pathlib import Path
from .net import url_with_params,monitor_usgs
from .regional_pipeline import choose,sha,save,json_at
from .marine_sources import Archive,START,END
from .audit import read_csv
from .net import write_csv
from .sources import STATION_COLUMNS
from .environment_regimes import environment
from .regions import regions_for
from scripts.run_m11_regime_audit import completed
from scripts.run_m11_biscayne import run as run_regional

REGIONS=["florida_bay","upper_keys"]
MAX_METADATA_PROBES=24

def official_location(raw,site):
    j=json.loads(raw)
    features=j.get("features",[j] if j.get("type")=="Feature" else [])
    if len(features)!=1: raise ValueError("expected unique official USGS location")
    f=features[0]; p=f["properties"]
    if str(f.get("id") or p.get("monitoring_location_id"))!=site: raise ValueError("USGS location identity mismatch")
    coords=f["geometry"]["coordinates"]
    kind=p.get("site_type_code") or p.get("monitoring_location_type") or p.get("site_type") or p.get("site_type_description") or ""
    if isinstance(kind,dict): kind=kind.get("code") or kind.get("name") or ""
    return dict(site_id=site,site_name=p.get("monitoring_location_name",site),latitude=float(coords[1]),
                longitude=float(coords[0]),location_type=str(kind))

def location_url(site):
    return url_with_params("https://api.waterdata.usgs.gov/ogcapi/v1/collections/monitoring-locations/items",
                           {"id":site,"limit":2,"f":"json"})

def prepare(out,raw,m11,excluded,offline=False):
    out,raw,m11=map(Path,(out,raw,m11))
    cp=json_at(m11/"checkpoint.json")
    inv=completed(m11,cp,"inventory") or completed(m11,cp,"discovery")
    # The official M11 metadata files are already archived locally.
    if not inv: raise ValueError("M11 source inventory unavailable")
    period_path=inv/"parameter_periods.csv"
    if not period_path.is_file(): raise ValueError("M11 parameter snapshot unavailable")
    stations=read_csv(inv/"stations.csv"); periods=read_csv(period_path)
    _,candidates=choose(stations,periods,REGIONS,START,END,excluded,per_region=6,max_concepts=4)
    candidates=sorted(candidates,key=lambda r:(not (r["near_bottom_metadata"] is True),r["site_id"]))
    n_before=len(candidates)
    candidates=candidates[:MAX_METADATA_PROBES]
    source_by_id={r["site_id"]:r for r in stations if r["dataset_id"]=="usgs_water"}
    arc=Archive(raw/"location_metadata",offline=offline); records=[]; eligible=[]
    for c in candidates:
        site=c["site_id"]
        # The OGC collection's queryable feature identity filter is "id", not
        # "monitoring_location_id" (which is a non-filterable response property).
        url=location_url(site)
        m=arc.read(url,lambda raw:official_location(raw,site))
        env,proof=environment(m)
        member=bool(set(REGIONS)&set(regions_for(m["latitude"],m["longitude"])))
        # Reject ambiguous coastal/groundwater/stream types, not inferred from name.
        allowed=env=="estuary" and proof=="source_type" and member
        records.append(dict(**m,environment=env,evidence=proof,eligible=allowed))
        if allowed:
            eligible.append({**source_by_id[site],**m})
    # A frozen small inventory; only selected site series are copied.
    site_ids={r["site_id"] for r in eligible}
    out.mkdir(parents=True,exist_ok=True)
    write_csv(out/"stations.csv",eligible,STATION_COLUMNS)
    # Keep the source schema exactly (including optional series identity attributes).
    selected=[r for r in periods if r["site_id"] in site_ids]
    fields=list(periods[0]) if periods else []
    write_csv(out/"parameter_periods.csv",selected,fields)
    write_csv(out/"location_screen.csv",records,list(records[0]) if records else ["site_id","eligible"])
    save(out/"manifest.json",dict(n_metadata_candidates=len(candidates),n_source_typed_estuary=len(eligible),
                                  n_candidate_metadata_before_cap=n_before,raw_records=list(arc.records.values()),
                                  source_inventory_sha256=sha(inv/"stations.csv"),source_periods_sha256=sha(period_path)))
    return True

def execute(prepared,raw,excluded,offline=False):
    prepared,raw=Path(prepared),Path(raw)
    config=dict(regions=REGIONS,start=START,end=END,weather_id="USW00012836",tide_id="8723970",
                per_region=4,max_concepts=3,min_sites=4,max_requests=648,delay=2.0,
                identity_max_age_days=7,excluded_sites=sorted(excluded),environments=["estuary"],
                protocol="m12_frozen_estuary_v1")
    root=raw/"estuary_pipeline"
    if offline:
        # Offline must never perform live agency calls, even after a failed stage.
        state=json_at(root/"checkpoint.json")
        if state["stages"].get("integration",{}).get("status")!="complete":
            raise ValueError("offline USGS branch requires completed external checkpoint")
        from .regional_pipeline import Stages
        Stages(root,state["config"],True).verify_all()
        expected=[sha(prepared/"stations.csv"),sha(prepared/"parameter_periods.csv")]
        if [x["sha256"] for x in state["config"]["inventory"]]!=expected:
            raise ValueError("external USGS inventory differs from frozen selection")
    else:
        run_regional(root,config,True,(prepared/"stations.csv",prepared/"parameter_periods.csv"),
                     raw/"usgs_window_cache")
    cp=json_at(root/"checkpoint.json")
    final=root/cp["stages"]["integration"]["path"]
    return root,final

def compact(out,root,final):
    """Copy compact scientific artifacts without duplicating historical CSVs."""
    out=Path(out); cp=json_at(root/"checkpoint.json")
    out.mkdir(parents=True,exist_ok=True)
    # Preserve artifact names and selectors; registry points to original external
    # paths as provenance. A separately copied artifact can be inspected offline.
    for key,v in cp["stages"].items():
        if v["status"]!="complete" or not key.endswith(("_cohort","_layers","_regional","_mixture","_atlas","_daily")): continue
        src=root/v["path"]; dst=out/key
        shutil.copytree(src,dst)
    shutil.copytree(final,out/"integration",ignore=shutil.ignore_patterns("atlas.html"))
    save(out/"external_lineage.json",dict(external_root=str(root),checkpoint_sha256=sha(root/"checkpoint.json"),
                integration_manifest_sha256=sha(final/"manifest.json"),raw_bytes_not_copied=True))
    return True
