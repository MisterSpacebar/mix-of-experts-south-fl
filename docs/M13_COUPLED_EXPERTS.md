# M13.3–6 — coupled residual experts and integrated evidence atlas

Run after M13.1–2, with its committed alignment snapshot (no API, no raw
archive downloads):

```powershell
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python scripts/run_m13_coupling.py --alignment data/m13/alignment_v1 --out data/m13/coupling_v1
Get-Content data/m13/coupling_v1/INDEX.md
```

Open `atlas.html` from the output directory. Choose a fresh output path for
a rerun. All prior snapshots remain immutable. The new pipeline verifies the
alignment inventory and values against the original rebuilt station series
and checks recorded artifact hashes (newline-only normalization permitted).
It records the pair/lag ledgers but never uses their pair-specific split
correlations for feature selection.

## Frozen research protocol

Fixed contemporaneous calendar windows: Jan 1–Jul 8 2024 (bay/reef), full
2025 (marine/meteorology), May 29–Oct 31 2026 (USGS overlap). New retrospective
60/20/20 chronological target-date boundaries; these are not the older
station or regional holdouts. Each target is a station/concept in native
units; no spatial pooling. Keep only consecutive observed target dates.
Every predictor is at least one day earlier than its target. Source daily
changes require two observed consecutive dates inside the window. Daily
averages are archived, not demonstrated as-issued forecasts.

Rank 1/2/3/7-day external changes by absolute training-only correlation with
target change. Recompute within each window. Local state is lag-1 target
level plus eligible same-site concept levels. Geography specialists use
different-region sources of the same category/environment; subsystem
specialists use different category OR environment (may also be different
region). Exclude same station and known coordinate distances under 1 km
from external selection; this is a provisional co-location guard, not proof
of independence. Missing coordinates do not verify separation. Greedily
select at most two features per scope, at most one per donor site across
scopes, requiring joint observed train/validation counts >=35/15. No test
availability or outcomes choose features. Selected lags are training-ranked
(not validation-selected); the separate forced-lag-1 sensitivity refits
both specifications on identical dates. Every plan is serialized and hashed
before model fitting. Targets without coverage abstain or remain local-only.

## Models and comparisons

Each target model estimates a persistence-anchored residual with standardized
lagged predictors, training RMS target-change scale, ridge penalty selected
by validation MAE, bounded weights [-1,1], and clipped residual activation
[-3,3] (in change-scale units). These are scalar target rows of a directed
dynamic residual expert network, NOT a jointly fitted all-state recursive
FCM. Unbounded self-AR and same-feature coupled-linear ablation retain the
same residual anchor. Constant features have unit scale and zero training
variation; constant residual targets retain valid persistence behavior.
Models, scaling, coefficients and validation evidence are exported.

Matched experiment: persistence, self-AR, local-only, external-only,
geography, subsystem, coupled bounded, and coupled unbounded, all fitted on
the exact same complete-case train/validation dates and evaluated on the
same test dates (where available). Missing external inputs never cause
imputation. Full experiment: full local/self-AR, persistence, scope
specialists and coupled policy with missing-input fallback to full local,
then persistence. A target-specific convex gate over persistence/local/
available geographic/subsystem/coupled experts uses 0.25-grid weights
selected on the full validation schedule with fallback. This is an
availability-aware fixed validation mixture, not a state-dependent learned
or frozen M10/M12 router; prior registry entries are preserved separately.
No independent regional re-fit, zero-shot validation, multistep rollout or
operational deployment is claimed.

## Robustness and interpretation

Export native MAE/RMSE, dimensionless persistence skill (blank when baseline
zero), matched paired absolute-error deltas (negative favors model),
3/7/14-day contiguous-calendar moving-block bootstrap intervals (200
replicates, short runs retained and actual maximum block reported),
conditional 7-day training-block coefficient stability (fixed feature set
and alpha, refit scales), scope/activation ablations, forced-lag-1 paired
predictions and wet/dry calendar-month summaries. Report test counts and
flag fewer than 15 matched test pairs rather than selecting on test
availability. Bootstrap intervals are descriptive, not multiplicity-
adjusted or unconditional on selection. No familywide significance claims,
causal transport, or ecological/socioeconomic predictions. A later
independent prospective/holdout evaluation is necessary. Shared dates and
co-located systems make across-target results dependent; no native-unit
averaging or treating targets as independent replicates.

`candidate_screen.csv`, `frozen_plan.json`, `models.json`,
`target_status.csv`, `predictions.csv`, `metrics.csv`,
`paired_comparisons.csv`, `edge_stability.csv`, `lag_sensitivity.csv`,
`mixture_weights.csv`, prior and coupled registry CSVs, SVG/PNG figures and
HTML atlas are generated together. The atlas includes source-coordinate
scatter (not coastline/transport), category link counts, lag distribution,
skill distributions, lag heatmap, mixture weights and per-target hindcasts,
signed edge plots and directed residual predictor-row networks. Paired
scale-free target skill differences and lag-sensitivity intervals are
exported separately.
The manifest records input and output digests; output index/manifest are
not self-hashed. No newly acquired data, no fabricated observations.
