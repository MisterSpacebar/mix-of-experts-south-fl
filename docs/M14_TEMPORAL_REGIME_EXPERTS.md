# M14.3–6 — temporal generalization and regime-aware experts

Base: verified M14.1–2 at 4e42b0f. No network or raw archives required.

```powershell
python -m unittest discover -s tests -v
python scripts/run_m14_temporal.py --sync data/m14/sync_v1 --out data/m14/temporal_v1
Get-Content data/m14/temporal_v1/INDEX.md
```

Optional --prepare-only freezes development models before reserved values
are read; repeat with --resume to evaluate. Resume also reuses hash-verified
completed stages after failures. Never tune using reserved outcomes and
call the same period independent again.

Four expanding-window quarterly development tests in marine 2025, four
in bay/reef 2024, two nonoverlapping USGS tests in Aug–Oct 2026. Train,
alpha-tuning, gate-calibration and test windows are chronological and
separate. Min 35/15/15 observed calibration transitions. M13-informed
development tests are not independent confirmation. No spatial pooling
or independent station generalization; USGS/bay/reef need new reserved
data. Final marine fits on 2024–25, training through Aug 2025, tuning
Sep–Oct, gate Nov–Dec. Entire bundle is saved before holdout read.
Jan–Oct 2026 holdout uses only prior observed days within reserved period,
no refitting. Require >=30 test transitions for reserved comparisons.
Check identity/unit/datum/placement/time basis represented in integration
tables; sensor continuity and as-issued availability remain unverified.

Replay exact M13 model weights/scalers/feature transforms for the four
marine priority targets, matched against original local/self-AR and
persistence on reserved 2026 only. Faka Union remains development.

Local basic lagged same-station levels; enhanced adds target change,
trailing 7-day mean, annual sin/cos, same-site air-water contrast.
External prior levels, 1/3/7-day changes, 7-day means, rainfall sums;
NCEI source-local labels require >=2-day lag. No gap filling.
Training-only rank by absolute target-change correlation; retain <=4
(one per donor, <=2 geography/subsystem), joint calibration coverage,
exclude known <1 km. Ridge alpha chosen on tuning dates. Matched local,
self, external, coupled, linear and scope experts fit on identical dates.
Full-date fallback to enhanced local then persistence; local gate
includes persistence/self/basic/enhanced, full adds external experts.
Both use .25 convex grid on separate gate dates. Regimes use training
75th percentile of lagged absolute target change; high/low volatility,
>=15 calibration days, fixed 50% shrink to global, unknown -> global.
This is a volatility proxy, not identified physical storm/thermal regime.
Equal-complexity local-only vs full gates and static vs regime tests.
A separate matched local-only ablation fits local-basic and enhanced
on the same complete calibration dates, evaluating on identical dates,
so feature engineering can be distinguished from external coupling.
No neural gate or test-informed feature selection.

Export frozen bundle, development and reserved predictions/status,
metrics, paired 3/7/14-day calendar-block bootstrap (200 draws), feature
and mixture weights, per-stratum paired skill differences, individual
baseline support flags and HTML/SVG/PNG atlas. Native-unit
MAE/RMSE and normalized persistence skill; wet/dry and volatility strata
descriptive. Reserve support requires all three block intervals favoring
all three comparators: frozen M13 vs persistence/local/self; M14 full
regime vs persistence/local regime/full static. Conditional, exploratory,
not multiplicity-adjusted, no causal or operational claim.
