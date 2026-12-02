import gzip
import json
import tempfile
import unittest
from pathlib import Path

from southfl.m14_sync import (RawCache, make_plan, task_rows, interval_status, audit, execute_task, LIMIT)
from southfl.regional_pipeline import Stages
from southfl.net import AcquisitionError


class M14SyncTests(unittest.TestCase):
    def test_frozen_budget_and_monthly_route(self):
        tasks=make_plan()
        self.assertEqual(len(tasks),498)
        self.assertEqual(len({t["url"] for t in tasks}),len(tasks))
        self.assertFalse(any("waterdata.usgs.gov" in t["url"] for t in tasks))
        self.assertTrue(any("/Oct/42095a2026.txt.gz" in t["url"] for t in tasks))
        self.assertFalse(any(t["kind"]=="coops" and t["year"]==2025 for t in tasks))

    def test_cache_preserves_bytes_and_offline_reuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            a=RawCache(p/"new",p/"old",fetch=lambda u:b"source")
            raw,m=a.read("https://example.test/file")
            self.assertEqual(a.requests,1)
            b=RawCache(p/"new",p/"old",offline=True)
            self.assertEqual(b.read("https://example.test/file",m["sha256"])[0],raw)
            self.assertEqual(b.requests,0)
            (p/"new"/m["cache_key"]/"response.bin").write_bytes(b"corrupted")
            with self.assertRaises(ValueError):b.read("https://example.test/file")

    def test_offline_miss_not_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            a=RawCache(Path(tmp)/"new",Path(tmp)/"old",offline=True)
            with self.assertRaises(AcquisitionError):a.read("https://example.test/file")

    def test_monthly_bounds_and_role(self):
        t=next(t for t in make_plan() if t["kind"]=="ndbc" and t["sid"]=="42095" and t["start"]=="2026-01-01")
        def sample(month):
            text="#YYYY MM DD hh mm WTMP WVHT\n"+"".join(f"2026 {month:02d} 01 {h:02d} 00 22 1\n" for h in range(24))
            return gzip.compress(text.encode())
        inv={"NOAA-NDBC-42095":{"region":"lower_keys","environment":"offshore_wave_buoy"}}
        rows=task_rows(t,sample(1),inv)
        self.assertEqual(len(rows),2)
        self.assertTrue(all(x["role"]=="reserved_marine_candidate" for x in rows))
        with self.assertRaises(ValueError):task_rows(t,sample(2),inv)

    def test_interval_evidence_is_not_single_block(self):
        rows=[dict(block_days=b,ci_low=-2,ci_high=-1) for b in (3,7,14)]
        self.assertEqual(interval_status(rows),"all_configurations_favor")
        rows[1]["ci_high"]=.1
        self.assertEqual(interval_status(rows),"mixed_or_inconclusive")
        self.assertEqual(interval_status(rows[:2]),"insufficient")

    def test_404_checkpoint_reuse_and_missing_raw_guard(self):
        task=next(t for t in make_plan() if t["kind"]=="ndbc")
        calls=[]
        def fetch(url):
            calls.append(url)
            raise AcquisitionError("HTTP 404 for www.ndbc.noaa.gov")
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            cache=RawCache(p/"raw",p/"old",fetch=fetch)
            st=Stages(p/"run",{"protocol":"fixture"},False)
            q=st.run(task["task_id"],lambda path:execute_task(path,task,cache,{},None))
            self.assertEqual(json.loads((q/"manifest.json").read_text())["status"],"archive_route_404")
            st=Stages(p/"run",{"protocol":"fixture"},True)
            st.run(task["task_id"],lambda path:execute_task(path,task,cache,{},None))
            self.assertEqual(len(calls),1)
            with self.assertRaises(AcquisitionError):
                cache.read("https://example.test/missing",allow_fetch=False)
            self.assertEqual(len(calls),1)

    def test_real_evidence_audit(self):
        root=Path(__file__).resolve().parents[1]
        if not (root/"data/m13/coupling_v1/manifest.json").exists():self.skipTest("M13 output absent")
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"audit"
            priority=audit(root,p)
            m=json.loads((p/"manifest.json").read_text())
            self.assertEqual(len(priority),5)
            self.assertEqual(m["prior_registry_entries"],318)
            self.assertEqual(m["m13_policy_entries"],938)
            self.assertEqual(m["external_coefficients"],320)
            self.assertEqual(m["independently_confirmed_new_edges"],0)
