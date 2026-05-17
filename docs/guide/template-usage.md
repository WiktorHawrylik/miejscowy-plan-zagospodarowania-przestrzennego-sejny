# Pipeline Usage

This page describes the intended order of operations for the Sejny
buildability pipeline and the difference between Tier 1 and Tier 2 local
serving modes.

## Preflight

Purpose: verify that the local machine can run the documented workflow before
long Spark jobs start.

Command:

```bash
make doctor
```

Checks include:

- Python `3.10`
- Java `11`
- repository `.venv`
- Spark/Sedona runtime config and Ivy cache path
- live reachability of the official WFS and eDziennik sources

## Bronze

Purpose: capture source artifacts without losing provenance.

Commands:

```bash
make bronze-parcels
make bronze-documents
```

Outputs:

- parcel snapshot JSONL
- source registry JSONL with extraction statuses and fallback/manual-review reasons
- downloaded PDFs and extracted text
- parsed GML attachments saved as raw zone JSONL when available

## Silver

Purpose: normalize raw inputs into stable analytical tables.

Command:

```bash
make silver
```

Outputs:

- parcels as `GeoParquet`
- plan acts as `Parquet`
- plan zones as `GeoParquet`
- rule citations as `Parquet`
- placeholder WZ table as `Parquet`

## Gold

Purpose: build parcel-facing answers and filesystem API caches.

Command:

```bash
make gold
```

Outputs:

- parcel build profiles
- parcel-zone matches
- coverage metrics
- filesystem API caches

After `gold`, the filesystem-backed API is a supported Tier 1 runtime for
search, parcel detail, plan detail, and coverage endpoints.

## Tier 1 serving

Purpose: serve backend/API functionality without PostGIS.

Command:

```bash
make api
```

Filesystem mode is expected to return `501` for tile endpoints. That is not a
pipeline failure; it simply means Tier 2 serving has not been enabled yet.

Convenience smoke target:

```bash
make e2e-local
```

## Tier 2 serving

Purpose: publish results to the fast map stack.

Commands:

```bash
docker compose up -d postgis
make publish
make frontend-install
```

Run the API and frontend as two long-lived processes:

```bash
SEJNY_REPOSITORY_KIND=postgis make api
```

```bash
make frontend-dev
```

PostGIS is a serving cache. The canonical source of truth remains the lakehouse
outputs under `data/lakehouse`.

The frontend fetches `VITE_API_BASE_URL`, which defaults to
`http://localhost:8000`. If the API runs on another port, start Vite with the
matching URL, for example:

```bash
VITE_API_BASE_URL=http://localhost:8001 make frontend-dev
```

`Failed to fetch` in the UI means the frontend loaded but cannot reach that API
base URL. The map waits for `/api/runtime`; it will not initialize until the
endpoint responds.

Convenience smoke target:

```bash
make e2e-map
```
