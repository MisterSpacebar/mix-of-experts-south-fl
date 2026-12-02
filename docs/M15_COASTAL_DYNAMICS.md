# M15.1–2 — selective coastal thermal dynamics and visual atlas

Base: committed M14 at 006deba. No network, acquisition, or new packages.
The previously reserved 2026 period is now exposed development. No
independent validation claim. Run:

```powershell
python -m unittest discover -s tests -v
python scripts/run_m15_dynamics.py --out data/m15/thermal_v1
Get-Content data/m15/thermal_v1/INDEX.md
```

Resume with the same command plus --resume. Source tables, frozen M13
models and M14 evidence are checked against checkpoint hashes. Three
coastal temperature states: Virginia Key (secondary candidate), Vaca
Key and Key West (conditional temporal support). Exact frozen M13
coupled, matched-local and matched-self equations, native scales and
activation. Closure audit rejects unsupported lags/modes, missing
dependencies, incompatible represented metadata, invalid dimensions.
Previous and current day histories are required for all states/forcings.
No new coefficients for those models. No claims of sensor continuity.
One-step predictions must reproduce the M14 frozen replay within 1e-9
on the stricter common closure initialization mask; every mismatch fails.

All three target updates are simultaneous. Predicted state, not future
observed target, feeds the next step. Exogenous air temperature/water
level use either persistence or annual harmonic climatology plus decaying
origin anomaly (rho from consecutive 2024–25 residual pairs, bounded 0–1).
Seasonal local and self recursion, target persistence, harmonic target
climatology and direct horizon-specific ridge (fixed alpha=10, origin
levels/changes plus calendar features fitted through 2025) are comparators.
Direct models have a different training period than original M13, not a
matched fitting experiment. Same origin/date masks across all policies.
Evaluate 1/2/3/7/14 days, endpoint observations only, all initial inputs
required; missing future intermediate target observations do not affect
recursion. Conditional observed-forcing diagnostics have separate masks,
explicitly not origin-safe; no future observed target used even there.
No forcing forecast is an as-issued operational forecast.

Local augmented-state 6x6 finite-difference Jacobian (holding forcing
fixed), spectral radius diagnostic; 90-day stress tests from first
eligible origin per month, no clipping beyond original residual activation.
-2 to 45 C is a provisional broad diagnostic range, not thermal tolerance
or ecological threshold. Nonfinite recursion fails rather than hides rows.
Compare paired MAE deltas using legacy 3/7/14-day moving blocks and a
centered block multiplier diagnostic (7/14/28-day nonoverlapping contiguous
calendar blocks, 400 random sign draws, fewer than eight blocks flagged).
All interval rows flag block lengths shorter than the forecast horizon.
All observations contribute once per multiplier draw. These are
exploratory paired error intervals, not stochastic forecast distributions;
overlapping multi-horizon origins and shared station forcing imply
dependence. No multiplicity correction, no independent confirmation.
M15.3–6 Monte Carlo, Markov, scenarios and independent validation remain
pending the deterministic evidence.

Outputs: closure stage dynamic_bundle.json, closure_edges.csv and
state_inventory.csv; deterministic stage predictions, forcing predictions,
origins, one-step replay audit, metrics, forcing metrics, paired intervals, Jacobian stability,
stress tests and manifest; visuals stage atlas.html with paired SVG/PNG
figures of real model results: dependency graph, coefficient heatmap,
station coordinates, observed coverage, station-level MAE/skill curves,
predetermined forecast trajectories (including full daily paths for first
eligible monthly origins), 7/14-day forecast agreement plots, skill heatmap, observed-forcing
diagnostics, horizon coverage, stability/stress ranges and complete
90-day stress paths, paired intervals, forcing skill and error
distribution. Figure design uses light backgrounds, readable labels,
consistent colors, separate legends and explicit scientific scope.
See INDEX.md for paths. The atlas is portable and offline.
