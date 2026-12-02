import unittest
from datetime import date
import numpy as np
from southfl.m15_dynamics import (TARGETS,DAY,initial,rollout,centered_blocks,seasonal_fit,
    forcing_value,direct_fit,direct_predict,comparisons,HORIZONS,replay_check)

def fixture():
    d=date(2025,12,31);forcing="air";keys=list(TARGETS)+[forcing]
    model=lambda src:dict(features=[[src,1,"level"]],weights=[0.,1.],means=[0.],scales=[1.],delta_scale=1.,bounded=False)
    models={k:{"coupled":model(TARGETS[(i+1)%3])} for i,k in enumerate(TARGETS)}
    b=dict(models=models,closure=dict(states=list(TARGETS),forcing=[forcing]),seasonal={forcing:dict(coef=[0.]*5,rho=.5)})
    vals={k:{d-DAY:float(i),d:float(i+1),d+DAY:999.} for i,k in enumerate(keys)}
    return b,vals,keys,d

class M15DynamicsTests(unittest.TestCase):
    def test_synchronous_updates_and_no_future(self):
        b,v,keys,d=fixture();h=initial(v,keys,d)
        self.assertTrue(all(max(x)==d for x in h.values()))
        rr=rollout(b,h,d,2,"coupled","persistence")
        self.assertEqual([rr[k][d+DAY] for k in TARGETS],[3.,5.,4.])
        self.assertEqual([rr[k][d+2*DAY] for k in TARGETS],[8.,9.,7.])
        v[TARGETS[0]][d+DAY]=-999.
        self.assertEqual(rr,rollout(b,initial(v,keys,d),d,2,"coupled","persistence"))
    def test_conditional_only_requires_prior_forcing(self):
        b,v,keys,d=fixture();h=initial(v,keys,d)
        self.assertIsNotNone(rollout(b,h,d,2,"coupled","observed",v))
        self.assertIsNone(rollout(b,h,d,3,"coupled","observed",v))
        h[keys[0]][d+DAY]=1.
        with self.assertRaises(ValueError):rollout(b,h,d,1,"coupled","persistence")
    def test_missing_initial_history(self):
        b,v,keys,d=fixture();del v[keys[0]][d-DAY]
        self.assertIsNone(initial(v,keys,d))
    def test_forcing_decay(self):
        d=date(2026,1,1);m=dict(coef=[20.,0.,0.,0.,0.],rho=.5)
        self.assertEqual(forcing_value(m,24.,d,d+2*DAY,"seasonal"),21.)
        self.assertEqual(forcing_value(m,24.,d,d+2*DAY,"persistence"),24.)
    def test_block_center_and_gaps(self):
        d=date(2026,1,1);ds=[d,d+DAY,d+10*DAY,d+11*DAY]
        x=centered_blocks(ds,[1.,2.,3.,4.],7,15)
        self.assertEqual(x["block_count"],2);self.assertEqual(x["max_actual_block"],2)
        self.assertAlmostEqual(x["mean_delta"],2.5)
        self.assertLessEqual(x["ci_low"],2.5);self.assertGreaterEqual(x["ci_high"],2.5)
        self.assertFalse(x["adequate_blocks"])
    def test_seasonal_and_direct_ignore_2026(self):
        d=date(2024,1,1);k=TARGETS[0];v={k:{d+i*DAY:float(25+np.sin(i/20)) for i in range(750)}}
        a=seasonal_fit(v[k]);m=direct_fit(v,[k],k,7)
        for t in v[k]:
            if t.year==2026:v[k][t]+=1000.
        self.assertEqual(a,seasonal_fit(v[k]));self.assertEqual(m,direct_fit(v,[k],k,7))
    def test_comparison_rejects_unmatched(self):
        def r(p,o):
            return dict(scope="origin_safe",target=TARGETS[0],horizon=1,policy=p,origin=o,actual=20.,prediction=20.)
        with self.assertRaises(ValueError):comparisons([r("persistence","2026-01-01"),r("self_recursive","2026-01-02")])

    def test_replay_detects_drift(self):
        rows=[];old=[]
        for k in TARGETS:
            for p,q in (("coupled_seasonal_forcing","coupled"),("coupled_persistence_forcing","coupled"),("local_recursive","matched_local"),("self_recursive","matched_self")):
                rows.append(dict(target=k,target_date="2026-01-03",scope="origin_safe",horizon=1,policy=p,actual=20.,prediction=21.))
            for p in ("coupled","matched_local","matched_self"):
                old.append(dict(target=k,date="2026-01-03",policy=p,actual="20",prediction="21"))
        self.assertEqual(len(replay_check(rows,old)),12)
        old[0]["prediction"]="22"
        with self.assertRaises(ValueError):replay_check(rows,old)

    def test_observed_forcing_only_changes_conditional_path(self):
        b,v,keys,d=fixture()
        for k in TARGETS:
            b["models"][k]["coupled"]["features"]=[["air",1,"level"]]
        hist=initial(v,keys,d)
        a=rollout(b,hist,d,2,"coupled","seasonal")
        o=rollout(b,hist,d,2,"coupled","observed",v)
        v["air"][d+DAY]=-999.
        self.assertEqual(a,rollout(b,initial(v,keys,d),d,2,"coupled","seasonal"))
        q=rollout(b,hist,d,2,"coupled","observed",v)
        self.assertEqual(o[TARGETS[0]][d+DAY],q[TARGETS[0]][d+DAY])
        self.assertNotEqual(o[TARGETS[0]][d+2*DAY],q[TARGETS[0]][d+2*DAY])
