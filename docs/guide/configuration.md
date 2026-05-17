# Configuration

Configuration is driven by `sejny_buildability.settings.AppSettings` and the `SEJNY_*` environment variables.

## Common variables

- `SEJNY_DEFAULT_UNIT_ID`: cadastral unit id, defaults to `200905_2`
- `SEJNY_DATA_ROOT`: lakehouse root, defaults to `data/lakehouse`
- `SEJNY_API_CACHE_ROOT`: filesystem serving cache, defaults to `data/api-cache`
- `SEJNY_REPOSITORY_KIND`: `filesystem` or `postgis`
- `SEJNY_POSTGIS_DSN`: connection string for the serving database, defaulting to `postgresql://postgres:postgres@localhost:15432/sejny_buildability`
- `SEJNY_FRONTEND_ORIGIN`: allowed frontend origin for CORS
- `SEJNY_API_HOST`: bind host for the local FastAPI server, defaults to `0.0.0.0`
- `SEJNY_API_PORT`: bind port for the local FastAPI server, defaults to `8000`
- `VITE_API_BASE_URL`: frontend API base URL, defaults to `http://localhost:8000`

`VITE_API_BASE_URL` is read by Vite at dev-server startup and at frontend build
time. When `SEJNY_API_PORT` is not `8000`, pass the same host and port to the
frontend command so search, runtime checks, and map tiles call the running API.

## Spark runtime settings

Nested values are available under `SEJNY_SPARK__*`, for example:

- `SEJNY_SPARK__SPARK_MASTER`
- `SEJNY_SPARK__SPARK_VERSION`
- `SEJNY_SPARK__SEDONA_VERSION`
- `SEJNY_SPARK__JAVA_VERSION`

## Canonical storage paths

- Bronze parcels: `data/lakehouse/bronze/parcels/parcels.jsonl`
- Bronze registry: `data/lakehouse/bronze/source_documents/registry.jsonl`
- Bronze plan zones: `data/lakehouse/bronze/plan_zones/*.jsonl`
- Spark runtime cache: `data/lakehouse/_runtime/ivy`
- Silver parcels: `data/lakehouse/silver/parcels`
- Silver plan acts: `data/lakehouse/silver/plan_acts`
- Silver rule citations: `data/lakehouse/silver/rule_citations`
- Gold profiles: `data/lakehouse/gold/parcel_build_profiles`
- API cache: `data/api-cache`
