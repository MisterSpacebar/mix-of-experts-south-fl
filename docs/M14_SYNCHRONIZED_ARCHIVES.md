# M14.1–2 — scientific evidence and synchronized archives

Base: M13 committed outputs at 9b3b2a2. The M14.1 audit preserves M12.7
integrated earlier expert scopes and M13 target policies without interpreting
registry entries as independent fitted FCMs. It classifies M13 predictive
results separately from conditional coefficient evidence. Replication
priority requires >=15 matched test pairs and all three exported block
interval configurations favoring coupling against BOTH persistence and
matched local. This is exploratory prioritization, not multiplicity-adjusted
or independently replicated evidence. Earlier M7–M12 scope statuses are
retained, not retroactively regraded.

## Commands

```powershell
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python scripts/run_m14_sync.py
python scripts/run_m14_sync.py --execute --resume
Get-Content data/m14/sync_v1/INDEX.md
```

The first command without execute creates the audit and frozen plan offline.
The second executes 498 bounded source tasks, each cached and checkpointed.
If interrupted, use the identical --execute --resume command; no change to
the previous M10–13 snapshots. Add --offline to require every archive from
the certified cache (a missing cache is not an unavailable source). A 404
is explicitly an archive-route failure, not proof of no observations;
transient HTTP/QA failures stop and preserve the failed attempt. A completed
404 is not retried in this frozen run. Use a new output root for a changed
protocol. Raw directories are gitignored; retain/back up M12.7 and M14
archives. All 498 URLs are distinct; actual network calls depend on cache.
No USGS Water Data API requests or new USGS identity preflights.

## Source plan and limits

* 441 NOAA CO-OPS requests: three existing gauges, three measured products,
  14-day windows for 2024 and Jan–Oct 2026, verified MSL water levels and
  zero flags. M12 2025 data reused, not downloaded again.
* 44 NOAA NDBC stdmet requests: four existing stations, annual 2024 files
  plus ten 2026 monthly files each. NOAA documents the monthly filename
  convention at https://www.ndbc.noaa.gov/faq/dataindex.shtml and directory
  https://www.ndbc.noaa.gov/data/stdmet/. Per-station archive availability
  is not assumed; only accepted UTC dates count. Existing M12/M12.7 2025
  data reused. Source station identity is bound by archive URL and frozen
  station inventory; historical platform/sensor continuity not verified.
* Six Florida Bay 2023 THREDDS NetCDF candidates: exact existing site and
  1.5 m reported depth, with strict year/schema/coordinate checks. M12.7
  2024 panels reused. Depth reference and historical continuity unverified.
* One CREST V9 archive task: recover 2023 from the same release. Use the
  existing cache if present; otherwise acquire only bytes matching the
  M12.7 recorded digest. Existing timestamp quarantine behavior retained.
  No post-July-2024 reef coverage is inferred.
* Six NCEI daily-summaries tasks for Miami and Naples airport weather
  proxies (2024, 2025, Jan–Oct 2026). Preserve source-local date labels;
  future UTC target modeling must use at least two days of lag and cannot
  claim as-issued availability. No cross-site level pooling or gap filling.
* USGS extension, post-2024 reef, 2025–26 Florida Bay and DO/nutrient data
  remain documented deferred tasks. No new metadata or availability claims.

## Outputs and validation contract

M13's existing observation series are rebuilt and checked against the
alignment archive and prior lineage. The integration preserves their
observed values (sample counts not represented in M13 long-format export
are left blank, not inferred); newer daily values retain accepted sample
counts or one accepted source daily summary. Independent concept-day
coverage in new sources is intentional; joint panels are built later.
All keys are unique station/concept/date. Native units and datum preserved.
Coverage explicitly retains zero-observation requested series/year entries
and missing requested day counts; reused M13 rows have no invented request
denominator. A completed task's raw cache must still exist and match its
recorded digest on resume; missing certified bytes fail instead of silently
fetching a revised archive. Custom raw root must be a new m14_* directory
directly under data/raw.

2023/24/25 development observations include M13-exposed dates. Newly
retrieved Jan–Oct 2026 marine/meteorology and weather proxies are exported
to a separate reserved file; existing 2026 USGS observations stay
development/exposed. This separation is not access control. M14.3–5
must freeze all design and selection using development only, before
evaluating a reserved marine target period. Coverage-only inspection
of reserved dates is permitted and documented. No skill is calculated
by M14.1–2. Historical sensor continuity, source-QA differences and
minimum paired coverage must be checked before final evaluation.
The reserved period is retrospective and not as-issued operational data.

Inspect `INDEX.md`, evidence stage `target_evidence.csv`,
`replication_priorities.csv`, `external_edge_evidence.csv`, plan stage
`acquisition_plan.json` and `deferred_sources.csv`, integration stage
`development_daily.csv`, `reserved_marine_daily.csv`, `coverage.csv`,
`task_status.csv`, `priority_temporal_readiness.csv`. The last table
reports exact observed target transitions and matched frozen M13 feature
coverage, not performance or independent replication.

No models trained, no causal/operational claims. M14.3–6 remain pending.
