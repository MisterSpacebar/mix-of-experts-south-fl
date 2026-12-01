"""M13 offline observed-day alignment and training-only lag screen."""
from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import math
import statistics
from dataclasses import dataclass, field
from datetime import date, timedelta
from itertools import combinations
from pathlib import Path

DAY = timedelta(days=1)
LAGS = (1, 2, 3, 7)
MIN_COUNTS = (35, 15, 15)


@dataclass
class Series:
    site: str
    region: str
    environment: str
    concept: str
    unit: str
    datum: str
    placement: str
    source: str
    path: str
    latitude: str = ""
    longitude: str = ""
    values: dict[date, float] = field(default_factory=dict)

    @property
    def key(self):
        return self.site + "|" + self.concept

    @property
    def category(self):
        if self.environment == "in_situ_reef":
            return "reef_thermal"
        if self.concept in {"air_temperature", "air_pressure", "wind_speed"}:
            return "meteorology"
        if self.concept in {"water_level", "gage_height", "discharge", "stream_stage", "groundwater_elevation", "stream_stage_elevation", "water_velocity"}:
            return "hydrology"
        if self.concept == "wave_height":
            return "oceanography"
        return "water_quality"


class Archive:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.lineage = {}

    def path(self, relative):
        p = (self.root / str(relative).replace(chr(92), "/")).resolve()
        if not p.is_relative_to(self.root):
            raise ValueError("path escapes repository")
        return p

    def read(self, relative, expected=None):
        p = self.path(relative)
        raw = p.read_bytes()
        actual = hashlib.sha256(raw).hexdigest()
        match = "recorded_exact" if expected else "snapshot_recorded"
        if expected and actual != expected:
            # Git checkout may normalize only line endings. Require the
            # recorded digest to match an exact LF/CRLF reconstruction.
            lf = raw.replace(b"\r\n", b"\n")
            crlf = lf.replace(b"\n", b"\r\n")
            if p.suffix not in {".csv", ".json"} or not any(
                hashlib.sha256(v).hexdigest() == expected for v in (lf, crlf)
            ):
                raise ValueError(f"source hash mismatch: {relative}")
            match = "recorded_line_endings"
        key = p.relative_to(self.root).as_posix()
        self.lineage[key] = {"sha256": actual, "expected_sha256": expected, "match": match}
        return raw.decode("utf-8-sig")

    def rows(self, relative, expected=None):
        reader = csv.DictReader(io.StringIO(self.read(relative, expected), newline=""))
        if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ValueError(f"invalid CSV schema: {relative}")
        rows = list(reader)
        if any(None in row or None in row.values() for row in rows):
            raise ValueError(f"ragged CSV: {relative}")
        return rows

    def json(self, relative, expected=None):
        return json.loads(self.read(relative, expected))


def kv(s):
    return dict(part.split("=", 1) for part in s.split(";") if "=" in part)


def one(rows, **fields):
    found = [r for r in rows if all(r[k] == v for k, v in fields.items())]
    if len(found) != 1:
        raise ValueError(f"expected unique metadata: {fields}")
    return found[0]


def stage_path(base, stage, file):
    if stage["status"] != "complete" or file not in stage["files"]:
        raise ValueError(f"incomplete stage/file: {base}/{file}")
    return f'{base}/{stage["path"]}/{file}', stage["files"][file]


def add_panel(out, rows, *, site, region, environment, concepts, units, datums,
              placements, source, path, lat="", lon=""):
    if any(r["site_id"] != site for r in rows):
        raise ValueError(f"unexpected site: {path}")
    seen = set()
    for r in rows:
        d = date.fromisoformat(r["date"])
        if d in seen:
            raise ValueError(f"duplicate daily date: {site} {d}")
        seen.add(d)
    for concept in concepts:
        if not units.get(concept):
            raise ValueError(f"missing native unit: {site} {concept}")
        s = Series(site, region or "unknown", environment, concept, units[concept],
                   datums.get(concept, ""), placements.get(concept, ""), source, path,
                   str(lat or ""), str(lon or ""))
        for r in rows:
            d = date.fromisoformat(r["date"])
            v = float(r[concept])
            if not math.isfinite(v) or int(r["n_" + concept]) <= 0:
                raise ValueError(f"invalid daily value/count: {site} {concept} {d}")
            s.values[d] = v
        if s.key in out:
            raise ValueError(f"duplicate site/concept: {s.key}")
        out[s.key] = s


