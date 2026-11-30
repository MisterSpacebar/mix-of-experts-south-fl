"""NOAA archive adapters. No interpolation, depth inference or cross-platform joins."""
import gzip
import io
import json
import re
from datetime import date,datetime,timedelta,timezone
from math import isfinite
from statistics import mean
from collections import defaultdict
from pathlib import Path
from .net import get_bytes,url_with_params,AcquisitionError
from .regional_pipeline import sha,save,json_at

START="2025-01-01"
END="2025-12-31"
COOPS={"water_temperature":("water_temperature","degC","v"),
       "water_level":("water_level","m","v"),
       "air_temperature":("air_temperature","degC","v"),
       "salinity":("salinity","psu","s")}
NDBC={"WTMP":("water_temperature","degC",-3,45,999),
      "WSPD":("wind_speed","m/s",0,100,99),
      "WVHT":("wave_height","m",0,40,99),
      "PRES":("air_pressure","hPa",850,1100,9999),
      "ATMP":("air_temperature","degC",-40,60,999)}
# Candidate assignments are site-specific study labels, not geographic polygons.
OCEAN={"OTMP":("water_temperature","degC",-3,45,999),
       "SAL":("salinity","psu",0,80,999),
       "COND":("conductivity","mS/cm",0,100,999)}
STATIONS=[
 dict(source="coops",id="8723970",name="Vaca Key, Florida Bay",region="florida_bay",environment="coastal_gauge",core=["water_temperature","water_level"],optional=["salinity","air_temperature"]),
 dict(source="coops",id="8724580",name="Key West",region="lower_keys",environment="coastal_gauge",core=["water_temperature","water_level"],optional=["salinity","air_temperature"]),
 dict(source="coops",id="8723214",name="Virginia Key",region="central_south_biscayne",environment="coastal_gauge",core=["water_temperature","water_level"],optional=["salinity","air_temperature"]),
 dict(source="ndbc",id="LONF1",name="Long Key",region="middle_keys",environment="coastal_marine_platform",core=["WTMP","WSPD"],optional=["PRES","ATMP"]),
 dict(source="ndbc",id="SMKF1",name="Sombrero Key",region="middle_keys",environment="reef_adjacent_platform",core=["WTMP","WSPD"],optional=["PRES","ATMP"]),
 dict(source="ndbc",id="SANF1",name="Sand Key",region="lower_keys",environment="reef_adjacent_platform",core=["WTMP","WSPD"],optional=["PRES","ATMP"]),
 dict(source="ndbc",id="42095",name="Satan Shoal",region="lower_keys",environment="offshore_wave_buoy",core=["WTMP","WVHT"],optional=[]),
]+[dict(source="ndbc_ocean",id=sid,name=name,region="florida_bay",
        environment="nps_bay_monitoring",program="Everglades National Park",
        core=["SAL","OTMP"],optional=[],year=2024,
        program_source="https://www.ndbc.noaa.gov/station_page.php?station="+sid)
   for sid,name in (("BKYF1","Buoy Key"),("BNKF1","Butternut Key"),("DKKF1","Duck Key"),
                    ("MDKF1","Middle Key"),("MUKF1","Murray Key"),("PKYF1","Peterson Key"))]

def windows(start=START,end=END,days=14):
    a,b=date.fromisoformat(start),date.fromisoformat(end)
    if a>b or (b-a).days>365 or not 1<=days<=28: raise ValueError("invalid NOAA window")
    while a<=b:
        z=min(b,a+timedelta(days=days-1))
        yield a.isoformat(),z.isoformat()
        a=z+timedelta(days=1)

def coops_url(site,product,start,end):
    if not re.fullmatch(r"\d{7}",site) or product not in COOPS: raise ValueError("invalid CO-OPS task")
    p=dict(station=site,product=product,begin_date=start.replace("-",""),end_date=end.replace("-",""),
           time_zone="gmt",units="metric",format="json",application="southfl_fcm_research")
    if product=="water_level": p["datum"]="MSL"
    return url_with_params("https://api.tidesandcurrents.noaa.gov/api/prod/datagetter",p)

