# M13 — cross-region and cross-subsystem predictive coupling

Base: M12.7 recovery commit `acfe00c`. No additional acquisition or USGS preflight
for the initial experiment. Existing snapshots remain immutable.

## M13.1–2: alignment and exploratory lag screen

```powershell
python -m unittest discover -s tests -v
python scripts/run_m13_alignment.py --out data/m13/alignment_v1
Get-Content data/m13/alignment_v1/INDEX.md
```

Use a fresh output path for every run. This stage is entirely offline.
The M10 expanded cohort ledger supplies corrected station panels and exact
digests. The M11 checkpoint supplies completed daily stages, station metadata
and actual history plans. M12 supplies evaluated coastal gauges and the
wave buoy; M12.7 supplies recovered bay, meteorology and CREST reef data.
Earlier unsuccessful routes, stale panels and alternate model policies
are not independent observations. The 10 reef sites are inventoried even
if unavailable during 2024. No raw agency revalidation is performed; this
stage verifies referenced committed file hashes where present, records all
read artifact hashes, and explicitly labels an exact LF/CRLF-only digest
reconstruction if required. Ledger hashes are recorded, not independently
authenticated. Units, datum and placement remain native; no pooling or
conversions. A site-depth label is not proof of sensor placement. USGS
metadata without an unambiguous history-series match stays unspecified.

* `series_inventory.csv`: distinct station/concept keys with daily coverage
  and source metadata; `observed_daily_long.csv`: finite observed values,
  no filled gaps. The source daily panels retain their original QA.
* `pair_overlap.csv`: distinct sites only, differing geography, category
  or environment. Exact shared UTC dates and consecutive days; no overlap
  is not evidence of absent relationships.
* `lag_screen.csv`: both directions, fixed 1/2/3/7-day delays. Correlate
  source daily changes ending at t-lag with target changes ending at t,
  requiring all four dates observed and inside the common calendar span.
  Split common calendar span 60/20/20 by target date, minimum 35/15/15
  complete transitions. Only training correlation is calculated; validation
  and test values are not used for screening. Constant or undersized
  cases are flagged. This is a new exploratory retrospective protocol
  independent of earlier model splits; not a prospective test. No
  significance claim, multiple-testing inference, causal claim, or model
  selection using test performance.
* `coverage.svg` shows actual available days rather than interpolated
  ranges; `INDEX.md` and manifest link results. Unavailable sites are visible.

## Next stages (not implemented in M13.1–2)

M13.3: compare persistence, matched local self-AR, local residual FCM,
external-only and local+external residual FCM with training-only scaling,
training-only feature screen and validation-only regularization/lag and
mixture selection. Require matched dates, include missing-input fallback
on the full test schedule, and test whether external contributions add
skill beyond the target's own history. Do not use same-day external data
or recursive observed targets as if forecasts. Freeze candidate and split
ledger before model fitting; account for dependence and multiple comparisons.

M13.4: hierarchical expert mixtures and explicit abstention, preserving
station, environmental and geographic identities; do not treat a
historical archive as as-issued inputs. Separate time transfer from actual
same-period cross-system coupling.

M13.5–6: paired block-bootstrap differences, lag/edge stability, ablation,
coverage and regime sensitivity; PNG/SVG lag heatmaps, network diagrams,
hindcasts, mixture weights, maps and offline atlas. No physical transport
inference from correlations. Reef data support thermal exposure, not
bleaching or mortality. Ecology/socioeconomic experts remain untrained.
Acquire a new source only if the alignment audit documents a material gap.
