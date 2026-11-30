# M12 — marine and estuarine expansion

Run from the repository root after merging the PR. The existing M10/M11 snapshots are read-only. No API requests are made by tests.

```powershell
python -m unittest discover -s tests -v
python scripts/run_m12_marine.py --execute --resume --include-usgs --out data/m12/marine_v1 --raw data/raw/m12_noaa_v1
Get-Content data/m12/marine_v1/INDEX.md
```

Use the same command to resume. NOAA-only is supported by omitting `--include-usgs` on the first and all subsequent invocations of a run; use a different output directory for a different configuration. The USGS branch requires the existing configured USGS credentials. No NOAA key is needed. Replace `--execute` with `--offline` to require previously cached data, with identical configuration. A new offline run cannot reconstruct an uncached missing-file response; a completed checkpoint retains its documented unavailable status.

## Frozen protocol

- Three CO-OPS gauges and four NDBC meteorological platforms/buoys: 2025 archive. CO-OPS uses verified MSL levels, unflagged products, 14-day windows and a joint first-window coverage gate. NDBC uses annual gzip archives, missing-value and range screens, and a first-14-day gate. UTC daily complete cases only; no interpolation.
- Six NPS Florida Bay stations via NDBC ocean archives: separate 2024 archive. Choose a reported depth stratum by pilot joint coverage, not forecast performance. Regional folds require same program, reported depth and units, at least four sites, 35/15/15 observed pairs and at least 15 common held-out dates. Calendar cutoffs Aug 7 and Oct 19. Exact depth reference and physical connectivity are not verified.
- Optional USGS: screen up to 24 station metadata candidates from M11 inventory, admit explicit estuary type only. Up to four stations per Florida Bay/Upper Keys region, up to three concepts, 648 planned history windows; M11 near-bottom gate, quota monitor, identity check and regional training reused. No station is guaranteed eligible. Any API/schema interruption fails closed and can be resumed.
- Station original bounded FCM, self-AR, activation ablation, residual FCM and validation-selected blend, persistence comparison. NPS regional experiment uses unforced M10 protocol; USGS can use the existing forcing protocol where ready. Conditional paired intervals only when contiguous blocks support them. No cross-year pooled model, no cross-region gating or deployment.

## Storage and evidence

Raw NOAA response bytes and optional USGS acquisition/checkpoints remain under the external raw root (default gitignored data/raw). Back this directory up separately; it is necessary for exact raw verification and resumed acquisition. The compact output includes daily panels, models, predictions, cohort audits, metrics, provenance and integrated registry/atlas. The optional USGS copied evidence retains external source paths. Current metadata is not proof of historical sensor placement; region labels are study assignments, not hydrodynamic polygons. NDBC reef-adjacent platforms do not measure reef health. Direct NPS exports, FDEP, SFWMD and ecological survey sources are cataloged leads, not implemented acquisition adapters. Upper Keys coverage depends on actual recruitment; Dry Tortugas is not recruited here.

After review, commit only the compact output:

```powershell
git add data/m12/marine_v1
git commit -m "M12: marine and estuarine expert evidence"
git push origin main
```

Archive-only residual query (choose a site and held-out date that actually passed the pilot):
```powershell
python scripts/run_m12_marine.py --out data/m12/marine_v1 --query NOAA-NDBC-LONF1 2025-11-01 water_temperature --policy residual_blend
```
This is a research replay, not a live forecast.
