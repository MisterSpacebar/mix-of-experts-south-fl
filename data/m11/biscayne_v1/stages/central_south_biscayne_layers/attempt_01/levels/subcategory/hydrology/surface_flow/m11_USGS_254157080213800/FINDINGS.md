# hydrology/surface_flow: within-station subcategory prototype

USGS-254157080213800 · central_south_biscayne. **Independently fitted within one station**, not an integrated regional category expert.

Concepts: discharge, gage_height.
Consecutive observed one-day pairs: 364; train 218, validation 72, test 74.
Chronological test interval: 2026-08-19 through 2026-10-31.

| Concept | FCM MAE | Self-AR MAE | Persistence MAE | Unit |
|---|---:|---:|---:|---|
| discharge | 83.6231 | 85.4461 | 43.0586 | ft^3/s |
| gage_height | 0.0518 | 0.0474 | 0.0491 | ft |

[Node-link FCM](visuals/network.svg) · [Held-out hindcast](visuals/heldout_hindcast.svg) · [Baseline chart](visuals/baseline_comparison.png) · [Edge heatmap](visuals/edge_weight_heatmap.png)

These are one-day-ahead predictive associations on one held-out period. Edges are not proven causal. Multi-day simulation is unvalidated. Model complexity and test-set reuse limit inference.

## Comparison to full station FCM on identical held-out days

| Concept | Specialist MAE | Full panel MAE | Difference |
|---|---:|---:|---:|
| discharge | 83.6231 | 80.5335 | +3.0896 |
| gage_height | 0.0518 | 0.0512 | +0.0007 |

Negative difference favors this station-local specialist. Comparison is descriptive, not a separately validated regional category/mixture expert.

## Redundant concept scope

This scope contains exactly the same station/concepts as `levels/category/hydrology/m11_USGS_254157080213800`. The separately invoked deterministic fit does **not** add independent observational evidence.
