# Legacy Plan Reconstruction

This page explains the current README limitation:

> Legacy gmina-wide plan geometry still needs manual reconstruction from older source materials.

## What it means

The application already downloads parcel geometry and can read machine-readable
GML attachments when newer MPZP acts publish them. Those records become bronze
plan-zone files under:

```text
data/lakehouse/bronze/plan_zones/*.jsonl
```

The older gmina-wide 2003 base plan is different. It is known as an official
source document, but its parcel-ready zone polygons are not yet available as a
machine-readable GML layer in this repository. Because those zone polygons are
missing, parcels that do not intersect a normalized newer plan zone receive the
fallback status `legacy_default`.

In practice, `legacy_default` means:

- the parcel is treated as covered by the legacy 2003 gmina-wide MPZP baseline
- the app cannot yet say which exact legacy zone polygon the parcel intersects
- the app cannot yet show a source-specific legacy zone boundary on the map
- the app should be treated as incomplete for parcel-level legacy zoning detail

## Why this is manual

Older planning acts often publish text and scanned map attachments instead of a
clean vector dataset. To make them usable by the pipeline, someone must either
obtain an authoritative vector layer from the municipality or reconstruct the
zone polygons from the official map materials.

Manual reconstruction means producing reviewed, traceable `PlanZone` records
from the official source materials, not guessing parcel rules from the fallback
summary.

## Required output format

The silver pipeline reads one JSON object per line from bronze plan-zone files.
For the 2003 base plan, create:

```text
data/lakehouse/bronze/plan_zones/mpzp-gmina-sejny-2003-base.jsonl
```

Each line must match the `PlanZone` model:

```json
{"plan_id":"mpzp-gmina-sejny-2003-base","source_document_id":"mpzp-gmina-sejny-2003-base","zone_id":"mpzp-gmina-sejny-2003-base:MN-1","zone_symbol":"MN-1","zone_name":"Teren zabudowy mieszkaniowej jednorodzinnej","land_use":"zabudowa mieszkaniowa jednorodzinna","rule_summary":"Paraphrased rule summary with section or drawing reference, for example: ustalenia dla MN, see source act and plan drawing.","geometry_wkt":"POLYGON ((23.1 54.1, 23.2 54.1, 23.2 54.2, 23.1 54.2, 23.1 54.1))","srid":4326,"parsing_status":"curated"}
```

Field notes:

- `plan_id` and `source_document_id` must use `mpzp-gmina-sejny-2003-base`.
- `zone_id` must be stable and unique. Use the plan id plus the zone symbol, or
  add a suffix when the same symbol appears in multiple polygons.
- `zone_symbol` should match the symbol used on the official drawing.
- `zone_name`, `land_use`, and `rule_summary` should be conservative
  paraphrases from the act and drawing legend.
- `geometry_wkt` must be valid polygon or multipolygon WKT in EPSG:4326.
- `srid` should be `4326`.
- `parsing_status` should be `curated` for manually reviewed records.

## Reconstruction workflow

1. Collect the official materials.

   Start from the 2003 base act in eDziennik and the later 2011 consolidated
   text already listed in the source registry. If the original drawing is not
   downloadable as a vector attachment, obtain the drawing from official archive
   materials or the municipality.

2. Identify superseded areas before digitizing everything.

   Newer plans may replace parts of the 2003 base plan. The current gold matcher
   selects the largest intersecting zone per parcel and does not yet implement a
   legal precedence rule for overlapping plans. For the safest current workflow,
   clip reconstructed legacy polygons so they cover only areas not covered by
   newer normalized plan zones. Alternatively, update the matcher first so newer
   plans always override the legacy base layer.

3. Digitize or import the zone polygons.

   Preferred path: obtain an authoritative vector layer and transform it to
   EPSG:4326.

   Manual path: georeference the official scanned drawing in QGIS against
   stable cadastral, road, water, or boundary features; digitize one polygon per
   zoning area; and keep notes about control points, residual error, source map,
   and reviewer.

4. Attribute each polygon.

   Add at least `zone_symbol`, `zone_name`, `land_use`, and `rule_summary`.
   Keep the text short and source-backed. Put legal interpretation in source
   references and tests, not in improvised map labels.

5. Export as JSONL.

   Convert the reviewed polygons into
   `data/lakehouse/bronze/plan_zones/mpzp-gmina-sejny-2003-base.jsonl`, with one
   valid JSON object per line and `geometry_wkt` in EPSG:4326.

6. Run the pipeline from silver onward.

   ```bash
   make silver
   make gold
   docker compose up -d postgis
   make publish
   VITE_API_BASE_URL=http://localhost:8000 make frontend-build
   SEJNY_REPOSITORY_KIND=postgis make api
   ```

7. Check coverage changed in the expected direction.

   ```bash
   curl http://localhost:8000/api/coverage/summary
   ```

   `matched_zone_profiles` should increase and `legacy_default_profiles` should
   decrease for the reconstructed area.

## Quality checks before trusting the layer

- Every polygon has an official source and a reviewer note.
- Geometries are valid polygons or multipolygons.
- The layer uses EPSG:4326 before entering the pipeline.
- Legacy polygons are clipped or precedence handling is implemented.
- A sample of parcels near zone boundaries is manually checked in the UI.
- `make e2e-map` passes after publish.

## When code changes are needed

Documentation and a curated JSONL layer are enough if you reconstruct only
non-overlapping legacy areas. Code changes are needed if you load overlapping
legacy and newer plan zones, because the current matcher does not yet encode
plan precedence. In that case, update the gold matching logic before trusting
parcel-level results.
