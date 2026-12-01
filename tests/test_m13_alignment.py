import hashlib
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from southfl.m13_alignment import Archive, Series, alignment, add_panel, counts_and_correlation, load_sources

D = date(2024, 1, 1)
DAY = timedelta(days=1)


class M13AlignmentTests(unittest.TestCase):
    def test_gap_and_future_leakage(self):
        x = {D + i * DAY: float(i * i % 17) for i in range(120)}
        y = {D: 0.0, D + DAY: 0.0}
        for i in range(2, 120):
            t = D + i * DAY
            y[t] = y[t - DAY] + x[t - DAY] - x[t - 2 * DAY]
        counts, r = counts_and_correlation(x, y, D, D + 119 * DAY, 1)
        self.assertAlmostEqual(r, 1.0)
        changed = {d: v if d < D + 72 * DAY else v * -999 for d, v in y.items()}
        self.assertEqual((counts, r), counts_and_correlation(x, changed, D, D + 119 * DAY, 1))
        del x[D + 10 * DAY]
        new_counts, _ = counts_and_correlation(x, y, D, D + 119 * DAY, 1)
        self.assertEqual(new_counts[0], counts[0] - 2)
        with self.assertRaises(ValueError):
            counts_and_correlation(x, y, D, D + 119 * DAY, 0)

    def test_noncontemporaneous_never_couples(self):
        a = Series("bay", "florida_bay", "nps_bay_monitoring", "water_temperature", "degC", "", "", "m12.7", "a")
        b = Series("reef", "upper_keys", "in_situ_reef", "water_temperature", "degC", "", "", "m12.7", "b")
        a.values[D] = 25
        b.values[D + 366 * DAY] = 25
        pairs, lag = alignment({a.key: a, b.key: b})
        self.assertEqual(pairs[0]["shared_days"], 0)
        self.assertTrue(all(r["status"] == "insufficient_or_constant" for r in lag))

    def test_hash_and_checkout_line_endings(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.csv"
            path.write_bytes(b"a,b\r\n1,2\r\n")
            a = Archive(tmp)
            expected = hashlib.sha256(b"a,b\n1,2\n").hexdigest()
            self.assertEqual(a.rows("sample.csv", expected), [{"a": "1", "b": "2"}])
            self.assertEqual(a.lineage["sample.csv"]["match"], "recorded_line_endings")
            path.write_bytes(b"a,b\r\n1,3\r\n")
            with self.assertRaises(ValueError):
                a.rows("sample.csv", expected)

    def test_duplicate_dates_and_site_concept_rejected(self):
        kwargs = dict(site="s", region="r", environment="usgs_station",
                      concepts=["water_temperature"], units={"water_temperature": "degC"},
                      datums={}, placements={}, source="m11", path="p")
        row = dict(site_id="s", date="2024-01-01", water_temperature="1", n_water_temperature="96")
        with self.assertRaises(ValueError):
            add_panel({}, [row, row], **kwargs)
        out = {}
        add_panel(out, [row], **kwargs)
        with self.assertRaises(ValueError):
            add_panel(out, [row], **kwargs)

    def test_committed_snapshot(self):
        root = Path(__file__).resolve().parents[1]
        if not (root / "data/m12/recovery_v1/checkpoint.json").exists():
            self.skipTest("M12.7 snapshot not present")
        series, lineage = load_sources(root)
        self.assertEqual(len({s.site for s in series.values() if s.source == "m10"}), 8)
        self.assertEqual(len({s.site for s in series.values() if s.source == "m11"}), 11)
        self.assertEqual(len({s.site for s in series.values() if s.source == "m12"}), 4)
        self.assertEqual(len({s.site for s in series.values() if s.environment == "nps_bay_monitoring"}), 6)
        self.assertEqual(len({s.site for s in series.values() if s.environment == "meteorological_platform"}), 3)
        self.assertEqual(len({s.site for s in series.values() if s.environment == "in_situ_reef"}), 10)
        self.assertTrue(any(s.environment == "in_situ_reef" and not s.values for s in series.values()))
        self.assertTrue(lineage)
