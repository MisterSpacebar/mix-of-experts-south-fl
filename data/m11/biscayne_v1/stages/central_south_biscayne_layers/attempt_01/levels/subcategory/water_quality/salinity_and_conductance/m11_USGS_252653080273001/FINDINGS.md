# water_quality/salinity_and_conductance: within-station subcategory prototype

USGS-252653080273001 · central_south_biscayne. **Independently fitted within one station**, not an integrated regional category expert.

Concepts: salinity, specific_conductance.
Consecutive observed one-day pairs: 364; train 218, validation 72, test 74.
Chronological test interval: 2026-08-19 through 2026-10-31.

| Concept | FCM MAE | Self-AR MAE | Persistence MAE | Unit |
|---|---:|---:|---:|---|
| salinity | 0.0098 | 0.0038 | 0.0034 | ppt |
| specific_conductance | 6.3237 | 5.8191 | 6.3846 | uS/cm |

[Node-link FCM](visuals/network.svg) · [Held-out hindcast](visuals/heldout_hindcast.svg) · [Baseline chart](visuals/baseline_comparison.png) · [Edge heatmap](visuals/edge_weight_heatmap.png)

These are one-day-ahead predictive associations on one held-out period. Edges are not proven causal. Multi-day simulation is unvalidated. Model complexity and test-set reuse limit inference.

## Comparison to full station FCM on identical held-out days

| Concept | Specialist MAE | Full panel MAE | Difference |
|---|---:|---:|---:|
| salinity | 0.0098 | 0.0100 | -0.0001 |
| specific_conductance | 6.3237 | 6.3394 | -0.0157 |

Negative difference favors this station-local specialist. Comparison is descriptive, not a separately validated regional category/mixture expert.
