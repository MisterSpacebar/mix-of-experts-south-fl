# water_quality: within-station category prototype

USGS-02286328 · north_biscayne. **Independently fitted within one station**, not an integrated regional category expert.

Concepts: salinity, water_temperature, specific_conductance.
Consecutive observed one-day pairs: 364; train 218, validation 72, test 74.
Chronological test interval: 2026-08-19 through 2026-10-31.

| Concept | FCM MAE | Self-AR MAE | Persistence MAE | Unit |
|---|---:|---:|---:|---|
| salinity | 0.3224 | 0.3216 | 0.2319 | ppt |
| water_temperature | 0.2433 | 0.2247 | 0.2317 | degC |
| specific_conductance | 582.3436 | 579.2589 | 409.4026 | uS/cm |

[Node-link FCM](visuals/network.svg) · [Held-out hindcast](visuals/heldout_hindcast.svg) · [Baseline chart](visuals/baseline_comparison.png) · [Edge heatmap](visuals/edge_weight_heatmap.png)

These are one-day-ahead predictive associations on one held-out period. Edges are not proven causal. Multi-day simulation is unvalidated. Model complexity and test-set reuse limit inference.

## Comparison to full station FCM on identical held-out days

| Concept | Specialist MAE | Full panel MAE | Difference |
|---|---:|---:|---:|
| salinity | 0.3224 | 0.3242 | -0.0019 |
| water_temperature | 0.2433 | 0.2544 | -0.0110 |
| specific_conductance | 582.3436 | 586.2066 | -3.8630 |

Negative difference favors this station-local specialist. Comparison is descriptive, not a separately validated regional category/mixture expert.
