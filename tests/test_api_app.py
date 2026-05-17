"""Tests for the FastAPI application contract.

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

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sejny_buildability.api import app as api_app
from sejny_buildability.settings import AppSettings


def test_api_exposes_search_and_plan_endpoints(filesystem_settings) -> None:  # type: ignore[no-untyped-def]
    """The application should expose search, parcel, plan, and coverage endpoints."""
    client = TestClient(api_app.create_app(filesystem_settings))

    search_response = client.get("/api/parcels/search", params={"q": "1/1"})
    parcel_response = client.get("/api/parcels/200905_2.0001.1/1")
    plan_response = client.get("/api/plans/mpzp-konstantynowka-2020")
    coverage_response = client.get("/api/coverage/summary")
    runtime_response = client.get("/api/runtime")
    tile_response = client.get("/api/tiles/parcels/0/0/0.mvt")

    assert search_response.status_code == 200
    assert parcel_response.status_code == 200
    assert plan_response.status_code == 200
    assert coverage_response.status_code == 200
    assert runtime_response.json() == {"repository_kind": "filesystem", "tiles_enabled": False}
    assert tile_response.status_code == 501


def test_api_returns_404_for_missing_parcel(filesystem_settings) -> None:  # type: ignore[no-untyped-def]
    """Missing parcels should return HTTP 404."""
    client = TestClient(api_app.create_app(filesystem_settings))

    response = client.get("/api/parcels/does-not-exist")

    assert response.status_code == 404


def test_api_runtime_reports_postgis_tile_capability(monkeypatch, filesystem_settings) -> None:  # type: ignore[no-untyped-def]
    """Runtime endpoint should report when the app is serving the PostGIS map backend."""

    class FakeRepository:
        def get_coverage_summary(self):  # type: ignore[no-untyped-def]
            return {
                "unit_id": "200905_2",
                "total_parcels": 1,
                "profiled_parcels": 1,
                "profiled_ratio": 1.0,
                "matched_zone_profiles": 0,
                "legacy_default_profiles": 1,
                "source_documents": 10,
                "public_wz_documents": 0,
                "generated_at": "2026-04-22T00:00:00+00:00",
            }

    monkeypatch.setattr(api_app, "build_repository", lambda _settings: FakeRepository())
    settings = filesystem_settings.model_copy(update={"repository_kind": "postgis"})
    client = TestClient(api_app.create_app(settings))

    response = client.get("/api/runtime")

    assert response.json() == {"repository_kind": "postgis", "tiles_enabled": True}


def test_api_port_is_available_accepts_ephemeral_port() -> None:
    """Port probing should allow an OS-assigned local port."""
    settings = AppSettings(api_host="127.0.0.1", api_port=0)

    assert api_app.api_port_is_available(settings) is True


def test_existing_api_matches_validates_health_payload(monkeypatch, filesystem_settings) -> None:  # type: ignore[no-untyped-def]
    """Startup checks should recognize an already-running compatible API."""

    class FakeResponse:
        status_code = 200

        def json(self) -> dict[str, object]:
            return {"unit_id": "200905_2", "total_parcels": 1, "profiled_parcels": 1}

    class FakeClient:
        def __init__(self, timeout: float) -> None:
            self.timeout = timeout

        def __enter__(self) -> FakeClient:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def get(self, _url: str) -> FakeResponse:
            return FakeResponse()

    monkeypatch.setattr(api_app.httpx, "Client", FakeClient)

    assert api_app.existing_api_matches(filesystem_settings) is True


def test_api_fails_fast_when_filesystem_cache_is_missing(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """Startup should fail early when Tier 1 gold caches have not been generated."""
    settings = AppSettings(
        api_cache_root=tmp_path / "api-cache",
        data_root=tmp_path / "lakehouse",
        repository_kind="filesystem",
    )

    with (
        pytest.raises(
            RuntimeError,
            match="Filesystem API cache is not ready",
        ),
        TestClient(api_app.create_app(settings)),
    ):
        pass


def test_api_root_returns_landing_page_when_frontend_bundle_is_missing(
    filesystem_settings,
    monkeypatch,
    tmp_path: Path,
) -> None:  # type: ignore[no-untyped-def]
    """Root should explain how to access the UI when no frontend build is available."""
    monkeypatch.setattr(api_app, "resolve_frontend_dist_path", lambda: tmp_path / "missing-dist")
    client = TestClient(api_app.create_app(filesystem_settings))

    root_response = client.get("/")
    favicon_response = client.get("/favicon.ico")

    assert root_response.status_code == 200
    assert '<html lang="pl">' in root_response.text
    assert "FastAPI działa poprawnie" in root_response.text
    assert "make frontend-build" in root_response.text
    assert favicon_response.status_code == 204


def test_api_root_serves_built_frontend_bundle(
    filesystem_settings,
    monkeypatch,
    tmp_path: Path,
) -> None:  # type: ignore[no-untyped-def]
    """Root and static assets should be served from frontend/dist when available."""
    frontend_dist = tmp_path / "frontend-dist"
    assets_dir = frontend_dist / "assets"
    assets_dir.mkdir(parents=True)
    (frontend_dist / "index.html").write_text(
        "<!doctype html><html><body><div id='root'>frontend bundle</div></body></html>",
        encoding="utf-8",
    )
    (assets_dir / "app.js").write_text("console.log('frontend bundle');", encoding="utf-8")
    monkeypatch.setattr(api_app, "resolve_frontend_dist_path", lambda: frontend_dist)
    client = TestClient(api_app.create_app(filesystem_settings))

    root_response = client.get("/")
    asset_response = client.get("/assets/app.js")

    assert root_response.status_code == 200
    assert "frontend bundle" in root_response.text
    assert asset_response.status_code == 200
    assert "frontend bundle" in asset_response.text


def test_ensure_api_startable_returns_false_when_matching_api_is_already_running(
    filesystem_settings,
    monkeypatch,
) -> None:  # type: ignore[no-untyped-def]
    """Repeated local startup should be a no-op when this API already owns the port."""
    monkeypatch.setattr(api_app, "api_port_is_available", lambda _settings: False)
    monkeypatch.setattr(api_app, "existing_api_matches", lambda _settings: True)

    assert api_app.ensure_api_startable(filesystem_settings) is False


def test_ensure_api_startable_raises_for_conflicting_non_api_process(
    filesystem_settings,
    monkeypatch,
) -> None:  # type: ignore[no-untyped-def]
    """A foreign process on the configured port should produce an actionable error."""
    monkeypatch.setattr(api_app, "api_port_is_available", lambda _settings: False)
    monkeypatch.setattr(api_app, "existing_api_matches", lambda _settings: False)

    with pytest.raises(RuntimeError, match="make api-stop"):
        api_app.ensure_api_startable(filesystem_settings)
