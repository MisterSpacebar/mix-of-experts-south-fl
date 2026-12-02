import unittest
from datetime import date
import numpy as np
from southfl.m15_dynamics import TARGETS,DAY
from southfl.m15_probability import (sample_blocks,simulate,classify,crps,probability_metrics,state_metrics,
    state_library,STATES,METHODS)
def fixture():
    d=date(2025,1,1);forcing="air|air_temperature";keys=list(TARGETS)+[forcing]
    m=dict(features=[[forcing,1,"level"]],weights=[0.,.1],means=[0.],scales=[1.],delta_scale=1.,bounded=False)
    b=dict(models={k:{"coupled":m,"local_matched":m} for k in TARGETS},
           closure=dict(states=list(TARGETS),forcing=[forcing]),
           seasonal={k:dict(coef=[20.,0.,0.,0.,0.],rho=.5) for k in keys})
    hist={k:{d-DAY:20.,d:20.} for k in keys}
    return b,hist,d
class ProbabilityTests(unittest.TestCase):
    def test_blocks_preserve_joint_and_no_gaps(self):
        d=date(2025,1,1)
        rr=[(d+DAY*i,[i,2*i]) for i in (0,1,2,5,6,7,8)]
        x,n=sample_blocks(rr,6,20,np.random.default_rng(1),3)
        self.assertEqual(n,3)
        self.assertTrue(np.all(x[:,:,1]==2*x[:,:,0]))
        self.assertTrue(np.all(np.diff(x[:,:3,0],axis=1)==1))
        self.assertTrue(np.all(np.diff(x[:,3:,0],axis=1)==1))
    def test_zero_noise_matches_deterministic(self):
        from southfl.m15_dynamics import rollout
        b,h,d=fixture();x=simulate(b,h,d,np.zeros((2,4,7)))
        r=rollout(b,h,d,4,"coupled","seasonal")
        for i,k in enumerate(TARGETS):
            np.testing.assert_allclose(x[0,:,i],[r[k][d+DAY*j] for j in range(5)])
    def test_scenario_is_offset_not_accumulating(self):
        b,h,d=fixture();noise=np.zeros((3,6,7))
        a=simulate(b,h,d,noise);s=simulate(b,h,d,noise,scenario=(2.,0.))
        np.testing.assert_allclose(s[:,3:,3]-a[:,3:,3],2.)
        np.testing.assert_allclose(s[:,1,:3],a[:,1,:3])
    def test_joint_noise_reproducible(self):
        b,h,d=fixture();n=np.random.default_rng(4).normal(size=(4,3,7))
        np.testing.assert_array_equal(simulate(b,h,d,n),simulate(b,h,d,n))
        h[TARGETS[0]][d+DAY]=99.
        with self.assertRaises(ValueError):simulate(b,h,d,n)
    def test_crps_and_state_priority(self):
        self.assertEqual(crps([2.,2.],3.),1.)
        self.assertAlmostEqual(crps([0.,2.],1.),.5)
        th=dict(anomaly=2.,change=1.)
        self.assertEqual(list(classify([20.,22.,24.,18.],[20.,20.,20.,20.],20.,th)),[0,1,2,3])
    def test_markov_rows_normalized_and_gaps(self):
        b,h,d=fixture()
        v={k:{d+DAY*i:20.+np.sin(i) for i in (0,1,2,5,6,7)} for k in TARGETS}
        th,m,rows,runs=state_library(b,v)
        for k in TARGETS:
            np.testing.assert_allclose(np.asarray(m[k]["probability"]).sum(1),1.)
            self.assertEqual(np.asarray(m[k]["counts"]).sum(),2)
        self.assertTrue(any(x["right_censored"] for x in runs))
    def test_probability_masks_must_match(self):
        r=dict(target=TARGETS[0],horizon=1,origin="2026-01-02",actual=20.,mean=20.,median=20.,crps=0.,outside_bound_fraction=0.,
            q25=19.,q75=21.,q10=18.,q90=22.,q025=17.,q975=23.)
        rows=[dict(r,policy=m) for m in METHODS]
        self.assertTrue(all(x["coverage_95"]==1 for x in probability_metrics(rows)))
        rows[-1]["origin"]="2026-01-03"
        with self.assertRaises(ValueError):probability_metrics(rows)
