# Quick Start

This walkthrough uses the verified Sejny sources and distinguishes between the
two supported local operating modes:

- Tier 1: backend/API complete after `gold`
- Tier 2: full fast map after `publish + PostGIS`

## 1. Preflight the local environment

```bash
uv python install 3.10
uv sync --extra dev --extra docs
make doctor
```

`make doctor` checks Python `3.10`, Java `11`, the repository `.venv`, local
Spark/Sedona runtime paths, and live reachability of the official WFS and
eDziennik endpoints.

## 2. Build Tier 1 backend/API outputs

Run the documented pipeline step by step:

```bash
make bronze-parcels
make bronze-documents
make silver
make gold
make api
```

If `8000` is already in use, stop the local backend with `make api-stop` or
run the API on a different port. When serving a built frontend from FastAPI,
rebuild the bundle with the same API base URL before starting the server:

```bash
VITE_API_BASE_URL=http://localhost:8001 make frontend-build
API_PORT=8001 make api
```

After `make gold`, the filesystem-backed API is a supported runtime mode. It
serves:

- `GET /` as a landing page, or the built frontend if `frontend/dist` exists
- `GET /api/parcels/search`
- `GET /api/parcels/{parcel_id}`
- `GET /api/plans/{plan_id}`
- `GET /api/coverage/summary`

Tier 1 intentionally does not promise PostGIS-backed vector tiles yet.

If you want one command that verifies the full Tier 1 chain without leaving a
server process running, use:

```bash
make e2e-local
```

## 3. Build Tier 2 fast-map outputs

Start PostGIS and publish the serving cache:

```bash
docker compose up -d postgis
make publish
make frontend-install
```

Then start the API in one terminal:

```bash
SEJNY_REPOSITORY_KIND=postgis make api
```

Start the Vite frontend in another terminal:

```bash
make frontend-dev
```

The local PostGIS container is exposed on host port `15432` so it does not
fight with an existing PostgreSQL server or SSH tunnel on `5432`.

If `make publish` says the configured PostGIS role or database does not exist,
the container is usually reusing an older development volume. Recreate it with:

```bash
make compose-reset-postgis
```

Tier 2 adds:

- `/api/runtime` with `tiles_enabled: true`
- `/api/tiles/parcels/{z}/{x}/{y}.mvt`
- `/api/tiles/zones/{z}/{x}/{y}.mvt`
- the fast MapLibre frontend

If the frontend shows `Failed to fetch`, it cannot reach the API URL baked into
`VITE_API_BASE_URL`. Confirm the backend with:

```bash
curl http://localhost:8000/api/runtime
```

If you run the API on another port, pass the same URL to the frontend command,
for example `VITE_API_BASE_URL=http://localhost:8001 make frontend-dev`.

If you want one command that verifies publish readiness and the map-facing API
contract, use:

```bash
make e2e-map
```

## 4. Open the application

- API root: [http://localhost:8000/](http://localhost:8000/)
- API docs: [http://localhost:8000/docs](http://localhost:8000/docs)
- Frontend: [http://localhost:5173](http://localhost:5173)
