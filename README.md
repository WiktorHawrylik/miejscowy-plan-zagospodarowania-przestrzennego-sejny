# Sejny Buildability Atlas

PySpark/Sedona application for answering a practical question for gmina wiejska Sejny:

`What kind of house can be built on a given parcel, based on official source documents?`

## What the project does

- Downloads and normalizes official MPZP acts from [eDziennik Województwa Podlaskiego](https://edziennik.bialystok.uw.gov.pl/).
- Builds a parcel database from the official WFS endpoint at [sejny.geoportal2.pl](https://sejny.geoportal2.pl/map/geoportal/wfs.php?service=WFS&request=GetCapabilities).
- Hyper-scalable spatial matching in PySpark 3.5 + Apache Sedona and writes canonical outputs to GeoParquet.
- Publishes serving caches to PostGIS for fast vector-tile delivery.
- Exposes a FastAPI backend and a React + MapLibre frontend for interactive parcel exploration.

## Verified source facts

- Official cadastral unit used by the project: `NUMER_JEDNOSTKI=200905_2`.
- Official WFS `resultType=hits` returned `12,810` parcels for the unit on `2026-04-22`.
- Verified MPZP source PDFs include, among others:
  - [Uchwała 2011 poz. 1226](https://edziennik.bialystok.uw.gov.pl/WDU_B/2011/107/1226/akt.pdf)
  - [Konstantynówka 2020 poz. 5417](https://edziennik.bialystok.uw.gov.pl/WDU_B/2020/5417/oryginal/akt.pdf)
  - [Radziuszki 2023 poz. 5929](https://edziennik.bialystok.uw.gov.pl/WDU_B/2023/5929/oryginal/akt.pdf)
  - [Klejwy 2025 poz. 4804](https://edziennik.bialystok.uw.gov.pl/WDU_B/2025/4804/oryginal/akt.pdf)

## Runtime

- Python `3.10`
- Java `11`
- Spark `3.5`
- Apache Sedona `1.8.1`
- PostGIS `3.4+`
- Node `20` for the frontend

## Quick Start

### Full local app in development mode

Use this path when you want the complete React + MapLibre UI, FastAPI backend,
parcel search, parcel details, coverage summary, and PostGIS-backed vector
tiles.

In the development workflow there are two local servers:

- Frontend UI: [http://localhost:5173/](http://localhost:5173/)
- FastAPI backend and API docs: [http://localhost:8000/docs](http://localhost:8000/docs)

Open `localhost:5173` for the map UI. Port `8000` is the API server; it only
serves the React UI directly after you build `frontend/dist` with
`make frontend-build`.

```bash
# 1. Install the Python runtime expected by Spark, Sedona, and the API.
uv python install 3.10

# 2. Create/update the repository virtual environment with app, dev, and docs dependencies.
uv sync --extra dev --extra docs

# 3. Install frontend dependencies for the Vite development server.
make frontend-install

# 4. Check local prerequisites before doing slower data work.
make doctor

# 5. Build the bronze parcel snapshot from the official WFS endpoint.
make bronze-parcels

# 6. Build the bronze MPZP source document registry and download source artifacts.
make bronze-documents

# 7. Normalize bronze inputs into silver Parquet/GeoParquet datasets.
make silver

# 8. Build gold parcel buildability profiles and filesystem API cache files.
make gold

# 9. Start PostGIS because full map mode serves fast vector tiles from database tables.
docker compose up -d postgis

# 10. Publish gold outputs into PostGIS tables used by the API and tile endpoints.
make publish

# 11. Start FastAPI in PostGIS mode on port 8000 in one terminal.
SEJNY_REPOSITORY_KIND=postgis make api

# 12. Start the Vite frontend in another terminal.
VITE_API_BASE_URL=http://localhost:8000 make frontend-dev
```

Open [http://localhost:5173/](http://localhost:5173/) after both servers start.
Confirm the full map runtime with:

```bash
curl http://localhost:8000/api/runtime
```

The response should include `"repository_kind":"postgis"` and
`"tiles_enabled":true`.

If port `8000` is already occupied by another process, you can either stop the
local backend with:

```bash
make api-stop
```

or start the API on a different port and point the frontend at the same URL:

```bash
SEJNY_REPOSITORY_KIND=postgis API_PORT=8001 make api
VITE_API_BASE_URL=http://localhost:8001 make frontend-dev
```

Then open [http://localhost:5173/](http://localhost:5173/). The Vite frontend
reads `VITE_API_BASE_URL` when it starts, so restart `make frontend-dev` after
changing the API port.

If you want a single-port built UI instead of the live Vite server, build the
frontend with the API URL you will serve from and then open the API root:

```bash
VITE_API_BASE_URL=http://localhost:8000 make frontend-build
SEJNY_REPOSITORY_KIND=postgis make api
```

Then open [http://localhost:8000/](http://localhost:8000/). This path serves the
static bundle from `frontend/dist`; it is not the default live development UI.

If the UI shows `Failed to fetch`, the React app loaded but cannot reach
`VITE_API_BASE_URL`. Check that the API is running and that the runtime endpoint
responds from the same browser machine:

```bash
curl http://localhost:8000/api/runtime
```

The response must be reachable before the map initializes. For the parcel and
zone layers, it must also report `"repository_kind":"postgis"` and
`"tiles_enabled":true`.

If `make publish` reports that PostGIS is reachable but the expected role or
database does not exist, the local Docker volume was likely initialized by an
older repo configuration. Reset it with:

```bash
make compose-reset-postgis
make publish
```

The `make` targets pin both `PYSPARK_PYTHON` and `PYSPARK_DRIVER_PYTHON` to the
repository `.venv` interpreter and keep Ivy package resolution inside
`data/lakehouse/_runtime/ivy`, so local Spark workers do not silently fall back
to a different system Python.

The local Compose stack intentionally publishes PostGIS on host port `15432`,
not `5432`, to avoid collisions with Homebrew PostgreSQL installs and SSH
tunnels on macOS. The default `SEJNY_POSTGIS_DSN` already points at that port.

### Tier 1: Backend/API-only workflow

Use this lighter path when you only need filesystem-backed API endpoints and do
not need the interactive vector-tile map yet:

```bash
uv python install 3.10
uv sync --extra dev --extra docs
make doctor
make bronze-parcels
make bronze-documents
make silver
make gold
make api
```

Tier 1 gives you:

- working bronze, silver, and gold lakehouse outputs
- filesystem-backed API search, parcel detail, plan detail, and coverage endpoints
- `/api/runtime` reporting `tiles_enabled: false`
- a non-404 root page at [http://localhost:8000/](http://localhost:8000/) with local UI instructions
- explicit fallback/manual-review statuses when source normalization is incomplete

Tier 1 does not give you PostGIS-backed vector tiles yet. In filesystem mode,
`/api/tiles/*` remains a Tier 2 capability by design.

If `frontend/dist` already exists, `make api` also serves that built frontend
bundle directly from FastAPI at [http://localhost:8000/](http://localhost:8000/).
Otherwise the root page explains how to run `make frontend-dev` or
`make frontend-build`.

Convenience verification command:

```bash
make e2e-local
```

PostGIS map-mode verification command:

```bash
make e2e-map
```

### Docker Compose workflow

```bash
docker compose up -d postgis
docker compose run --rm api uv run sejny-buildability-bronze-parcels
docker compose run --rm api uv run sejny-buildability-bronze-documents --download
docker compose run --rm api uv run sejny-buildability-silver
docker compose run --rm api uv run sejny-buildability-gold
docker compose run --rm api uv run sejny-buildability-publish
docker compose up api frontend
```

Open:

- API: [http://localhost:8000/docs](http://localhost:8000/docs)
- Frontend: [http://localhost:5173](http://localhost:5173)

## Repository layout

```text
src/sejny_buildability/
  api/          FastAPI routes and repository implementations
  spark/        Bronze, silver, gold, and publish jobs
  models.py     Shared API and pipeline models
  settings.py   Runtime paths and environment settings
frontend/       React + MapLibre user interface
data/           Lakehouse and cache conventions
docker/         Runtime images for compose-based development
```

## Current limitations

- Legacy gmina-wide plan geometry still needs manual reconstruction from older source materials. See
  [Legacy Plan Reconstruction](docs/guide/legacy-plan-reconstruction.md) for what this means and how to add a curated layer.
- Public WZ coverage is modeled as an optional supplemental layer, not as the primary completeness driver.
- The frontend depends on PostGIS-backed vector tiles; filesystem mode is a first-class Tier 1 backend/API mode, but not the full fast map.

## Development

Primary commands:

```bash
make format
make lint
make test
make docs
make license-audit
```

See [CONTRIBUTING.md](CONTRIBUTING.md), [AGENTS.md](AGENTS.md), and [docs](docs/index.md) for detailed guidance.
