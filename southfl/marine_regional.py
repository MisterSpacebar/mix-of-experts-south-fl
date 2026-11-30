"""Independent NPS bay cohort, same reported depth label and source program only."""
from collections import defaultdict
from statistics import pstdev
from .regional_fcm import split,evaluate_fold,CONCEPTS
from .residual_fcm import fold

def evaluate_bay(records):
    groups=defaultdict(dict); audit=[]
    for m,rows in records:
        if m["station"]["source"]!="ndbc_ocean": continue
        site=m["site_id"]; depth=m.get("metadata",{}).get("archive_reported_depth_m")
        if m.get("units")!={"salinity":"psu","water_temperature":"degC"} or depth is None:
            audit.append(dict(site_id=site,depth_m=depth,status="metadata_or_pilot_insufficient"))
            continue
        s=split(rows,"2024-01-01","2024-08-07","2024-10-19","2024-12-31")
        if any(len(s[k])<n for k,n in (("train",35),("validation",15),("test",15))):
            audit.append(dict(site_id=site,depth_m=depth,status="insufficient_split_coverage")); continue
        if any(pstdev(x[j] for _,x,y in s["train"])<=1e-10 for j in range(2)):
            audit.append(dict(site_id=site,depth_m=depth,status="constant_training_predictor")); continue
        if any(max(abs(y[j]-x[j]) for _,x,y in s["train"])<=1e-10 for j in range(2)):
            audit.append(dict(site_id=site,depth_m=depth,status="constant_training_change")); continue
        groups[depth][site]=s
    fitted={}; predictions=[]
    for depth,splits in sorted(groups.items()):
        common=set.intersection(*(set(p[0] for p in v["test"]) for v in splits.values()))
        if len(splits)<4 or len(common)<15:
            audit.extend(dict(site_id=site,depth_m=depth,status="insufficient_compatible_sites_or_test_overlap") for site in splits)
            continue
        for site,v in splits.items(): v["test"]=[p for p in v["test"] if p[0] in common]
        for site in sorted(splits):
            original,wide=evaluate_fold(splits,site)
            residual,rows=fold(splits,site,{}, {})
            fitted[site]=dict(depth_m=depth,original=original,residual=residual,
                              exact_depth_reference_verified=False,
                              common_test_dates=sorted(common))
            for r in rows: predictions.append(dict(r,scope="nps_2024_depth_"+str(depth),unit="psu" if r["concept"]=="salinity" else "degC"))
            for r in wide:
                for model in ("pooled_ridge","pooled_self_ar","target_local_fcm"):
                    predictions.append(dict(site_id=site,date=r["date"],concept=r["concept"],model=model,
                        actual=r["actual"],previous=r["previous"],prediction=r[model],scope="nps_2024_depth_"+str(depth),
                        unit="psu" if r["concept"]=="salinity" else "degC"))
            audit.append(dict(site_id=site,depth_m=depth,status="retrospective_fold",shared_test_dates=len(common)))
    return fitted,predictions,audit
