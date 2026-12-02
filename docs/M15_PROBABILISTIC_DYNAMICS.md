# M15.3–6 — probabilistic coastal dynamics and organized figures

Base: M15.1–2 at 689e101. Offline, no new dependencies or archive calls.
Run:

```powershell
python -m unittest discover -s tests -v
python scripts/run_m15_probability.py --out data/m15/probability_v1
Get-Content data/m15/probability_v1/INDEX.md
```

Resume using the same command plus --resume. Original deterministic
snapshots, including successful visuals attempt_02, are preserved.
The prior checkpoint, bundle, origins and source lineage are verified.
The 2026 data were already exposed in M14/M15. No independent validation.

## Joint stochastic paths

Use the frozen M15 model/scalers and seasonal forcing parameters.
Build complete joint innovation vectors on 2024–25 observed days:
three coupled one-step errors, three local one-step errors, eight
forcing seasonal AR innovations. The library is historical and partly
in-sample, not out-of-sample calibration; empirical uncertainty may be
underestimated. Never read 2026 errors to estimate residual distributions.
Sample full contiguous seven-day blocks with replacement, same indices
across all series; block joins intentionally break longer dependence.
No gap crossing within blocks. 400 draws per initialized origin, horizon
up to 14 days; reuse draws across coupled/local and scenarios. No
future observations enter paths. Joint forcing evolves as seasonal
AR plus innovations, thermal states update simultaneously then add
residuals. No clipping of stochastic temperatures; diagnostic range
violations reported. Nonfinite trajectories fail.

Compare against local recursive ensembles and three empirical endpoint
ensembles (direct ridge, climatology and persistence). Endpoint
residual vectors use pre-2026 historical origins/targets and are sampled
jointly across stations at each horizon, not coherent across horizons.
No direct/climatology endpoint paths are implied. Same origin/target
mask for all five policies. Evaluate CRPS, median MAE, bias, 50/80/95%
coverage/width, PIT midrank and diagnostic range fractions. Descriptive
scores, paired CRPS differences against the coupled ensemble and Brier
differences against Markov using 7/14/28-day centered block multiplier
diagnostics, with horizon/block-count flags. No significance or
calibrated deployment claims. No new model
selection on 2026. Retain original M15 deterministic metrics separately.

## Markov state layer

Per station thresholds from 2024–25: 75th percentile anomaly relative
to fitted harmonic climatology; 75th percentile absolute daily change.
Exclusive classes: elevated anomaly first, then warming/cooling when
change exceeds signed threshold, otherwise stable. These are descriptive
thermal states, not coral health or physical regimes. Estimate consecutive
day transition counts and Laplace-smoothed matrix; evaluate matrix
powers against state persistence and coupled/local ensemble state
probabilities using Brier, clipped log loss and accuracy, identical
observed endpoint masks including previous day. Residence spells stop
at gaps; explicitly flag left/right censoring. No semi-Markov fit yet.

## Conditional scenarios

First initialized monthly origin with 14-day horizon. Compare baseline,
air +2 C, water level +0.2 m MSL, combined, ramp over three days from
origin. Offsets applied to exogenous paths, not cumulatively, common
random numbers for paired differences. No intervention/causal claim or
probability of real forcing scenario. Scenario uncertainty is conditional
on the fixed perturbation and empirical innovation library.

## Visual atlas

Three checkpoint stages: calibration, probability, atlas. Copy prior
deterministic figure pairs from successful checkpoint into new categorized
directories; verify source hashes. Preserve original atlas link. New
network maps use actual coordinates with directed predictive links,
target-specific signed coefficient diagrams, residual correlation,
CRPS and coverage curves, PIT, actual fan charts and sampled trajectories,
state transition matrices/networks, spell durations, state forecast
skill, interval width/reliability and paired scenario sensitivities.
Eight numbered categories,
portable HTML gallery and figure_catalog.csv with SVG/PNG and evidence
links. New figures use 200 DPI PNG and SVG; inherited PNG unchanged.
No external basemap or transport inference. All new figures derive from
actual data, not schematic research results. No independent ecological
or operational claims.

The rendering regression test exercises both actual renderers against
a single real committed forecast origin (reduced draws and test-only
PNG DPI), validates XML and catalog links, and checks that daily paths
are emitted. Historical figure copies retain original captions and
specific evidence links. The new atlas links the earlier M13 and M14
atlases when present. Earlier snapshots remain unchanged.
