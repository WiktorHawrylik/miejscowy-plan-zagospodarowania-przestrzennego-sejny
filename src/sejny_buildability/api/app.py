"""FastAPI application exposing parcel and plan endpoints.

Copyright (C) 2026 Wiktor Hawrylik

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU Affero General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
GNU Affero General Public License for more details.

You should have received a copy of the GNU Affero General Public License
along with this program. If not, see <https://www.gnu.org/licenses/>.
"""

from __future__ import annotations

import socket
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from html import escape
from pathlib import Path

import httpx
import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, ORJSONResponse

from sejny_buildability.api.repository import ParcelRepository, build_repository, ensure_filesystem_api_cache_ready
from sejny_buildability.models import CoverageSummary, ParcelBuildProfile, ParcelSearchResult, PlanAct, RuntimeStatus
from sejny_buildability.settings import AppSettings, get_settings

settings_dependency = Depends(get_settings)
REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
FRONTEND_DIST_PATH = REPOSITORY_ROOT / "frontend" / "dist"
API_HEALTHCHECK_FIELDS = frozenset({"unit_id", "total_parcels", "profiled_parcels"})
HTTP_OK = 200


def get_repository(settings: AppSettings = settings_dependency) -> ParcelRepository:
    """Return the configured repository."""
    return build_repository(settings)


repository_dependency = Depends(get_repository)


def resolve_frontend_dist_path() -> Path:
    """Return the bundled frontend build directory."""
    return FRONTEND_DIST_PATH


def frontend_bundle_exists(frontend_dist_path: Path) -> bool:
    """Return whether the frontend bundle is available for static serving."""
    return (frontend_dist_path / "index.html").is_file()


def resolve_frontend_asset(frontend_dist_path: Path, asset_path: str) -> Path | None:
    """Resolve a static frontend asset while preventing path traversal."""
    candidate = (frontend_dist_path / asset_path).resolve()
    dist_root = frontend_dist_path.resolve()
    if candidate != dist_root and dist_root not in candidate.parents:
        return None
    if candidate.is_file():
        return candidate
    return None


