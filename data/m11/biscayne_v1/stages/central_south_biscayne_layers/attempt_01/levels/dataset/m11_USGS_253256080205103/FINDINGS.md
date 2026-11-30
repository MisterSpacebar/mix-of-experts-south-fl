# m11_USGS_253256080205103: full dataset expert

USGS-253256080205103 · central_south_biscayne. **Independently fitted within one station**, not an integrated regional category expert.

Concepts: salinity, water_temperature, specific_conductance.
Consecutive observed one-day pairs: 362; train 217, validation 72, test 73.
Chronological test interval: 2026-08-18 through 2026-10-31.

| Concept | FCM MAE | Self-AR MAE | Persistence MAE | Unit |
|---|---:|---:|---:|---|
| salinity | 3.6319 | 3.6312 | 0.3059 | ppt |
| water_temperature | 3.2737 | 0.2745 | 0.2760 | degC |
| specific_conductance | 6201.7107 | 6202.0523 | 495.0520 | uS/cm |

[Node-link FCM](visuals/network.svg) · [Held-out hindcast](visuals/heldout_hindcast.svg) · [Baseline chart](visuals/baseline_comparison.png) · [Edge heatmap](visuals/edge_weight_heatmap.png)

These are one-day-ahead predictive associations on one held-out period. Edges are not proven causal. Multi-day simulation is unvalidated. Model complexity and test-set reuse limit inference.
