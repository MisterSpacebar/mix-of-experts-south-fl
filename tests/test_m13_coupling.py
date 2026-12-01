import csv
import hashlib
import json
import tempfile
import unittest
from unittest.mock import patch
from datetime import date,timedelta
from pathlib import Path

import numpy as np
from southfl.m13_alignment import Series
from southfl.m13_coupling import (DAY,block_indices,choose_gate,evaluate_target,fit,
    load_alignment,plan_target,rows_for,schedule,split_window,value)


def synthetic():
    start=date(2025,1,1)
    x=Series("x","west","weather","wind_speed","m/s","","","test","x","25","-81")
    y=Series("y","east","water","water_temperature","degC","","","test","y","25","-80")
    z=Series("z","east","water","salinity","ppt","","","test","z","25","-80")
    rng=np.random.default_rng(13)
    vals=rng.normal(size=160)
    for i,v in enumerate(vals):
        d=start+i*DAY
        x.values[d]=float(v)
        y.values[d]=20. if i<2 else y.values[d-DAY]+float(vals[i-1]-vals[i-2])
        z.values[d]=float(rng.normal())
    return {s.key:s for s in (x,y,z)},x,y,z,split_window("2025-01-01","2025-06-09")


class CouplingTests(unittest.TestCase):
    def test_positive_lag_and_gap(self):
        s,x,y,z,b=synthetic()
        t=b[0]+5*DAY
        self.assertEqual(value(s,(x.key,1,"change"),t,b[0]),x.values[t-DAY]-x.values[t-2*DAY])
        del x.values[t-2*DAY]
        self.assertIsNone(value(s,(x.key,1,"change"),t,b[0]))
        with self.assertRaises(ValueError):value(s,(x.key,0,"level"),t,b[0])

    def test_selection_does_not_see_validation_or_test_outcomes(self):
        s,x,y,z,b=synthetic()
        p=plan_target(s,y,b)
        self.assertTrue(p["external"])
        self.assertEqual(p["external"][0]["feature"],(x.key,1,"change"))
        for d in y.values:
            if d>b[1]:y.values[d]*=-100
        q=plan_target(s,y,b)
        self.assertEqual(p["external"],q["external"])
        self.assertEqual(p["local"],q["local"])

    def test_fits_and_gate_frozen_against_test_perturbation(self):
        s,x,y,z,b=synthetic()
        p=plan_target(s,y,b)
        a=evaluate_target(s,y,p,1)
        for d in y.values:
            if d>b[2]:y.values[d]+=100
        c=evaluate_target(s,y,p,1)
        self.assertEqual(a["models"],c["models"])
        self.assertEqual(a["gate"],c["gate"])
        self.assertEqual(sum(a["gate"].values()),1.)
        self.assertEqual(a["status"],"evaluated_coupled")
        full=[r for r in a["predictions"] if r["scope"]=="full" and r["model"]=="hierarchical_blend"]
        self.assertEqual(len(full),p["counts"][2])

    def test_missing_external_uses_full_date_fallback(self):
        s,x,y,z,b=synthetic()
        p=plan_target(s,y,b)
        d=b[2]+2*DAY
        del x.values[d-DAY]
        a=evaluate_target(s,y,p,2)
        pp={r["model"]:r for r in a["predictions"] if r["date"]==d.isoformat() and r["scope"]=="full"}
        self.assertTrue(pp["coupled"]["fallback"])
        self.assertEqual(pp["coupled"]["prediction"],pp["local_full"]["prediction"])
        self.assertFalse(any(r["date"]==d.isoformat() and r["scope"]=="matched" for r in a["predictions"]))

    def test_matched_training_and_test_dates(self):
        s,x,y,z,b=synthetic()
        a=evaluate_target(s,y,plan_target(s,y,b),3)
        self.assertEqual(a["models"]["coupled"]["train_pairs"],a["models"]["local_matched"]["train_pairs"])
        rows=a["predictions"]
        dates=lambda model:{r["date"] for r in rows if r["scope"]=="matched" and r["model"]==model}
        self.assertEqual(dates("coupled"),dates("local_matched"))
        self.assertEqual(dates("coupled"),dates("persistence"))

    def test_blocks_do_not_bridge_gaps_and_gate_ties(self):
        d=date(2025,1,1)
        days=[d,d+DAY,d+10*DAY,d+11*DAY]
        idx,maxlen=block_indices(days,7,np.random.default_rng(3))
        self.assertEqual(maxlen,2)
        for i in (0,2):self.assertEqual(days[idx[i+1]]-days[idx[i]],DAY)
        g=choose_gate([{"persistence":1,"local_full":1}],[1],["persistence","local_full"])
        self.assertEqual(g,{"persistence":1.,"local_full":0.})

    def test_end_to_end_synthetic_snapshot(self):
        from southfl.m13_coupling import run
        s,x,y,z,b=synthetic()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            old=root/"data/m12/recovery_v1"
            reg=old/"stages/integration/attempt_01/expert_registry.csv"
            reg.parent.mkdir(parents=True)
            reg.write_text("expert_id,status\nprior,trained\n",encoding="utf-8")
            h=hashlib.sha256(reg.read_bytes()).hexdigest()
            (old/"checkpoint.json").write_text(json.dumps({"stages":{"integration":{"files":{"expert_registry.csv":h}}}}))
            out=root/"data/m13/result"
            with patch("southfl.m13_coupling.load_alignment",return_value=(s,{})), \
                 patch("southfl.m13_coupling.WINDOWS",{"synthetic":("2025-01-01","2025-06-09")}), \
                 patch("southfl.m13_coupling.N_BOOT",8):
                summary=run(root,root/"data/m13/alignment",out)
            self.assertGreater(summary["coupled_eligible"],0)
            self.assertEqual(summary["prior_registry_entries"],1)
            self.assertTrue((out/"atlas.html").exists())
            self.assertTrue((out/"visuals/lag_heatmap.svg").exists())
            self.assertTrue(any((out/"visuals").glob("*_network.svg")))
            for path,h in summary["outputs"].items():
                self.assertEqual(hashlib.sha256((out/path).read_bytes()).hexdigest(),h)

    def test_committed_alignment_replay(self):
        root=Path(__file__).resolve().parents[1]
        aligned=root/"data/m13/alignment_v1"
        if not (aligned/"manifest.json").exists():self.skipTest("alignment absent")
        s,lineage=load_alignment(root,aligned)
        self.assertEqual(len(s),107)
        self.assertEqual(sum(len(v.values) for v in s.values()),28518)
        self.assertTrue(lineage)