def build_root_landing_page(settings: AppSettings, frontend_bundle_ready: bool) -> str:
    """Render a small HTML landing page for local API-first workflows."""
    project_name = escape("Atlas możliwości zabudowy gminy Sejny")
    repository_kind = escape(settings.repository_kind)
    tile_status = (
        "dostępne po `make publish` w trybie PostGIS"
        if repository_kind == "postgis"
        else "wyłączone w plikowym trybie Tier 1"
    )
    frontend_hint = (
        "<p class='status ok'>Wykryto zbudowany pakiet interfejsu. "
        "Odśwież <code>/</code>, aby otworzyć statyczny interfejs.</p>"
        if frontend_bundle_ready
        else "<p class='status'>Nie wykryto zbudowanego pakietu interfejsu. "
        "Uruchom <code>make frontend-build</code>, aby FastAPI serwowało statyczny interfejs, "
        "albo <code>make frontend-dev</code>, aby użyć serwera deweloperskiego Vite na porcie 5173.</p>"
    )
    return f"""<!DOCTYPE html>
<html lang="pl">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>{project_name}</title>
    <link rel="icon" href="data:," />
    <style>
      :root {{
        color-scheme: light;
        font-family: "Iowan Old Style", "Palatino Linotype", "Book Antiqua", Georgia, serif;
        background:
          radial-gradient(circle at top left, rgba(214, 166, 95, 0.22), transparent 32rem),
          linear-gradient(180deg, #f6f0e4 0%, #efe6d3 100%);
        color: #182326;
      }}
      * {{ box-sizing: border-box; }}
      body {{
        margin: 0;
        min-height: 100vh;
        display: grid;
        place-items: center;
        padding: 2rem;
      }}
      main {{
        width: min(56rem, 100%);
        background: rgba(255, 252, 245, 0.92);
        border: 1px solid rgba(24, 35, 38, 0.12);
        border-radius: 1.5rem;
        padding: 2rem;
        box-shadow: 0 20px 60px rgba(24, 35, 38, 0.12);
      }}
      h1 {{
        margin: 0 0 0.75rem;
        font-size: clamp(2rem, 4vw, 3.4rem);
        line-height: 1.05;
      }}
      p {{
        margin: 0 0 1rem;
        line-height: 1.55;
      }}
      code {{
        font-family: "SFMono-Regular", "SF Mono", Menlo, Monaco, Consolas, monospace;
        font-size: 0.95em;
      }}
      .eyebrow {{
        letter-spacing: 0.08em;
        text-transform: uppercase;
        font-size: 0.78rem;
        color: #8b5e3c;
      }}
      .status {{
        margin: 1rem 0 0;
        padding: 0.9rem 1rem;
        border-radius: 1rem;
        background: #f0e7d5;
      }}
      .status.ok {{
        background: #e4efe7;
      }}
      .grid {{
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(14rem, 1fr));
        gap: 1rem;
        margin-top: 1.5rem;
      }}
      .card {{
        background: #fffaf1;
        border-radius: 1rem;
        padding: 1rem;
        border: 1px solid rgba(24, 35, 38, 0.08);
      }}
      a {{
        color: #0f5c73;
        text-decoration-thickness: 0.08em;
      }}
      ul {{
        margin: 0.75rem 0 0;
        padding-left: 1.1rem;
      }}
    </style>
  </head>
  <body>
    <main>
      <p class="eyebrow">Środowisko zaplecza/API Tier 1</p>
      <h1>{project_name}</h1>
      <p>
        FastAPI działa poprawnie. Żądanie trafiło do <code>/</code>, czyli wejścia zaplecza.
        Serwer działa teraz w trybie <code>{repository_kind}</code>, a kafle wektorowe są {escape(tile_status)}.
      </p>
      {frontend_hint}
      <div class="grid">
        <section class="card">
          <strong>Przydatne adresy API</strong>
          <ul>
            <li><a href="/docs">/docs</a> dla interaktywnej dokumentacji API</li>
            <li><a href="/api/coverage/summary">/api/coverage/summary</a> dla pokrycia potoku danych</li>
            <li><a href="/api/parcels/search?q=222">/api/parcels/search?q=222</a> do wyszukiwania działek</li>
          </ul>
        </section>
        <section class="card">
          <strong>Opcje interfejsu</strong>
          <ul>
            <li><code>make frontend-dev</code> uruchamia interfejs Vite na porcie 5173</li>
            <li><code>make frontend-build</code> pozwala serwować zbudowany interfejs przez FastAPI</li>
            <li>
              <code>SEJNY_REPOSITORY_KIND=postgis make api</code> oraz
              <code>make publish</code> włącza tryb mapy z kaflami wektorowymi
            </li>
          </ul>
        </section>
      </div>
    </main>
  </body>
</html>
"""


def resolve_api_base_url(settings: AppSettings) -> str:
    """Return the loopback URL used for local API startup checks."""
    host = "127.0.0.1" if settings.api_host in {"0.0.0.0", "::"} else settings.api_host
    return f"http://{host}:{settings.api_port}"


def api_port_is_available(settings: AppSettings) -> bool:
    """Return whether the configured API port can be bound locally."""
    family = socket.AF_INET6 if ":" in settings.api_host and settings.api_host != "0.0.0.0" else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as probe_socket:
        probe_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe_socket.bind((settings.api_host, settings.api_port))
        except OSError:
            return False
    return True


def existing_api_matches(settings: AppSettings) -> bool:
    """Return whether the configured port is already serving this API."""
    try:
        with httpx.Client(timeout=1.0) as client:
            response = client.get(f"{resolve_api_base_url(settings)}/api/coverage/summary")
            if response.status_code != HTTP_OK:
                return False
            payload = response.json()
    except (httpx.HTTPError, ValueError):
        return False
    if not isinstance(payload, dict):
        return False
    return API_HEALTHCHECK_FIELDS.issubset(payload)


def ensure_api_startable(settings: AppSettings) -> bool:
    """Verify that the configured API endpoint can be started safely."""
    if api_port_is_available(settings):
        return True
    if existing_api_matches(settings):
        print(f"API already running at {resolve_api_base_url(settings)}.")
        return False
    raise RuntimeError(
        f"API port {settings.api_port} is already in use by another process. "
        f"Stop it with `make api-stop` or run `API_PORT={settings.api_port + 1} make api`."
    )


