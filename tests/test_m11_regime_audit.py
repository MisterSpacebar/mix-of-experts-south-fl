"""Offline regression, environment separation and interrupted acquisition."""
import copy
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from datetime import date,timedelta
from southfl.environment_regimes import environment,scope,experiment,fit,predict,partitions
from southfl.window_cache import WindowCache
from southfl.net import monitor_usgs,_record_rate,get_bytes,AcquisitionError
from southfl.regional_pipeline import choose
from scripts.run_m11_regime_audit import run

def rows():
    return [dict(site_id="s",date=(date(2025,1,1)+timedelta(days=i)).isoformat(),
                 salinity=.2 if i<70 else 2.,water_temperature=20+i*.05+(i%7)*.1,
                 specific_conductance=400+i*3+(i%5)*2) for i in range(100)]

CS=["salinity","water_temperature","specific_conductance"]

class RegimeTests(unittest.TestCase):
    def test_environment_and_depth_are_separate(self):
        self.assertEqual(environment({"location_type":"GW","site_name":"Canal"}),("groundwater","source_type"))
        self.assertEqual(environment({"site_name":"G -3967"}),("groundwater","name_hint"))
        self.assertEqual(scope({"site_name":"C-8 CANAL"},{"salinity":"TOP","water_temperature":"TOP"})["pool_key"],"")
        self.assertEqual(scope({"location_type":"canal"},{"salinity":"TOP","water_temperature":"TOP"})["pool_key"],"canal:top")
        self.assertEqual(scope({"location_type":"canal"},{"salinity":"LOWER","water_temperature":"Near Bottom"})["pool_key"],"")
        self.assertEqual(scope({"location_type":"canal"}, {})["pool_key"],"")

    def test_constant_target_and_conductance_ablation(self):
        m,p,_=experiment(rows(),CS)
        self.assertNotIn(0,m["residual_bounded"]["active"])
        self.assertNotIn(0,m["residual_bounded"]["targets"])
        self.assertNotIn(2,m["residual_no_conductance"]["active"])
        self.assertEqual(m["residual_bounded"]["persistence_weights"][0],1.)
        self.assertTrue(all(r["prediction"]==r["previous"] for r in p if r["concept"]=="salinity"))

    def test_test_changes_cannot_change_fit(self):
        a=rows()
        b=copy.deepcopy(a)
        for r in b[82:]: r["salinity"]=50; r["water_temperature"]=99
        self.assertEqual(experiment(a,CS)[0],experiment(b,CS)[0])

    def test_window_cache_resume_and_corruption(self):
        task=dict(dataset_id="usgs_water",mode="continuous",site_id="USGS-1",series_id="s",
                  concept="salinity",parameter_code="00480",unit="ppt",vertical_datum="",
                  start_date="2025-01-01",end_date="2025-01-29")
        with tempfile.TemporaryDirectory() as tmp:
            calls=[]
            def fetch(t,request_pause_s=0):
                calls.append(t["start_date"])
                if len(calls)==2: raise AcquisitionError("429")
                return [],[],0,0
            with self.assertRaises(AcquisitionError):
                WindowCache(tmp,"plan").fetch(task,fetcher=fetch)
            c=WindowCache(tmp,"plan")
            self.assertEqual(c.fetch(task,fetcher=fetch),([],[],0,0))
            self.assertEqual((c.hits,c.misses),(1,2))
            self.assertEqual(calls,["2025-01-01","2025-01-15","2025-01-15","2025-01-29"])
            next(Path(tmp).rglob("observations.csv")).write_text("corrupt")
            with self.assertRaisesRegex(ValueError,"cache identity/hash"):
                WindowCache(tmp,"plan").fetch(task,fetcher=fetch)

    def test_rate_reserve_stops_before_network_and_logs_only_allowlist(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"rate.jsonl"
            with monitor_usgs(p,reserve=5):
                _record_rate({"X-RateLimit-Remaining":"5","X-RateLimit-Limit":"1000","X-Api-Key":"secret"},200)
                with self.assertRaisesRegex(AcquisitionError,"reserve reached"):
                    get_bytes("https://api.waterdata.usgs.gov/example")
            self.assertEqual(json.loads(p.read_text())["X-RateLimit-Remaining"],5)
            self.assertNotIn("secret",p.read_text())

    def test_rate_monitor_observes_real_request_path_and_optional_headers(self):
        class Response:
            url="https://api.waterdata.usgs.gov/example"
            status=200
            def __enter__(self): return self
            def __exit__(self,*args): return None
            def read(self,size): return b"ok"
        class Opener:
            def __init__(self):
                self.calls=0
            def open(self,request,timeout):
                self.calls+=1
                response=Response()
                if self.calls==2:
                    response.headers={"X-RateLimit-Remaining":"5","X-RateLimit-Limit":"1000"}
                return response
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"rate.jsonl"
            opener=Opener()
            with patch("urllib.request.build_opener",return_value=opener):
                with monitor_usgs(p,reserve=5):
                    self.assertEqual(get_bytes(Response.url),b"ok")
                    self.assertEqual(get_bytes(Response.url),b"ok")
                    with self.assertRaisesRegex(AcquisitionError,"reserve reached"):
                        get_bytes(Response.url)
                self.assertEqual(opener.calls,2)
            records=[json.loads(line) for line in p.read_text().splitlines()]
            self.assertEqual(len(records),2)
            self.assertNotIn("X-RateLimit-Remaining",records[0])
            self.assertEqual(records[1]["X-RateLimit-Remaining"],5)

    def test_real_offline_biscayne(self):
        root=Path("data/m11/biscayne_v1")
        before=(root/"checkpoint.json").read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            r=run(root,Path(tmp)/"audit")
            self.assertEqual(r["n_sites"],11)
            self.assertEqual(r["n_evaluated"],11)
            self.assertEqual(r["n_original_replayed"],9)
            self.assertEqual(r["n_regional_fits"],0)
            self.assertTrue(r["exploratory_reused_test_period"])
            self.assertEqual((root/"checkpoint.json").read_bytes(),before)
