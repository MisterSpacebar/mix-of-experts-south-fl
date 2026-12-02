import unittest
from datetime import date
import numpy as np
from southfl.m13_alignment import Series
from southfl.m14_temporal import (feature,train_bundle,evaluate,bounds,gate_fit,gate_predict,read_series,compare,metrics,DAY)
def fixture():
    x=Series("NOAA-NDBC-X","west","meteorological_platform","wind_speed","m/s","","","test","x","25","-81")
    y=Series("NOAA-COOPS-Y","east","coastal_gauge","water_temperature","degC","","","test","y","25","-80")
    z=Series("NOAA-COOPS-Y","east","coastal_gauge","air_temperature","degC","","","test","z","25","-80")
    rng=np.random.default_rng(14);v=rng.normal(size=180);d=date(2024,1,1)
    for i,q in enumerate(v):
        t=d+i*DAY;x.values[t]=float(q);y.values[t]=20. if i<2 else y.values[t-DAY]+float(v[i-1]-v[i-2]);z.values[t]=float(20+rng.normal())
    s={a.key:a for a in (x,y,z)}
    return s,{k:"UTC" for k in s},x,y,z,("2024-01-01","2024-03-10","2024-04-05","2024-05-05","2024-06-28")
class M14TemporalTests(unittest.TestCase):
    def test_feature_lags_gap_and_local_day(self):
        s,b,x,y,z,bb=fixture();t=date(2024,1,10);start=date(2024,1,1)
        self.assertEqual(feature(s,b,y,(z.key,1,"air_water_gap"),t,start),z.values[t-DAY]-y.values[t-DAY])
        self.assertAlmostEqual(feature(s,b,y,(x.key,1,"mean7"),t,start),sum(x.values[t-DAY*i] for i in range(1,8))/7)
        del x.values[t-DAY*3];self.assertIsNone(feature(s,b,y,(x.key,1,"mean7"),t,start))
        with self.assertRaises(ValueError):feature(s,b,y,(x.key,0,"level"),t,start)
        b[x.key]="source_local_day_label_lag_at_least_2"
        with self.assertRaises(ValueError):feature(s,b,y,(x.key,1,"level"),t,start)
    def test_test_values_cannot_change_bundle(self):
        s,b,x,y,z,bb=fixture();a=train_bundle(s,b,y,bb);self.assertTrue(a["selected"])
        for v in s.values():
            for d in v.values:
                if d>bounds(bb)[3]:v.values[d]+=1000
        self.assertEqual(a,train_bundle(s,b,y,bb))
    def test_gate_outcomes_do_not_change_models(self):
        s,b,x,y,z,bb=fixture();a=train_bundle(s,b,y,bb)
        for d in y.values:
            if d>bounds(bb)[2]:y.values[d]+=100
        c=train_bundle(s,b,y,bb);self.assertEqual(a["selected"],c["selected"]);self.assertEqual(a["models"],c["models"])
    def test_fallback_and_matched_dates(self):
        s,b,x,y,z,bb=fixture();a=train_bundle(s,b,y,bb);t=bounds(bb)[3]+DAY*3
        for f in a["selected"]:
            key,lag,mode=f["feature"];s[key].values.pop(t-DAY*lag,None)
        rows,st=evaluate(a,s,b,"marine","rolling_1");q=[r for r in rows if r["date"]==t.isoformat()]
        self.assertTrue(any(r["policy"]=="coupled" and r["scope"]=="full" and r["fallback_weight"]==1 for r in q))
        self.assertFalse(any(r["scope"]=="matched" for r in q))
        self.assertEqual(sum(r["scope"]=="full" and r["policy"]=="full_regime" for r in rows),st["test_pairs"])
        ds=lambda k:{r["date"] for r in rows if r["scope"]=="matched" and r["policy"]==k}
        self.assertEqual(ds("coupled"),ds("matched_local"))
    def test_gate_shrinkage_and_unknown(self):
        rows=[(date(2024,1,1),0,1,[0])]*20;pp=[{"persistence":0.,"local":1.}]*20
        g=gate_fit(rows,pp,["persistence","local"],["high_change"]*20)
        self.assertEqual(g["global"]["local"],1.)
        self.assertEqual(gate_predict(g,pp[0],{"persistence":True,"local":False},"unknown",True),(1.,1.))
        self.assertNotIn("low_change",g["regimes"])
    def test_reserved_role_guard(self):
        r=dict(site_id="NOAA-COOPS-Y",region="east",environment="coastal_gauge",concept="water_temperature",unit="degC",datum="",placement="",date="2026-01-01",value="20",source_task="test",time_basis="UTC",role="reserved_marine_candidate")
        with self.assertRaises(ValueError):read_series([r],{},False)
        self.assertEqual(len(read_series([r],{},True)[0]),1);r["role"]="development"
        with self.assertRaises(ValueError):read_series([r],{},True)
        with self.assertRaises(ValueError):read_series([r],{},False)
    def test_local_enhancement_matched_ablation(self):
        s,b,x,y,z,bb=fixture();a=train_bundle(s,b,y,bb);rows,_=evaluate(a,s,b,"marine","rolling_1")
        self.assertEqual(a["models"]["local_basic_matched"]["train_pairs"],a["models"]["local_enhanced"]["train_pairs"])
        ds=lambda k:{r["date"] for r in rows if r["scope"]=="local_matched" and r["policy"]==k}
        self.assertTrue(ds("local_enhanced"))
        self.assertEqual(ds("local_enhanced"),ds("local_basic_matched"))
        self.assertEqual(ds("local_enhanced"),ds("persistence"))
    def test_matched_comparison_guard(self):
        s,b,x,y,z,bb=fixture();a=train_bundle(s,b,y,bb);rows,st=evaluate(a,s,b,"marine","rolling_1")
        self.assertTrue(metrics(rows));self.assertTrue(compare(rows))
        bad=[r for r in rows if not (r["scope"]=="full" and r["policy"]=="local_regime" and r["date"]==rows[0]["date"])]
        with self.assertRaises(ValueError):compare(bad)