def create_app(settings: AppSettings | None = None) -> FastAPI:
    """Create the FastAPI application."""
    resolved_settings = settings or get_settings()
    frontend_dist_path = resolve_frontend_dist_path()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        """Validate serving dependencies before the application starts handling requests."""
        if resolved_settings.repository_kind == "filesystem":
            ensure_filesystem_api_cache_ready(resolved_settings)
        else:
            build_repository(resolved_settings).get_coverage_summary()
        yield

    app = FastAPI(
        title=resolved_settings.project_name,
        default_response_class=ORJSONResponse,
        lifespan=lifespan,
        version="0.1.0",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[resolved_settings.frontend_origin],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    if settings is not None:
        app.dependency_overrides[get_settings] = lambda: resolved_settings

    @app.get("/", include_in_schema=False)
    def get_root() -> Response:
        if frontend_bundle_exists(frontend_dist_path):
            return FileResponse(frontend_dist_path / "index.html")
        return HTMLResponse(build_root_landing_page(resolved_settings, frontend_bundle_ready=False))

    @app.get("/favicon.ico", include_in_schema=False)
    def get_favicon() -> Response:
        favicon_path = resolve_frontend_asset(frontend_dist_path, "favicon.ico")
        if favicon_path is not None:
            return FileResponse(favicon_path)
        return Response(status_code=204)

    @app.get("/api/parcels/search", response_model=list[ParcelSearchResult])
    def search_parcels(
        q: str = Query(..., min_length=1, description="Parcel number, id, precinct, or plan id fragment."),
        limit: int = Query(20, ge=1, le=100),
        repository: ParcelRepository = repository_dependency,
    ) -> list[ParcelSearchResult]:
        return repository.search_parcels(q, limit=limit)

    @app.get("/api/parcels/{parcel_id:path}", response_model=ParcelBuildProfile)
    def get_parcel(
        parcel_id: str,
        repository: ParcelRepository = repository_dependency,
    ) -> ParcelBuildProfile:
        parcel = repository.get_parcel(parcel_id)
        if parcel is None:
            raise HTTPException(status_code=404, detail="Parcel not found")
        return parcel

    @app.get("/api/plans/{plan_id}", response_model=PlanAct)
    def get_plan(plan_id: str, repository: ParcelRepository = repository_dependency) -> PlanAct:
        plan = repository.get_plan(plan_id)
        if plan is None:
            raise HTTPException(status_code=404, detail="Plan not found")
        return plan

    @app.get("/api/coverage/summary", response_model=CoverageSummary)
    def get_coverage_summary(repository: ParcelRepository = repository_dependency) -> CoverageSummary:
        return repository.get_coverage_summary()

    @app.get("/api/runtime", response_model=RuntimeStatus)
    def get_runtime_status(settings: AppSettings = settings_dependency) -> RuntimeStatus:
        return RuntimeStatus(
            repository_kind=settings.repository_kind,
            tiles_enabled=settings.repository_kind == "postgis",
        )

    @app.get("/api/tiles/parcels/{z}/{x}/{y}.mvt")
    def get_parcel_tile(
        z: int,
        x: int,
        y: int,
        repository: ParcelRepository = repository_dependency,
    ) -> Response:
        try:
            tile = repository.get_tile(layer="parcels", z=z, x=x, y=y)
        except NotImplementedError as exc:
            raise HTTPException(status_code=501, detail=str(exc)) from exc
        return Response(content=tile, media_type="application/vnd.mapbox-vector-tile")

    @app.get("/api/tiles/zones/{z}/{x}/{y}.mvt")
    def get_zone_tile(
        z: int,
        x: int,
        y: int,
        repository: ParcelRepository = repository_dependency,
    ) -> Response:
        try:
            tile = repository.get_tile(layer="zones", z=z, x=x, y=y)
        except NotImplementedError as exc:
            raise HTTPException(status_code=501, detail=str(exc)) from exc
        return Response(content=tile, media_type="application/vnd.mapbox-vector-tile")

    @app.get("/{asset_path:path}", include_in_schema=False)
    def get_frontend_asset(asset_path: str) -> Response:
        if not frontend_bundle_exists(frontend_dist_path):
            return HTMLResponse(build_root_landing_page(resolved_settings, frontend_bundle_ready=False))

        if asset_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")

        asset = resolve_frontend_asset(frontend_dist_path, asset_path)
        if asset is not None:
            return FileResponse(asset)
        return FileResponse(frontend_dist_path / "index.html")

    return app


def main() -> None:
    """Run the FastAPI application with uvicorn."""
    settings = get_settings()
    try:
        should_start = ensure_api_startable(settings)
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc
    if not should_start:
        return
    uvicorn.run(
        "sejny_buildability.api.app:create_app",
        factory=True,
        host=settings.api_host,
        port=settings.api_port,
        reload=False,
    )


app = create_app()


if __name__ == "__main__":
    main()
