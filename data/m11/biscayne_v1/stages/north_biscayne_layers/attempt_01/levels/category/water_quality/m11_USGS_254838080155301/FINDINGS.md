# water_quality: within-station category prototype

USGS-254838080155301 · north_biscayne. **Independently fitted within one station**, not an integrated regional category expert.

Concepts: salinity, water_temperature, specific_conductance.
Consecutive observed one-day pairs: 352; train 211, validation 70, test 71.
Chronological test interval: 2026-08-22 through 2026-10-31.

| Concept | FCM MAE | Self-AR MAE | Persistence MAE | Unit |
|---|---:|---:|---:|---|
| salinity | 0.0132 | 0.0128 | 0.0114 | ppt |
| water_temperature | 0.2775 | 0.2650 | 0.2651 | degC |
| specific_conductance | 10.9750 | 10.9646 | 10.8948 | uS/cm |

[Node-link FCM](visuals/network.svg) · [Held-out hindcast](visuals/heldout_hindcast.svg) · [Baseline chart](visuals/baseline_comparison.png) · [Edge heatmap](visuals/edge_weight_heatmap.png)

These are one-day-ahead predictive associations on one held-out period. Edges are not proven causal. Multi-day simulation is unvalidated. Model complexity and test-set reuse limit inference.

## Comparison to full station FCM on identical held-out days

| Concept | Specialist MAE | Full panel MAE | Difference |
|---|---:|---:|---:|
| salinity | 0.0132 | 0.0132 | +0.0000 |
| water_temperature | 0.2775 | 0.2775 | +0.0000 |
| specific_conductance | 10.9750 | 10.9750 | +0.0000 |

Negative difference favors this station-local specialist. Comparison is descriptive, not a separately validated regional category/mixture expert.
