# water_quality/salinity_and_conductance: within-station subcategory prototype

USGS-253256080205103 · central_south_biscayne. **Independently fitted within one station**, not an integrated regional category expert.

Concepts: salinity, specific_conductance.
Consecutive observed one-day pairs: 362; train 217, validation 72, test 73.
Chronological test interval: 2026-08-18 through 2026-10-31.

| Concept | FCM MAE | Self-AR MAE | Persistence MAE | Unit |
|---|---:|---:|---:|---|
| salinity | 3.6319 | 3.6312 | 0.3059 | ppt |
| specific_conductance | 6201.8589 | 6202.0523 | 495.0520 | uS/cm |

[Node-link FCM](visuals/network.svg) · [Held-out hindcast](visuals/heldout_hindcast.svg) · [Baseline chart](visuals/baseline_comparison.png) · [Edge heatmap](visuals/edge_weight_heatmap.png)

These are one-day-ahead predictive associations on one held-out period. Edges are not proven causal. Multi-day simulation is unvalidated. Model complexity and test-set reuse limit inference.

## Comparison to full station FCM on identical held-out days

| Concept | Specialist MAE | Full panel MAE | Difference |
|---|---:|---:|---:|
| salinity | 3.6319 | 3.6319 | +0.0001 |
| specific_conductance | 6201.8589 | 6201.7107 | +0.1482 |

Negative difference favors this station-local specialist. Comparison is descriptive, not a separately validated regional category/mixture expert.
