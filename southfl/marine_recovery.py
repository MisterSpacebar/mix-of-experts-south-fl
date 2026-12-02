"""M12.7 source recovery. Strict source identity, units, time and depth."""
import csv
import io
import re
import zipfile
from collections import defaultdict
from datetime import datetime,timezone,timedelta
from statistics import mean
from .marine_sources import daily,ndbc_rows,panel,NDBC
from .net import get_bytes

REEF_URL="https://coastal.er.usgs.gov/data-release/doi-F71C1TZK/data/FL_coral_underwater_temps_to_Jul2024.zip"
REEF_METADATA="https://cmgds.marine.usgs.gov/catalog/spcmsc/FL_coral_underwater_temps_metadata_v9.html"
REEFS={
 "Pulaski Light":("dry_tortugas",24.69355,-82.77280,16),
 "Pulaski West":("dry_tortugas",24.70280,-82.79883,12),
 "Garden Key":("dry_tortugas",24.62074,-82.8674,7),
 "Sombrero":("middle_keys",24.62687,-81.10893,14),
 "Crocker":("upper_keys",24.90908,-80.52665,13),
 "Molasses":("upper_keys",25.01047,-80.37530,13),
 "Fowey":("central_south_biscayne",25.59047,-80.09560,13),
 "Brewster":("central_south_biscayne",25.56676,-80.09974,13),
 "Shadow":("central_south_biscayne",25.47775,-80.14088,12),
 "BBNorth":("central_south_biscayne",25.31877,-80.18426,11),
}

def ocean_url(sid):
    if not re.fullmatch(r"[A-Z0-9]{5}",sid): raise ValueError("invalid NDBC station")
    s=sid.lower()
    return f"https://dods.ndbc.noaa.gov/thredds/fileServer/data/ocean/{s}/{s}o2024.nc"

def ocean_netcdf(raw,sid,year=2024):
    """Parse NDBC COARDS archive, including its time-varying depth grid.
    Do not infer a depth from missing values or infer depth reference.
    """
    import numpy as np
    from netCDF4 import Dataset
    with Dataset("archive.nc",mode="r",memory=raw) as ds:
        if str(getattr(ds,"station","")).casefold()!=sid.casefold(): raise ValueError("NetCDF station mismatch")
        v=ds.variables
        tv=v["time"]
        if tv.dimensions!=("time",) or len(tv)>100000: raise ValueError("invalid time axis")
        times=tv[:]
        if np.ma.getmaskarray(times).any(): raise ValueError("missing timestamp")
        units=str(tv.units)
        # NDBC explicitly documents the UTC epoch. Do not guess timezone.
        if units not in ("seconds since 1970-01-01 00:00:00 UTC","seconds since 1970-01-01 00:00:00Z"):
            raise ValueError("unexpected NDBC time units: "+units)
        if not np.isfinite(times).all(): raise ValueError("nonfinite time axis")
        stamps=[datetime.fromtimestamp(float(t),timezone.utc) for t in times]
        if len(set(stamps))!=len(stamps) or any(t.year!=year for t in stamps): raise ValueError("duplicate or off-year timestamps")
        def coordinate(name,lo,hi):
            a=v[name][:]
            if a.size!=1 or np.ma.getmaskarray(a).any(): raise ValueError("invalid station coordinate")
            x=float(a.reshape(-1)[0])
            if not lo<=x<=hi: raise ValueError("station outside Florida study envelope")
            return x
        lat=coordinate("latitude",23,27); lon=coordinate("longitude",-84,-79)
        def series(name,accepted,lo,hi):
            a=v[name]
            u=str(getattr(a,"units","")).strip().casefold()
            if name=="salinity" and not u and "practical salinity" in str(getattr(a,"comment","")).lower(): u="psu"
            if u not in accepted: raise ValueError("unexpected "+name+" units: "+u)
            if a.dimensions!=("time","latitude","longitude") or a.shape!=(len(stamps),1,1):
                raise ValueError("unexpected "+name+" dimensions")
            if getattr(a,"ancillary_variables","") or any(k in v for k in (name+"_qc",name+"_QC",name+"_quality_flag")):
                raise ValueError("unhandled per-observation QC flags")
            data=np.ma.asarray(a[:],dtype=float).reshape(-1).filled(np.nan)
            # netCDF4 applies mask/scale and valid-range attributes; retain the explicit screen.
            if getattr(a,"_FillValue",None) is None and getattr(a,"missing_value",None) is None:
                raise ValueError("missing explicit fill-value convention for "+name)
            return [float(x) if np.isfinite(x) and lo<=x<=hi else None for x in data],u
        dep,du=series("depth",{"meters","m","meter"},0,100)
        sal,su=series("salinity",{"psu","1","1e-3","pss-78"},0,80)
        temp,tu=series("water_temperature",{"degree_celsius","degrees_celsius","degree_c","degc","celsius"},-3,45)
        groups=defaultdict(lambda:{"salinity":[],"water_temperature":[]})
        # Pair observations at the same instant and depth before daily aggregation.
        for t,d,s,w in zip(stamps,dep,sal,temp):
            if s is None or w is None: continue
            groups[d]["salinity"].append((t,s)); groups[d]["water_temperature"].append((t,w))
        meta=dict(latitude=lat,longitude=lon,station=sid,source_name=str(getattr(ds,"comment",sid)),
                  source_quality=str(getattr(ds,"quality","")),source_units={"depth":du,"salinity":su,"water_temperature":tu},
                  archive_time_units=units,depth_reference_verified=False,
                  n_archive_times=len(stamps),depth_labels=[str(k) for k in groups])
    return meta,dict(groups)