def load_sources(root):
    a, out = Archive(root), {}
    # M10: use the expanded cohort's exact corrected panel paths, not older
    # superseded attempts; retain all station panels, not only pooled sites.
    m10 = "data/m10/cohort_expanded_v1"
    cohort = a.rows(m10 + "/station_cohort.csv")
    snapshots = a.json(m10 + "/manifest.json")["snapshots"]
    snapshots = {k.replace(chr(92), "/"): v for k, v in snapshots.items()}
    for c in cohort:
        path = c["daily_path"].replace(chr(92), "/")
        parent = str(Path(path).parent.as_posix())
        meta = one(a.rows(parent + "/panel_readiness.csv",
                          snapshots[parent]["panel_readiness"]),
                   site_id=c["site_id"], panel_id=c["panel_id"])
        add_panel(out, a.rows(path, c["daily_sha256"]), site=c["site_id"],
                  region=c["primary_region"], environment="usgs_station",
                  concepts=meta["concepts"].split(";"), units=kv(meta["concept_units"]),
                  datums=kv(meta["concept_datums"]), placements=kv(c["sensor_positions"]),
                  source="m10", path=path, lat=c["latitude"], lon=c["longitude"])

    m11 = "data/m11/biscayne_v1"
    stages = a.json(m11 + "/checkpoint.json")["stages"]
    shortlist = a.rows(*stage_path(m11, stages["plan"], "shortlist.csv"))
    for key, stage in sorted(stages.items()):
        if not key.endswith("_daily"):
            continue
        rows = a.rows(*stage_path(m11, stage, "panel_readiness.csv"))
        plan = a.rows(*stage_path(m11, stages[key[:-6] + "_history"], "history_plan_used.csv"))
        for meta in rows:
            site = meta["site_id"]
            c = one(shortlist, site_id=site)
            path, digest = stage_path(m11, stage, meta["panel_id"] + ".csv")
            positions = {}
            for concept, series_id in kv(meta["source_series_ids"]).items():
                matches = [p for p in plan if p["site_id"] == site and p["concept"] == concept and p["series_id"] == series_id]
                positions[concept] = matches[0].get("sublocation_identifier", "") if len(matches) == 1 else ""
            add_panel(out, a.rows(path, digest), site=site, region=meta["region"],
                      environment="usgs_station", concepts=meta["concepts"].split(";"),
                      units=kv(meta["concept_units"]), datums=kv(meta["concept_datums"]),
                      placements=positions, source="m11", path=path,
                      lat=c["latitude"], lon=c["longitude"])

    # M12: select the evaluated coastal/buoy archives and the recovery
    # versions of meteorology and bay archives; never double count an old
    # unsuccessful archive route as an independent source.
    for base, source in (("data/m12/marine_v1", "m12"),
                         ("data/m12/recovery_v1", "m12.7")):
        stages = a.json(base + "/checkpoint.json")["stages"]
        for key, stage in sorted(stages.items()):
            if source == "m12" and not (key.startswith("coops_") or key == "ndbc_42095"):
                continue
            if source == "m12.7" and not key.startswith(("bay_", "met_")):
                continue
            m = a.json(*stage_path(base, stage, "manifest.json"))
            if m["status"] != "evaluated":
                raise ValueError(f"expected evaluated source: {key}")
            p, digest = stage_path(base, stage, "daily.csv")
            station, metadata = m["station"], m["metadata"]
            placements = {}
            if "archive_reported_depth_m" in metadata:
                depth = metadata["archive_reported_depth_m"]
                if depth is not None:
                    placements = {c: f"reported {depth} m; reference unverified" for c in m["concepts"]}
            add_panel(out, a.rows(p, digest), site=m["site_id"], region=station["region"],
                      environment=station["environment"], concepts=m["concepts"],
                      units=m["units"], datums={"water_level": "MSL"} if key.startswith("coops_") else {},
                      placements=placements, source=source, path=p,
                      lat=metadata.get("latitude"), lon=metadata.get("longitude"))
        if source == "m12.7":
            stage = stages["reef"]
            p, digest = stage_path(base, stage, "daily.csv")
            rows = a.rows(p, digest)
            inventory = a.rows(*stage_path(base, stage, "inventory.csv"))
            if {r["site_id"] for r in rows} - {c["site_id"] for c in inventory}:
                raise ValueError("unregistered reef site")
            for c in inventory:
                site = c["site_id"]
                add_panel(out, [r for r in rows if r["site_id"] == site], site=site,
                          region=c["region"], environment=c["environment"],
                          concepts=["water_temperature"], units={"water_temperature": "degC"},
                          datums={}, placements={"water_temperature": "reported site depth " + c["reported_site_depth_ft"] + " ft; not verified sensor depth"},
                          source=source, path=p, lat=c["latitude"], lon=c["longitude"])
                if len(out[site + "|water_temperature"].values) != int(c["complete_days"]):
                    raise ValueError(f"reef inventory count mismatch: {site}")
    return out, a.lineage


