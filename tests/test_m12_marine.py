"""Offline M12 fixtures; no agency requests."""
import gzip
import json
import tempfile
import unittest
from datetime import date,timedelta
from pathlib import Path
from unittest.mock import patch
from southfl.marine_sources import Archive,coops_rows,ndbc_rows,ocean_rows,acquire_station,STATIONS
from southfl.marine_regional import evaluate_bay
from southfl.window_cache import WindowCache
from southfl.observations import _row
from southfl.m12_estuary import official_location
from scripts.run_m12_marine import run,infer,previous_registry

class MarineTests(unittest.TestCase):
    def test_official_location_identity_query_uses_id_not_monitoring_location_id(self):
        # Regression: the USGS OGC monitoring-locations collection only
        # supports filtering by the feature "id" property; the response
        # properties do not include "monitoring_location_id" at all, so the
        # prior filter name returned HTTP 400 InvalidQuery against the real
        # API even though offline fixtures never exercised the live query.
        raw=json.dumps({"type":"FeatureCollection","features":[{
            "type":"Feature","id":"USGS-251949080313101",
            "properties":{"id":"USGS-251949080313101","site_type_code":"GW"},
            "geometry":{"type":"Point","coordinates":[-80.525058950945,25.3306720443508]}}]}).encode()
        m=official_location(raw,"USGS-251949080313101")
        self.assertEqual(m["site_id"],"USGS-251949080313101")
        self.assertAlmostEqual(m["latitude"],25.3306720443508)
        self.assertAlmostEqual(m["longitude"],-80.525058950945)
        self.assertEqual(m["location_type"],"GW")

    def test_coops_flags(self):
        raw={"metadata":{"id":"8723970"},"data":[
            {"t":"2025-01-01 00:00","v":"0.2","f":"0,0,0,0","q":"v"},
            {"t":"2025-01-01 00:06","v":"0.3","f":"1,0,0,0","q":"v"},
            {"t":"2025-01-01 00:12","v":"0.4","f":"0,0,0,0","q":"p"}]}
        self.assertEqual([v for _,v in coops_rows(raw,"8723970","water_level","2025-01-01","2025-01-01")],[.2])
        with self.assertRaises(ValueError):
            coops_rows(raw,"8724580","water_level","2025-01-01","2025-01-01")

    def test_ndbc_and_depth(self):
        raw=gzip.compress(b"#YY MM DD hh mm WTMP WSPD\n2025 01 01 00 00 25 99\n")
        self.assertEqual(len(ndbc_rows(raw)["WTMP"]),1)
        self.assertEqual(ndbc_rows(raw)["WSPD"],[])
        raw=gzip.compress(b"#YY MM DD hh mm DEPTH OTMP SAL\n2024 01 01 00 00 1 25 30\n2024 01 01 00 00 2 26 999\n")
        d=ocean_rows(raw)
        self.assertEqual(set(d),{1.,2.})
        self.assertEqual(d[2.]["SAL"],[])

    def test_raw_archive_resume(self):
        with tempfile.TemporaryDirectory() as t:
            calls=[]
            a=Archive(t,fetch=lambda u:(calls.append(u) or b"data"))
            self.assertEqual(a.read("fixture",bytes),b"data")
            b=Archive(t,offline=True)
            self.assertEqual(b.read("fixture",bytes),b"data")
            self.assertEqual(calls,["fixture"])
            with self.assertRaises(ValueError): b.read("missing",bytes)
            p=Path(t)/next(iter(a.records))/"response.bin"
            p.write_bytes(b"altered")
            with self.assertRaises(ValueError): b.read("fixture",bytes)

    def test_pilot_stops(self):
        class Fake:
            def __init__(self): self.calls=[]
            def read(self,url,parse):
                self.calls.append(url)
                if "mdapi" in url:
                    raw={"stations":[{"id":"8723970","lat":24.7,"lng":-81.1,"name":"fixture"}]}
                else: raw={"error":{"message":"No data was found"}}
                return parse(json.dumps(raw).encode())
        a=Fake()
        spec=dict(STATIONS[0],optional=[])
        m,rows,_,_=acquire_station(spec,a)
        self.assertEqual(m["status"],"core_pilot_insufficient")
        self.assertEqual(len(a.calls),3)
        self.assertFalse(rows)

    def test_nonempty_usgs_resume(self):
        task=dict(dataset_id="usgs_water",site_id="USGS-12345678",series_id="123",concept="salinity",parameter_code="00480",unit="ppt",vertical_datum="",start_date="2025-01-01",end_date="2025-01-20")
        with tempfile.TemporaryDirectory() as t:
            calls=[]
            def fetch(sub,request_pause_s=0):
                d=sub["start_date"]; calls.append(d)
                if len(calls)==2: raise RuntimeError("simulated interruption")
                r=_row(**{k:task[k] for k in ("dataset_id","site_id","series_id","concept","parameter_code","unit","vertical_datum")},
                       timestamp_utc=d+"T12:00:00Z",sample_date=d,time_basis="explicit_utc_datetime",value="30",original_value="30")
                return [r],["fixture"],0,0
            with self.assertRaises(RuntimeError): WindowCache(t,"fixture").fetch(task,fetcher=fetch)
            c=WindowCache(t,"fixture")
            rows,_,_,_=c.fetch(task,fetcher=fetch)
            self.assertEqual(len(rows),2)
            self.assertEqual(c.hits,1)
            self.assertEqual(len(calls),3)

    def test_bay_holdout(self):
        records=[]
        for j in range(5):
            site="fixture"+str(j)
            m=dict(site_id=site,station={"source":"ndbc_ocean"},metadata={"archive_reported_depth_m":1 if j<4 else 2},units={"salinity":"psu","water_temperature":"degC"})
            rows=[dict(date=(date(2024,1,1)+timedelta(days=i)).isoformat(),site_id=site,salinity=20+j+i*.01+(i%7)*.2,water_temperature=24+j*.1+i*.005+(i%11)*.1) for i in range(366)]
            records.append((m,rows))
        fits,preds,audit=evaluate_bay(records)
        self.assertEqual(len(fits),4)
        self.assertTrue(preds)
        for s,f in fits.items(): self.assertNotIn(s,f["residual"]["residual_regional"]["fit_sites"])
        self.assertNotIn("fixture4",fits)

    def test_offline_pipeline(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t); out=root/"out"; raw=root/"raw"
            lines=["#YY MM DD hh mm WTMP WSPD"]
            for i in range(120):
                d=date(2025,1,1)+timedelta(days=i)
                for h in range(24):
                    lines.append(f"{d.year} {d.month} {d.day} {h} 0 {24+i*.01+(i%5)*.1} {4+(i%7)*.1}")
            archive=gzip.compress(("\n".join(lines)+"\n").encode())
            calls=[]
            def fetch(url):
                calls.append(url)
                return b'<stations><station id="LONF1" lat="24.8" lon="-80.8" name="Long Key"/></stations>' if "xml" in url else archive
            def factory(root,offline=False): return Archive(root,fetch=fetch,offline=offline)
            spec=dict(source="ndbc",id="LONF1",region="middle_keys",environment="coastal_marine_platform",core=["WTMP","WSPD"],optional=[])
            with patch("scripts.run_m12_marine.previous_registry",return_value=([],{"fixture":"yes"},root)):
                report=run(out,raw,station_specs=[spec],archive_factory=factory)
                self.assertEqual(report["n_evaluated"],1)
                self.assertEqual(report["n_marine_registry_entries"],6)
                self.assertTrue(infer(out,"NOAA-NDBC-LONF1","2025-04-20","water_temperature","residual_blend")["research_only"])
                self.assertEqual(run(out,raw,resume=True,offline=True,station_specs=[spec],archive_factory=factory),report)
            self.assertEqual(len(calls),2)

    def test_prior_registry(self):
        rows,_,_=previous_registry()
        self.assertEqual(len(rows),192)
        self.assertEqual(len({x["expert_id"] for x in rows}),192)