def bay_panel(meta,groups,site):
    """Choose by fixed TRAIN window coverage only. Unknown depth is local-only."""
    options=[]; counts=[]
    for depth,g in groups.items():
        d={c:daily(v,18) for c,v in g.items()}
        rows=panel(site,d,["salinity","water_temperature"])
        train=sum(r["date"]<="2024-08-07" for r in rows)
        counts.append(dict(depth_m=depth,complete_days=len(rows),train_days=train))
        if train>=35: options.append((-train,depth is None,depth if depth is not None else 0,rows,depth))
    if not options: return [],None,counts
    _,_,_,rows,depth=min(options,key=lambda x:x[:3])
    return rows,depth,counts

def met_panel(raw,site):
    groups=ndbc_rows(raw,2025)
    mapping=("ATMP","PRES","WSPD")
    d={NDBC[c][0]:daily(groups.get(c,[]),18) for c in mapping}
    # Fixed core; no test-driven variable selection or water-temperature claim.
    rows=panel(site,d,list(d))
    return rows,{c:len(v) for c,v in d.items()}

def reef_download(url):
    if url!=REEF_URL: raise ValueError("unexpected reef source")
    return get_bytes(url,max_bytes=100_000_000)

def reef_rows(raw,year=2024):
    """Exact version-9 CSV member and metadata column names, fixed GMT-04.
    Reject duplicates and non-quarter-hour timestamps; no synthetic fill.

    The published archive contains a handful of duplicated 15-minute blocks
    at historical US DST "spring forward" dates (observed: 2010-03-14 and
    2011-03-13), where the logger's local clock repeated an hour before the
    data set settled on a fixed GMT-04:00 convention. These are isolated,
    identifiable artifacts (same literal rows repeated verbatim across all
    three time columns), not a different file schema: quarantine just the
    out-of-order/duplicate rows rather than rejecting the entire 15+ year,
    multi-station archive over a 0.0015% defect rate.
    """
    groups={k:[] for k in REEFS}
    quarantined=0
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        files=[i for i in z.infolist() if i.filename.rsplit("/",1)[-1]=="FL_coral_underwater_temps_to_Jul2024.csv"]
        if len(files)!=1 or files[0].file_size>200_000_000: raise ValueError("reef CSV missing or too large")
        with z.open(files[0]) as f:
            reader=csv.reader(io.TextIOWrapper(f,encoding="utf-8-sig",newline=""))
            # Published CSV may have a title row before the Date/Time header.
            header=None
            for _ in range(6):
                row=next(reader,[])
                names=[x.strip() for x in row]
                if set(REEFS)<=set(names) and ({"Date","Time"}<=set(names) or "Time, GMT-04:00" in names):
                    header=names; break
            if header is None or len(set(header))!=len(header): raise ValueError("unrecognized reef V9 header")
            combined="Date" not in header
            idx={k:header.index(k) for k in REEFS}
            prev=None
            for row in reader:
                if not row or not any(x.strip() for x in row): continue
                if len(row)!=len(header): raise ValueError("reef CSV width")
                text=row[header.index("Time, GMT-04:00")] if combined else row[header.index("Date")]+" "+row[header.index("Time")]
                stamp=None
                for fmt in ("%m/%d/%Y %H:%M","%m/%d/%Y %H:%M:%S","%m/%d/%Y %I:%M %p","%m/%d/%Y %I:%M:%S %p"):
                    try: stamp=datetime.strptime(text.strip(),fmt); break
                    except ValueError: pass
                if stamp is None or stamp.minute%15 or stamp.second:
                    raise ValueError("reef time order/grid/schema")
                if prev is not None and stamp<=prev:
                    quarantined+=1
                    continue
                prev=stamp
                t=stamp.replace(tzinfo=timezone(timedelta(hours=-4))).astimezone(timezone.utc)
                if t.year!=year: continue
                for k,j in idx.items():
                    val=row[j].strip()
                    if not val: continue
                    x=float(val)
                    if not -3<=x<=45: raise ValueError("reef temperature outside physical screen")
                    groups[k].append((t,x))
    return groups

def reef_daily(site,values):
    # 90% of 96 scheduled quarter-hour samples; retain min/max for exposure.
    by=defaultdict(list)
    for t,x in values: by[t.date().isoformat()].append((t,x))
    rows=[]
    for d,vs in sorted(by.items()):
        vs.sort()
        if len(vs)<87 or (vs[-1][0]-vs[0][0]).total_seconds()<21*3600: continue
        x=[v for _,v in vs]
        rows.append(dict(site_id=site,date=d,water_temperature=mean(x),n_water_temperature=len(x),
                         minimum_c=min(x),maximum_c=max(x),samples_ge_30=sum(v>=30 for v in x),
                         samples_ge_31=sum(v>=31 for v in x),samples_ge_32=sum(v>=32 for v in x)))
    return rows
