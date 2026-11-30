# m11_USGS_254157080213800: full dataset expert

USGS-254157080213800 · central_south_biscayne. **Independently fitted within one station**, not an integrated regional category expert.

Concepts: salinity, water_temperature, discharge, gage_height.
Consecutive observed one-day pairs: 364; train 218, validation 72, test 74.
Chronological test interval: 2026-08-19 through 2026-10-31.

| Concept | FCM MAE | Self-AR MAE | Persistence MAE | Unit |
|---|---:|---:|---:|---|
| salinity | 0.0175 | 0.0165 | 0.0158 | ppt |
| water_temperature | 0.3144 | 0.2588 | 0.2618 | degC |
| discharge | 80.5335 | 85.4461 | 43.0586 | ft^3/s |
| gage_height | 0.0512 | 0.0474 | 0.0491 | ft |

[Node-link FCM](visuals/network.svg) · [Held-out hindcast](visuals/heldout_hindcast.svg) · [Baseline chart](visuals/baseline_comparison.png) · [Edge heatmap](visuals/edge_weight_heatmap.png)

These are one-day-ahead predictive associations on one held-out period. Edges are not proven causal. Multi-day simulation is unvalidated. Model complexity and test-set reuse limit inference.