def number(v):
    try:
        x=float(v); return x if isfinite(x) else None
    except (ValueError,TypeError): return None

def coops_rows(raw,site,product,start,end):
    """Use only explicitly unflagged data; verified water level only."""
    if not isinstance(raw,dict): raise ValueError("CO-OPS schema")
    if raw.get("error"):
        msg=str(raw["error"].get("message","")) if isinstance(raw["error"],dict) else str(raw["error"])
        if "no data" in msg.lower() or "no observations" in msg.lower(): return []
        raise AcquisitionError("CO-OPS product error: "+msg[:200])
    if str(raw.get("metadata",{}).get("id"))!=site or not isinstance(raw.get("data"),list):
        raise ValueError("CO-OPS station/schema mismatch")
    out=[]; seen=set()
    for r in raw["data"]:
        stamp=datetime.strptime(r["t"],"%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
        if not start<=stamp.date().isoformat()<=end or stamp in seen or stamp.minute%6:
            raise ValueError("CO-OPS date/grid/duplicate mismatch")
        seen.add(stamp)
        v=number(r.get(COOPS[product][2]))
        flags=str(r.get("f","")).split(",")
        if v is None or any(x.strip()!="0" for x in flags): continue
        if product=="water_level" and r.get("q")!="v": continue
        if product=="salinity" and not 0<=v<=80: continue
        if product=="water_temperature" and not -3<=v<=45: continue
        if product=="air_temperature" and not -40<=v<=60: continue
        out.append((stamp,v))
    return out

def ndbc_rows(raw,year=2025):
    """Bound decompression; header-keyed parsing with documented missing sentinels."""
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:
        data=f.read(32_000_001)
    if len(data)>32_000_000: raise ValueError("NDBC decompressed size cap")
    lines=data.decode("ascii").splitlines()
    if not lines: raise ValueError("empty NDBC archive")
    header=lines[0].lstrip("#").split()
    if header[:5] not in (["YY","MM","DD","hh","mm"],["YYYY","MM","DD","hh","mm"]) or len(set(header))!=len(header):
        raise ValueError("unsupported NDBC archive header")
    available=set(header)&set(NDBC)
    out={c:[] for c in available}; seen=set()
    for line in lines[1:]:
        if not line.strip() or line.lstrip().startswith("#"): continue
        values=line.split()
        if len(values)!=len(header): raise ValueError("NDBC row width")
        y,m,d,h,minute=map(int,values[:5])
        if y!=year: raise ValueError("NDBC archive year mismatch")
        stamp=datetime(y,m,d,h,minute,tzinfo=timezone.utc)
        if stamp in seen: raise ValueError("duplicate NDBC timestamp")
        seen.add(stamp)
        for code in available:
            v=number(values[header.index(code)])
            _,_,lo,hi,missing=NDBC[code]
            if v is not None and v!=missing and lo<=v<=hi: out[code].append((stamp,v))
    return out

def ocean_rows(raw,year=2024):
    """Separate actual reported depth strata; no averaging across depths."""
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:
        data=f.read(32_000_001)
    if len(data)>32_000_000: raise ValueError("NDBC decompressed size cap")
    lines=data.decode("ascii").splitlines()
    if not lines: raise ValueError("empty ocean archive")
    h=lines[0].lstrip("#").split()
    if h[:5] not in (["YY","MM","DD","hh","mm"],["YYYY","MM","DD","hh","mm"]) or len(set(h))!=len(h) or not {"DEPTH","OTMP","SAL"}<=set(h):
        raise ValueError("unsupported NDBC ocean header")
    out={}; seen=set()
    for line in lines[1:]:
        if not line.strip() or line.lstrip().startswith("#"): continue
        v=line.split()
        if len(v)!=len(h): raise ValueError("NDBC ocean row width")
        y,mo,d,hh,mm=map(int,v[:5])
        if y!=year: raise ValueError("NDBC ocean archive year mismatch")
        t=datetime(y,mo,d,hh,mm,tzinfo=timezone.utc)
        depth=number(v[h.index("DEPTH")])
        if depth is None or not 0<=depth<=100: continue
        k=(t,depth)
        if k in seen: raise ValueError("duplicate NDBC ocean timestamp/depth")
        seen.add(k)
        bucket=out.setdefault(depth,{c:[] for c in OCEAN if c in h})
        for c,values in bucket.items():
            x=number(v[h.index(c)])
            _,_,lo,hi,missing=OCEAN[c]
            if x is not None and x!=missing and lo<=x<=hi: values.append((t,x))
    return out


def daily(values,min_samples,min_span=18):
    by=defaultdict(list)
    for t,v in values: by[t.date().isoformat()].append((t,v))
    out={}
    for d,rows in by.items():
        rows.sort()
        if len(rows)>=min_samples and (rows[-1][0]-rows[0][0]).total_seconds()>=min_span*3600:
            out[d]=(mean(v for _,v in rows),len(rows))
    return out

def panel(site,series,concepts):
    if len(concepts)<2 or len(set(concepts))!=len(concepts): raise ValueError("invalid panel concepts")
    common=set.intersection(*(set(series[c]) for c in concepts))
    return [dict(date=d,site_id=site,**{c:series[c][d][0] for c in concepts},
                 **{"n_"+c:series[c][d][1] for c in concepts}) for d in sorted(common)]

class Archive:
    """URL-keyed immutable raw response store; parse before certifying. Single writer."""
    def __init__(self,root,fetch=get_bytes,offline=False):
        self.root=Path(root); self.fetch=fetch; self.offline=offline
        self.records={}
    def read(self,url,parse):
        import hashlib
        key=hashlib.sha256(url.encode()).hexdigest()
        p=self.root/key
        meta=p/"manifest.json"; raw=p/"response.bin"
        if meta.exists():
            m=json_at(meta)
            if m["url"]!=url or sha(raw)!=m["sha256"]: raise ValueError("raw archive hash/identity mismatch")
            data=raw.read_bytes()
            result=parse(data)
        else:
            if self.offline: raise ValueError("required raw archive missing: "+key)
            if self.fetch is get_bytes:
                from time import sleep
                sleep(.25)
            data=self.fetch(url)
            result=parse(data)
            p.mkdir(parents=True,exist_ok=True)
            tmp=p/"response.tmp"; tmp.write_bytes(data); tmp.replace(raw)
            m=dict(url=url,sha256=sha(raw),bytes=len(data),retrieved_at_utc=datetime.now(timezone.utc).isoformat(),
                   cache_key=key)
            save(meta,m)
        self.records[key]=m
        return result

def coops_station(raw,site):
    j=json.loads(raw); s=j.get("stations",[])
    if len(s)!=1 or str(s[0].get("id"))!=site: raise ValueError("CO-OPS metadata station mismatch")
    r=s[0]; lat,lon=float(r["lat"]),float(r["lng"])
    if not 23<=lat<=27 or not -84<=lon<=-79: raise ValueError("station outside study envelope")
    return dict(latitude=lat,longitude=lon,source_name=r["name"],current_sensor_metadata=r.get("sensors",{}))

def ndbc_metadata(raw):
    from xml.etree import ElementTree
    root=ElementTree.fromstring(raw)
    out={}
    for s in root.iter("station"):
        a=s.attrib; sid=a.get("id","").upper()
        if sid in out: raise ValueError("duplicate NDBC station metadata")
        if "lat" in a and "lon" in a:
            out[sid]=dict(latitude=float(a["lat"]),longitude=float(a["lon"]),source_name=a.get("name",sid),
                          platform_type=a.get("type",""))
    return out

def acquire_station(station,archive):
    source,sid=station["source"],station["id"]
    site="NOAA-"+source.upper()+"-"+sid
    cs=[]; series={}; pilot={}; units={}
    if source=="coops":
        url="https://api.tidesandcurrents.noaa.gov/mdapi/prod/webapi/stations/"+sid+".json?expand=sensors&units=metric"
        meta=archive.read(url,lambda raw:coops_station(raw,sid))
        win=list(windows()); a,b=win[0]
        def pull(code,a,b):
            return archive.read(coops_url(sid,code,a,b),lambda raw:coops_rows(json.loads(raw),sid,code,a,b))
        pilot_rows={}
        for code in station["core"]+station["optional"]:
            v=pull(code,a,b); day=daily(v,144)
            pilot[code]=len(day)
            if len(day)>=7: pilot_rows[code]=v
        # Require joint first-window coverage before downloading the rest.
        if not set(station["core"])<=set(pilot_rows) or len(set.intersection(*(set(daily(pilot_rows[c],144)) for c in station["core"])))<7:
            return dict(site_id=site,station=station,metadata=meta,pilot_complete_days=pilot,status="core_pilot_insufficient"),[],[],{}
        for code,v in pilot_rows.items():
            for a1,b1 in win[1:]: v.extend(pull(code,a1,b1))
            c,u,_=COOPS[code]; cs.append(c); units[c]=u; series[c]=daily(v,144)
    else:
        meta=archive.read("https://www.ndbc.noaa.gov/activestations.xml",ndbc_metadata).get(sid)
        if not meta or not 23<=meta["latitude"]<=27 or not -84<=meta["longitude"]<=-79:
            return dict(site_id=site,status="metadata_not_verified",station=station),[],[],{}
        ocean=source=="ndbc_ocean"
        year=station.get("year",2025)
        url="https://www.ndbc.noaa.gov/data/historical/"+("ocean/" if ocean else "stdmet/")+sid.lower()+("o" if ocean else "h")+str(year)+".txt.gz"
        try:
            data=archive.read(url,lambda raw:ocean_rows(raw,year) if ocean else ndbc_rows(raw,year))
        except AcquisitionError as exc:
            if not str(exc).startswith("HTTP 404 "): raise
            return dict(site_id=site,station=station,metadata=meta,status="annual_archive_not_found",source_url=url),[],[],{}
        cutoff=str(year)+"-01-14"
        if ocean:
            # Select by first-window JOINT coverage only, never test skill.
            choices=[]
            for depth,group in data.items():
                dd=[daily(group.get(c,[]),18) for c in station["core"]]
                joint=sum(d<=cutoff for d in set.intersection(*(set(v) for v in dd)))
                if joint>=7: choices.append((-joint,depth))
            if not choices:
                return dict(site_id=site,station=station,metadata=meta,status="core_pilot_insufficient"),[],[],{}
            _,depth=min(choices); data=data[depth]
            meta["archive_reported_depth_m"]=depth
            meta["depth_reference_verified"]=False
        mapping=OCEAN if ocean else NDBC
        for code in station["core"]+station["optional"]:
            d=daily(data.get(code,[]),18)
            pilot[code]=sum(k<=cutoff for k in d)
            if pilot[code]<7: continue
            c,u,*_=mapping[code]; cs.append(c); units[c]=u; series[c]=d
    core=[(COOPS if source=="coops" else OCEAN if source=="ndbc_ocean" else NDBC)[c][0] for c in station["core"]]
    if source!="coops" and set(core)<=set(cs):
        joint=sum(d<=cutoff for d in set.intersection(*(set(series[c]) for c in core)))
        if joint<7: cs=[]
    report=dict(site_id=site,station=station,metadata=meta,pilot_complete_days=pilot,units=units,
                historical_sensor_depth_verified=False,regional_pooling_authorized=False,
                qa="CO-OPS zero flags, verified levels; NDBC historical archive sentinels and range screen")
    if not set(core)<=set(cs):
        report["status"]="core_pilot_insufficient"; return report,[],[],units
    rows=panel(site,series,cs)
    report.update(status="observed_panel",complete_days=len(rows),concepts=cs)
    return report,rows,cs,units
