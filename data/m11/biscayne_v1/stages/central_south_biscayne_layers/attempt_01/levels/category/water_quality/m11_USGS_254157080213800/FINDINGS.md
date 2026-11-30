# water_quality: within-station category prototype

USGS-254157080213800 · central_south_biscayne. **Independently fitted within one station**, not an integrated regional category expert.

Concepts: salinity, water_temperature.
Consecutive observed one-day pairs: 364; train 218, validation 72, test 74.
Chronological test interval: 2026-08-19 through 2026-10-31.

| Concept | FCM MAE | Self-AR MAE | Persistence MAE | Unit |
|---|---:|---:|---:|---|
| salinity | 0.0174 | 0.0165 | 0.0158 | ppt |
| water_temperature | 0.2589 | 0.2588 | 0.2618 | degC |

[Node-link FCM](visuals/network.svg) · [Held-out hindcast](visuals/heldout_hindcast.svg) · [Baseline chart](visuals/baseline_comparison.png) · [Edge heatmap](visuals/edge_weight_heatmap.png)

These are one-day-ahead predictive associations on one held-out period. Edges are not proven causal. Multi-day simulation is unvalidated. Model complexity and test-set reuse limit inference.

## Comparison to full station FCM on identical held-out days

| Concept | Specialist MAE | Full panel MAE | Difference |
|---|---:|---:|---:|
| salinity | 0.0174 | 0.0175 | -0.0001 |
| water_temperature | 0.2589 | 0.3144 | -0.0555 |

Negative difference favors this station-local specialist. Comparison is descriptive, not a separately validated regional category/mixture expert.
