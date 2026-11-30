# water_quality: within-station category prototype

USGS-255358080114102 · north_biscayne. **Independently fitted within one station**, not an integrated regional category expert.

Concepts: salinity, water_temperature, specific_conductance.
Consecutive observed one-day pairs: 361; train 216, validation 72, test 73.
Chronological test interval: 2026-08-20 through 2026-10-31.

| Concept | FCM MAE | Self-AR MAE | Persistence MAE | Unit |
|---|---:|---:|---:|---|
| salinity | 0.0341 | 0.0260 | 0.0240 | ppt |
| water_temperature | 0.0243 | 0.0242 | 0.0048 | degC |
| specific_conductance | 49.4521 | 45.4936 | 46.4817 | uS/cm |

[Node-link FCM](visuals/network.svg) · [Held-out hindcast](visuals/heldout_hindcast.svg) · [Baseline chart](visuals/baseline_comparison.png) · [Edge heatmap](visuals/edge_weight_heatmap.png)

These are one-day-ahead predictive associations on one held-out period. Edges are not proven causal. Multi-day simulation is unvalidated. Model complexity and test-set reuse limit inference.

## Comparison to full station FCM on identical held-out days

| Concept | Specialist MAE | Full panel MAE | Difference |
|---|---:|---:|---:|
| salinity | 0.0341 | 0.0341 | +0.0000 |
| water_temperature | 0.0243 | 0.0243 | +0.0000 |
| specific_conductance | 49.4521 | 49.4521 | +0.0000 |

Negative difference favors this station-local specialist. Comparison is descriptive, not a separately validated regional category/mixture expert.
