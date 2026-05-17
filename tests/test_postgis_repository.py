"""Tests for PostGIS-backed repository methods using mocked connections.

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

import pytest

from sejny_buildability.api.repository import PostGISParcelRepository, build_repository
from sejny_buildability.settings import AppSettings


class FakeCursor:
    """Minimal cursor wrapper with configurable rows."""

    def __init__(self, rows: object) -> None:
        self.rows = rows

    def fetchall(self) -> object:
        return self.rows

    def fetchone(self) -> object:
        return self.rows


class FakeConnection:
    """Context-managed fake connection returning queued results."""

    def __init__(self, responses: list[object]) -> None:
        self.responses = responses
        self.statements: list[object] = []

    def execute(self, statement: object, _parameters: object = None) -> FakeCursor:
        self.statements.append(statement)
        return FakeCursor(self.responses.pop(0))

    def __enter__(self) -> FakeConnection:
        return self

    def __exit__(self, *_args: object) -> None:
        return None


def test_build_repository_returns_postgis_repository() -> None:
    """Repository factory should respect the configured backend kind."""
    repository = build_repository(AppSettings(repository_kind="postgis"))

    assert isinstance(repository, PostGISParcelRepository)


def test_postgis_repository_reads_search_parcel_summary_and_tile(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """PostGIS repository methods should map SQL rows into API models."""
    responses = [
        [("parcel-1", "1/1", "Berzalowce", "plan-1", "normalized", "summary")],
        (
            "parcel-1",
            "1/1",
            "Berzalowce",
            "200905_2",
            "plan-1",
            "Plan 1",
            "MN",
            "Housing",
            "plan_zone",
            "normalized",
            "summary",
            "quote",
            "https://example.invalid/plan.pdf",
            "POLYGON ((23 54, 23.1 54, 23.1 54.1, 23 54.1, 23 54))",
        ),
        ("200905_2", 12810, 12810, 1.0, 42, 12768, 10, 0, "2026-04-22T00:00:00+00:00"),
        (b"tile-bytes",),
    ]
    connection = FakeConnection(responses)
    monkeypatch.setattr("sejny_buildability.api.repository.psycopg.connect", lambda _dsn: connection)
    repository = PostGISParcelRepository(AppSettings(repository_kind="postgis"))

    search_results = repository.search_parcels("1/1", limit=10)
    parcel = repository.get_parcel("parcel-1")
    coverage = repository.get_coverage_summary()
    tile = repository.get_tile(layer="parcels", z=0, x=0, y=0)

    assert search_results[0].parcel_id == "parcel-1"
    assert parcel is not None and parcel.plan_title == "Plan 1"
    assert coverage.source_documents == 10
    assert tile == b"tile-bytes"
    tile_query = str(connection.statements[-1])
    assert "ST_Transform(tile_source.geometry, 3857)" in tile_query
    assert "Identifier('tile_source', 'parcel_id')" in tile_query
    assert "Identifier('tile_source', 'coverage_status')" in tile_query
    assert "*, bounds" not in tile_query


def test_postgis_repository_rejects_unknown_tile_layer() -> None:
    """Tile rendering should fail fast for unsupported layer names."""
    repository = PostGISParcelRepository(AppSettings(repository_kind="postgis"))

    with pytest.raises(ValueError, match="Unsupported tile layer"):
        repository.get_tile(layer="roads", z=0, x=0, y=0)
