"""Source-shaped fixtures and offline M12.7 recovery integration."""
import gzip
import io
import json
import tempfile
import unittest
import zipfile
from datetime import date,datetime,timedelta,timezone
from pathlib import Path
from urllib.parse import urlparse,parse_qs
from unittest.mock import patch
import numpy as np
from netCDF4 import Dataset
from southfl.marine_recovery import (ocean_netcdf,ocean_url,bay_panel,reef_rows,reef_daily,REEFS,REEF_URL,met_panel)
from southfl.reef_baselines import reef_experiment
from southfl.marine_sources import Archive,STATIONS
from southfl.marine_regional import evaluate_bay
from southfl.regional_pipeline import Stages,save
from southfl.m12_estuary import location_url
from southfl.net import AcquisitionError
from scripts.run_m12_recovery import run,source_state

def nc_file(tmp,sid="BKYF1",days=100,depth=1.,bad_units=False):
    path=Path(tmp)/(sid+".nc")
    n=days*24
    with Dataset(path,"w",format="NETCDF3_CLASSIC") as d:
        d.station=sid.lower()
        d.comment="source fixture"
        d.quality="Automated QC checks with periodic manual QC"
        for k,size in (("time",n),("latitude",1),("longitude",1)):
            d.createDimension(k,size)
        t=d.createVariable("time","i4",("time",))
        t.units="seconds since 1970-01-01 00:00:00 UTC"
        t[:]=int(datetime(2024,1,1,tzinfo=timezone.utc).timestamp())+np.arange(n)*3600
        for k,x in (("latitude",25.119),("longitude",-80.834)):
            d.createVariable(k,"f4",(k,))[:]=[x]
        for k,u,x in (("depth","meters",np.full(n,99999 if depth is None else depth)),
                      ("salinity","" if not bad_units else "mg/l",25+np.sin(np.arange(n)/50)),
                      ("water_temperature","degree_Celsius",24+np.cos(np.arange(n)/40))):
            v=d.createVariable(k,"f4",("time","latitude","longitude"),fill_value=99999.)
            if u: v.units=u
            if k=="salinity": v.comment="ratio as practical salinity units (psu)"
            v[:]=x.reshape(n,1,1)
    return path.read_bytes()

