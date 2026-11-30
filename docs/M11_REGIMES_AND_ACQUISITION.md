# M11.5–6 — environmental regimes and acquisition hardening

Run from repository root after merging:

```powershell
python -m unittest discover -s tests -v
python scripts/run_m11_regime_audit.py --source data/m11/biscayne_v1 --verify-raw --out data/m11/regime_audit_v1
Get-Content data/m11/regime_audit_v1/INDEX.md
```

No network request is made. Original M11 checkpoints, previews, and models
remain unchanged. The audit also works against an interrupted acquisition
root, processing completed snapshots without modifying the acquisition
checkpoint. It checks recorded hashes (allowing reversible CRLF/LF),
source-plan identity, raw coverage metadata and panel lineage. --verify-raw
rechecks actual raw observation digests; without it the audit relies on
previous raw verification. Run outside an active writer; no concurrency lock
is provided. Use a fresh output directory for each audit.

## Environment and station experiments

Source location types take precedence; old generic inventories supply only
name-based hints. Canal/well name hints are not verified site types or
permission to pool; missing and mixed placement are never equated.
Environment/placement counts are descriptive, with separate candidate scopes
requiring at least four explicitly typed, identically labelled sites before
a full regional readiness audit. No regional fit is made here. Exact depth,
hydrological connectivity and monitoring environment equivalence remain
unverified. Future discovery retains source location type where available;
the recruitment helper accepts optional environment and placement filters.

Use each station's original observed consecutive-pair 60/20/20 partition.
Replay original full FCMs exactly and remove only output clipping for the
ablation. Fit bounded/unbounded persistence-anchored residual FCMs with
train-only RMS change scales, original ridge grid, optional conductance
predictor removal, and validation-only convex persistence blend.
Zero-variance predictors are excluded; constant or zero-change training
targets use persistence, not a standardized invented signal. The
conductance ablation removes it as a predictor, not as an evaluated target.
Training-level Pearson associations are descriptive, not causal evidence.
Reported salinity and conductance may be physically/algorithmically dependent.
All results on reused dates are exploratory. No claim of recursive stability,
physical bounds, independent replication or deployment. Paired seven-day
intervals are conditional on the observed site/time and omitted when
contiguous blocks cannot cover the dates.

Outputs: environment_inventory.csv, environment_placement_counts.csv,
cohort_candidates.csv, predictions.csv, metrics.csv, paired_comparisons.csv,
redundancy.csv, models.json, storage_report.json, INDEX.md and manifest.json.

## Acquisition for future runs

Opt-in external window cache and quota log:

```powershell
python scripts/run_m11_biscayne.py --execute --resume --out data/m11/biscayne_v1 --stations data/inventory/combined_v3/stations.csv --periods data/inventory/parameters_harmonized_v1/parameter_periods.csv --window-cache data/raw/usgs_window_cache --rate-log data/raw/usgs_quota.jsonl
```

The command above is an illustration for future acquisition/recovery;
the completed M11 run does not need repeating. Cache binds each complete
14-day window to exact certified plan bytes and task metadata. A failed
window is not reused; completed windows survive a failed station attempt.
A refreshed/changed plan digest starts a separate cache namespace. No
cross-plan reuse, page-level resume, or partial response reuse. Single
writer only. Quota guard logs only numeric quota headers and valid
Retry-After values, stops when remaining allowance is <=5; headers may be
absent, in which case existing bounded retry behavior applies. Does not
predict quota reset or bypass limits. Cache and log must be outside the
official checkpoint; data/raw is already gitignored. Source identities
continue to be refreshed under the existing seven-day rule for pending
acquisitions.

Storage report identifies large files; retain existing historical inputs
and commit only the compact new audit outputs. Future raw-data migration
to external immutable storage with content-addressed manifests is separate
work; this PR does not delete or rewrite committed history, implement LFS,
or make the old Windows pipeline fully portable. Offline audit uses paths
relative to the supplied checkpoint root. Existing source inventory files
are still required for original acquisition resume.

```powershell
git add data/m11/regime_audit_v1
git commit -m "M11.5-6: audit Biscayne environmental regimes and station residual experts"
git push origin main
```
