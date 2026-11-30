"""Window-level cache bound to a certified plan digest; no partial HTTP pages reused."""
import json
import hashlib
from pathlib import Path
from .regional_pipeline import sha,save,json_at
from .net import write_csv
from .observations import COLS
from .audit import read_csv
from .historical import windows,fetch_series
from .readiness import parse_timestamp
from time import sleep

class WindowCache:
    def __init__(self,root,plan_digest):
        self.root=Path(root)/plan_digest
        self.root.mkdir(parents=True,exist_ok=True)
        self.plan_digest=plan_digest
        self.hits=0
        self.misses=0

    def fetch(self,task,request_pause_s=0,fetcher=fetch_series):
        records=[]; urls=[]; other=dups=0
        seen=set()
        for a,b in windows(task["start_date"],task["end_date"]):
            sub=dict(task,start_date=a,end_date=b)
            key=hashlib.sha256(json.dumps(sub,sort_keys=True).encode()).hexdigest()
            p=self.root/key
            m=p/"manifest.json"; data=p/"observations.csv"
            cached=m.exists()
            if cached:
                meta=json_at(m)
                if meta["task"]!=sub or meta["plan_sha256"]!=self.plan_digest or sha(data)!=meta["sha256"]:
                    raise ValueError("window cache identity/hash mismatch")
                rr=read_csv(data)
                if len(rr)!=meta["n_records"]: raise ValueError("window cache row count mismatch")
                uu,oo,dd=meta["urls"],meta["other"],meta["duplicates"]
                self.hits+=1
            else:
                if self.misses and request_pause_s: sleep(request_pause_s)
                rr,uu,oo,dd=fetcher(sub,request_pause_s=0)
                self.misses+=1
            for row in rr:
                stamp=parse_timestamp(row["timestamp_utc"])
                if (row["dataset_id"]!="usgs_water" or row["time_basis"]!="explicit_utc_datetime" or row["site_id"]!=task["site_id"] or row["series_id"]!=task["series_id"] or
                    row["concept"]!=task["concept"] or row["parameter_code"]!=task["parameter_code"] or
                    row["unit"]!=task["unit"] or row["vertical_datum"]!=task.get("vertical_datum","") or
                    stamp is None or not a<=stamp.date().isoformat()<=b or
                    row["sample_date"]!=stamp.date().isoformat() or row["timestamp_utc"] in seen):
                    raise ValueError("invalid cached source window")
                seen.add(row["timestamp_utc"])
            if not cached:
                p.mkdir(parents=True,exist_ok=True)
                write_csv(data,rr,COLS)
                save(m,dict(task=sub,plan_sha256=self.plan_digest,sha256=sha(data),n_records=len(rr),
                            urls=uu,other=oo,duplicates=dd))
            records.extend(rr); urls.extend(uu); other+=oo; dups+=dd
        return sorted(records,key=lambda r:r["timestamp_utc"]),urls,other,dups
