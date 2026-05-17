# Installation

## Prerequisites

- Python `3.10`
- Java `11`
- `uv`
- Docker and Docker Compose for the PostGIS-backed local stack
- Node `20` if you plan to run the frontend outside Docker

## Backend setup

```bash
uv python install 3.10
uv sync --extra dev --extra docs
make doctor
```

The recommended local validation path is:

- Tier 1 backend/API: `make bronze-parcels`, `make bronze-documents`, `make silver`, `make gold`, `make api`
- Tier 2 fast map: `docker compose up -d postgis`, `make publish`, `SEJNY_REPOSITORY_KIND=postgis make api`

Tier 2 uses host port `15432` for PostGIS by default to avoid conflicts with a
local PostgreSQL daemon on `5432`.

If you move the API off port `8000`, also pass the matching URL to the frontend
with `VITE_API_BASE_URL`, for example:

```bash
VITE_API_BASE_URL=http://localhost:8001 make frontend-dev
```

## Frontend setup

```bash
npm --prefix frontend install
```

The React app calls `VITE_API_BASE_URL`, defaulting to
`http://localhost:8000`. A visible `Failed to fetch` notice means the frontend
started but the API at that base URL is not reachable.

## Docker-based setup

The repository also ships with a Compose workflow:

```bash
docker compose up -d postgis
docker compose up api frontend
```

The backend container includes Python `3.10`, Java `11`, and `uv`. Spark jobs run inside the same runtime image.
