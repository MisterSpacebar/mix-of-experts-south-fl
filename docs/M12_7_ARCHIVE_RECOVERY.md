# M12.7 — recovery of marine archives and direct reef measurements

This is a new recovery experiment. Do not rerun M12 or modify its checkpoint.
Install the NetCDF reader before running:

```powershell
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python scripts/run_m12_recovery.py --execute --resume --source data/m12/marine_v1 --source-raw data/raw/m12_noaa_v1 --out data/m12/recovery_v1 --raw data/raw/m12_recovery_v1
Get-Content data/m12/recovery_v1/INDEX.md
```

Resume with the exact same command. The original external M12 archive is
required for the three cached meteorological files. The new raw root is
gitignored; back both roots up. --offline refuses missing uncached files,
but a completed 404 stage remains a documented unavailable result.
No USGS water-data API or identity preflights are needed. Downloading the
public USGS CREST data-release ZIP does not require an API key.

## Source and modeling contracts

* NOAA NDBC THREDDS fileServer /data/ocean/{id}/{id}o2024.nc, six frozen
  Florida Bay sites from M12. NOAA's [catalog](https://dods.ndbc.noaa.gov/thredds/catalog/data/ocean/catalog.html)
  and [COARDS schema example](https://dods.ndbc.noaa.gov/thredds/dodsC/data/ocean/bkyf1/bkyf1o2025.nc.html)
  document epoch UTC, depth, water_temperature and salinity fields. 2024
  schema and bytes must pass runtime checks. 404 is an archive-route result,
  not proof that the station has no observations. Byte cache is certified
  before parsing so a schema failure need not repeat the download.
* Same-time salinity/temperature pairs are grouped by exact reported depth;
  no averaging across strata. Unknown depth can support only local
  models. Select one stratum by most complete training-window days (through
  Aug 7), ties prefer known and then shallower numeric depth. Minimum 18
  samples and 18-hour span per daily observation. The existing 2024 regional
  protocol requires four sites with identical reported depth and same
  program/units, chronological readiness and common test dates. Reported
  depth does not establish sensor depth reference or physical connectivity.
  If depth is missing or insufficient coverage, keep local evidence.
* Cached NDBC Long Key, Sand Key and Sombrero Key 2025: fixed air
  temperature, pressure and wind speed core, full archive coverage, no
  requirement for water temperature. Original M12 excluded these because
  of its marine core pilot. Local models only; original FCM and residual
  experiment reused. Same archive year is exploratory, not prospective.
* USGS CREST V9, doi:10.5066/F71C1TZK:
  [data release](https://coastal.er.usgs.gov/data-release/doi-F71C1TZK/) and
  [metadata](https://cmgds.marine.usgs.gov/catalog/spcmsc/FL_coral_underwater_temps_metadata_v9.html).
  Exact ZIP and CSV member; ten published site columns. Source times are
  fixed GMT-04 (not daylight-saving local time); convert to UTC. Retain
  2024 only, require >=87 of 96 quarter-hour observations and >=21-hour
  span. Export daily mean/min/max and counts of accepted samples at or
  above 30/31/32 C; these are descriptive exposure counts, not NOAA DHW,
  bleaching thresholds or health labels. Some sites discontinued before
  2024: retained explicitly as unavailable in this window. Univariate
  persistence, AR(1) and validation-selected convex blend, fixed target
  dates through Mar 31 train, Apr 30 validation, May 31 test, min
  35/15/15 observed consecutive pairs. June–July observations retained
  for subsequent research, not used in this model experiment.

The 216 prior registry entries are carried forward unchanged. New station
and reef policies, eligible bay folds, daily panels, paired comparisons,
source manifests and HTML atlas are separate. No new overall FCM, learned
cross-region gating, reef ecology/health model, or deployment. No new FDEP,
SFWMD or NOAA NCEI reef adapter: the directly acquired reef source here is
the USGS V9 release. These other source programs remain leads. Actual
archive availability, schema and model performance are not assumed.

```powershell
git add data/m12/recovery_v1
git commit -m "M12.7: recover Florida Bay, meteorology and reef thermal evidence"
git push origin main
```