def reef_zip(days=2):
    lines=["Date,Time,"+",".join(REEFS)]
    # 20:00 at GMT-04 is midnight UTC next day.
    start=datetime(2023,12,31,20)
    for i in range(days*96):
        t=start+timedelta(minutes=15*i)
        x=25+(i//96)*.01+(i%96)*.001
        lines.append(t.strftime("%m/%d/%Y,%H:%M")+","+",".join([str(x)]*len(REEFS)))
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("FL_coral_underwater_temps_to_Jul2024.csv","\n".join(lines))
    return b.getvalue()

def met_bytes(days=120):
    lines=["#YY MM DD hh mm ATMP PRES WSPD WTMP"]
    for i in range(days):
        d=date(2025,1,1)+timedelta(days=i)
        for h in range(24):
            lines.append(f"{d.year} {d.month} {d.day} {h} 0 {24+i*.01+(i%7)*.1} {1010+(i%11)*.2} {4+(i%5)*.1} 999")
    return gzip.compress(("\n".join(lines)+"\n").encode())

class RecoveryTests(unittest.TestCase):
    def test_netcdf_schema_and_identity(self):
        with tempfile.TemporaryDirectory() as t:
            raw=nc_file(t)
            meta,g=ocean_netcdf(raw,"BKYF1")
            self.assertEqual(meta["source_units"]["salinity"],"psu")
            rows,depth,coverage=bay_panel(meta,g,"test")
            self.assertEqual((len(rows),depth),(100,1.))
            self.assertEqual(rows[0]["n_salinity"],24)
            with self.assertRaisesRegex(ValueError,"station mismatch"): ocean_netcdf(raw,"BNKF1")
            with self.assertRaisesRegex(ValueError,"salinity units"): ocean_netcdf(nc_file(t,bad_units=True),"BKYF1")

    def test_unknown_depth_local_only(self):
        with tempfile.TemporaryDirectory() as t:
            meta,g=ocean_netcdf(nc_file(t,depth=None),"BKYF1")
            rows,depth,_=bay_panel(meta,g,"test")
            self.assertEqual(len(rows),100)
            self.assertIsNone(depth)
            m=dict(site_id="test",station={"source":"ndbc_ocean"},metadata={"archive_reported_depth_m":depth},
                   units={"salinity":"psu","water_temperature":"degC"})
            fits,_,audit=evaluate_bay([(m,rows)])
            self.assertFalse(fits)
            self.assertEqual(audit[0]["status"],"metadata_or_pilot_insufficient")

    def test_meteorology_ignores_missing_water_temperature(self):
        rows,c=met_panel(met_bytes(),"test")
        self.assertEqual(len(rows),120)
        self.assertEqual(set(c),{"air_temperature","air_pressure","wind_speed"})
        self.assertNotIn("water_temperature",rows[0])

    def test_reef_utc_and_univariate(self):
        g=reef_rows(reef_zip(151))
        rows=reef_daily("test",g["Fowey"])
        self.assertEqual(rows[0]["date"],"2024-01-01")
        self.assertEqual(rows[0]["n_water_temperature"],96)
        self.assertEqual(len(rows),151)
        model,p=reef_experiment(rows)
        self.assertEqual(model["n_test"],30) # Jan 1 through May 30
        self.assertEqual(len(p),90)
        changed=[dict(r,water_temperature=35) if r["date"]>="2024-05-01" else r for r in rows]
        self.assertEqual(reef_experiment(changed)[0],model)

    def test_reef_duplicate_dst_block_quarantined_not_fatal(self):
        # Regression: the official V9 archive repeats a 15-minute block at
        # historical US DST "spring forward" dates (e.g. one hour logged
        # twice); a single out-of-order block must be skipped, not treated
        # as a whole-file schema failure.
        lines=["Date,Time,"+",".join(REEFS)]
        start=datetime(2023,12,31,20)
        for i in range(10):
            t=start+timedelta(minutes=15*i)
            x=25+i*.001
            lines.append(t.strftime("%m/%d/%Y,%H:%M")+","+",".join([str(x)]*len(REEFS)))
        # Repeat the last two timestamps verbatim (duplicate block).
        for i in (8,9):
            t=start+timedelta(minutes=15*i)
            x=25+i*.001
            lines.append(t.strftime("%m/%d/%Y,%H:%M")+","+",".join([str(x)]*len(REEFS)))
        for i in range(10,20):
            t=start+timedelta(minutes=15*i)
            x=25+i*.001
            lines.append(t.strftime("%m/%d/%Y,%H:%M")+","+",".join([str(x)]*len(REEFS)))
        b=io.BytesIO()
        with zipfile.ZipFile(b,"w",zipfile.ZIP_DEFLATED) as z:
            z.writestr("FL_coral_underwater_temps_to_Jul2024.csv","\n".join(lines))
        g=reef_rows(b.getvalue())
        # 20 genuine quarter-hour instants; the 2 duplicated rows are dropped.
        self.assertEqual(len(g["Fowey"]),20)
        with self.assertRaisesRegex(ValueError,"reef time order/grid/schema"):
            bad=io.BytesIO()
            with zipfile.ZipFile(bad,"w",zipfile.ZIP_DEFLATED) as z:
                z.writestr("FL_coral_underwater_temps_to_Jul2024.csv",
                           "Date,Time,"+",".join(REEFS)+"\n12/31/2023,20:07,"+",".join(["25"]*len(REEFS)))
            reef_rows(bad.getvalue())

    def test_usgs_url_and_thredds_path(self):
        q=parse_qs(urlparse(location_url("USGS-12345678")).query)
        self.assertEqual(q["id"],["USGS-12345678"])
        self.assertNotIn("monitoring_location_id",q)
        self.assertEqual(ocean_url("BKYF1"),"https://dods.ndbc.noaa.gov/thredds/fileServer/data/ocean/bkyf1/bkyf1o2024.nc")

    def test_original_m12_registry(self):
        cp,p=source_state(Path("data/m12/marine_v1"))
        from southfl.audit import read_csv
        self.assertEqual(len(read_csv(p/"expert_registry.csv")),216)

    def test_resumable_pipeline_no_repeat_raw_fetch(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t); old=root/"old"; old_raw=root/"old_raw"; out=root/"out"; raw=root/"raw"
            st=Stages(old,{"protocol":"m12_noaa_archive_2025_v1"},False)
            calls=[]
            for spec in STATIONS:
                if spec["id"] not in ("LONF1","SMKF1","SANF1") and spec["source"]!="ndbc_ocean": continue
                sid=spec["id"]; key=spec["source"]+"_"+sid
                def prior(p):
                    p.mkdir(parents=True)
                    records=[]
                    if spec["source"]=="ndbc":
                        arc=Archive(old_raw,fetch=lambda u:met_bytes())
                        arc.read("https://www.ndbc.noaa.gov/data/historical/stdmet/"+sid.lower()+"h2025.txt.gz",bytes)
                        records=list(arc.records.values())
                    save(p/"manifest.json",dict(site_id="NOAA-"+spec["source"].upper()+"-"+sid,
                        metadata={},raw_records=records))
                    return True
                st.run(key,prior)
            def integration(p):
                p.mkdir(parents=True)
                (p/"expert_registry.csv").write_text("expert_id,site_id,bundle,deployable\nold,old,old,False\n")
                (p/"atlas.html").write_text("<html></html>")
                return True
            st.run("integration",integration)
            old_bytes=(old/"checkpoint.json").read_bytes()
            nc=nc_file(root)
            def factory(root,fetch=None,offline=False):
                def get(url):
                    calls.append(url)
                    if url==REEF_URL: return reef_zip(151)
                    if "bkyf1" in url: return nc
                    raise AcquisitionError("HTTP 404 for fixture")
                return Archive(root,fetch=get,offline=offline)
            result=run(out,raw,old,old_raw,archive_factory=factory)
            self.assertEqual(result["n_met_evaluated"],3)
            self.assertEqual(result["n_bay_evaluated"],1)
            self.assertEqual(result["n_reef_evaluated"],10)
            self.assertEqual(result["n_regional_folds"],0)
            self.assertEqual(len(calls),7)
            self.assertEqual(run(out,raw,old,old_raw,True,True,archive_factory=factory),result)
            self.assertEqual(len(calls),7)
            self.assertEqual((old/"checkpoint.json").read_bytes(),old_bytes)