def consecutive(days):
    return sum(d - DAY in days for d in days)


def counts_and_correlation(x, y, start, end, lag):
    """Predict target day t from source change ending at t-lag, never t."""
    if lag < 1:
        raise ValueError("lag must be positive")
    if end < start:
        return (0, 0, 0), None
    n = (end - start).days + 1
    train_end = start + DAY * (n * 3 // 5 - 1)
    val_end = start + DAY * (n * 4 // 5 - 1)
    xs, ys, counts = [], [], [0, 0, 0]
    for t in sorted(y):
        s = t - DAY * lag
        # Entire lagged change must occur inside the common calendar window.
        if not start <= s - DAY or not t <= end:
            continue
        if t - DAY not in y or s not in x or s - DAY not in x:
            continue
        i = 0 if t <= train_end else 1 if t <= val_end else 2
        counts[i] += 1
        if i == 0:
            xs.append(x[s] - x[s - DAY])
            ys.append(y[t] - y[t - DAY])
    r = None
    if len(xs) >= MIN_COUNTS[0] and max(xs) != min(xs) and max(ys) != min(ys):
        r = statistics.correlation(xs, ys)
    return tuple(counts), r


def alignment(series):
    overlaps, screens = [], []
    for a, b in combinations(sorted(series.values(), key=lambda s: s.key), 2):
        if a.site == b.site:
            continue
        cross_region = a.region != b.region and "unknown" not in (a.region, b.region)
        cross_category = a.category != b.category
        cross_environment = a.environment != b.environment
        if not (cross_region or cross_category or cross_environment):
            continue
        da, db = set(a.values), set(b.values)
        common = da & db
        start = max(min(da), min(db)) if da and db else None
        end = min(max(da), max(db)) if da and db else None
        valid_window = start is not None and start <= end
        overlaps.append(dict(a=a.key, b=b.key, cross_region=cross_region,
                             cross_category=cross_category, cross_environment=cross_environment,
                             shared_days=len(common), consecutive_shared_pairs=consecutive(common),
                             window_start=start if valid_window else "", window_end=end if valid_window else "",
                             status="same_date_evidence" if common else "no_same_date_evidence"))
        for x, y in ((a, b), (b, a)):
            for lag in LAGS:
                counts, r = counts_and_correlation(x.values, y.values, start, end, lag) if valid_window else ((0, 0, 0), None)
                ready = all(c >= m for c, m in zip(counts, MIN_COUNTS)) and r is not None
                screens.append(dict(source=x.key, target=y.key, lag_days=lag,
                                    train_pairs=counts[0], validation_pairs=counts[1], test_pairs=counts[2],
                                    train_change_r=r if r is not None else "",
                                    status="candidate_not_validated" if ready else "insufficient_or_constant"))
    return overlaps, screens


def write_csv(path, rows, fields):
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def run(root, out):
    root, out = Path(root).resolve(), Path(out).resolve()
    if out.exists():
        raise FileExistsError(f"choose a new output directory: {out}")
    if any(out == root / f"data/m{m}" or (root / f"data/m{m}") in out.parents for m in (10, 11, 12)):
        raise ValueError("cannot write inside an earlier milestone")
    series, lineage = load_sources(root)
    overlaps, screens = alignment(series)
    inventory = []
    for s in sorted(series.values(), key=lambda x: x.key):
        days = set(s.values)
        inventory.append(dict(key=s.key, site=s.site, region=s.region, environment=s.environment,
                              category=s.category, concept=s.concept, unit=s.unit, datum=s.datum,
                              placement=s.placement, source=s.source, path=s.path,
                              latitude=s.latitude, longitude=s.longitude,
                              observed_days=len(days), consecutive_pairs=consecutive(days),
                              first_day=min(days) if days else "", last_day=max(days) if days else ""))
    out.mkdir(parents=True)
    write_csv(out / "series_inventory.csv", inventory, list(inventory[0]))
    write_csv(out / "pair_overlap.csv", overlaps, list(overlaps[0]))
    write_csv(out / "lag_screen.csv", screens, list(screens[0]))
    write_csv(out / "observed_daily_long.csv", (
        dict(key=s.key, date=d.isoformat(), value=v) for s in sorted(series.values(), key=lambda x: x.key)
        for d, v in sorted(s.values.items())), ["key", "date", "value"])
    summary = dict(protocol="m13_alignment_v1", series=len(series),
                   observed_series=sum(bool(s.values) for s in series.values()),
                   sites=len({s.site for s in series.values() if s.values}),
                   observed_values=sum(len(s.values) for s in series.values()),
                   cross_scope_pairs=len(overlaps), pairs_with_overlap=sum(p["shared_days"] > 0 for p in overlaps),
                   eligible_directed_lags=sum(s["status"] == "candidate_not_validated" for s in screens),
                   raw_bytes_reverified=False, models_trained=0,
                   lags=list(LAGS), min_split_counts=list(MIN_COUNTS), lineage=lineage)
    (out / "manifest.json").write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    # A portable, offline coverage view; no geographic/causal arrows.
    dates = [d for s in series.values() for d in s.values]
    lo, hi = min(dates), max(dates)
    width, height = 960, 60 + 15 * len(inventory)
    def xp(d):
        return 320 + 610 * (d - lo).days / max(1, (hi - lo).days)
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
           '<rect width="100%" height="100%" fill="white"/>',
           '<text x="8" y="16" font-family="sans-serif" font-size="13">Observed UTC days — not continuous interval coverage</text>',
           f'<text x="320" y="32" font-size="11">{lo}</text>',
           f'<text x="870" y="32" font-size="11">{hi}</text>']
    for i, item in enumerate(inventory):
        y = 48 + 15 * i
        svg.append(f'<text x="8" y="{y+4}" font-size="9" font-family="sans-serif">{html.escape(item["key"])}</text>')
        for d in sorted(series[item["key"]].values):
            svg.append(f'<rect x="{xp(d):.2f}" y="{y-4}" width="1.2" height="7" fill="#276ca5"/>')
    svg.append("</svg>")
    (out / "coverage.svg").write_text("\n".join(svg), encoding="utf-8")
    (out / "INDEX.md").write_text(
        "# M13 alignment and lag screen\n\n" +
        "\n".join(f"- {k}: {v}" for k, v in summary.items() if k != "lineage") +
        "\n\n[Observed day coverage](coverage.svg) · [Series](series_inventory.csv) · [Overlap](pair_overlap.csv) · [Training-only screen](lag_screen.csv)\n"
        "\nNo coupling, causal transport, ecological health, or prospective prediction has been validated.\n",
        encoding="utf-8")
    return summary
