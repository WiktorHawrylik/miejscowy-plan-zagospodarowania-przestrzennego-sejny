"""Tests for PostGIS publish helpers.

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

import json
from pathlib import Path

import pytest
from psycopg import OperationalError

from sejny_buildability.settings import AppSettings
from sejny_buildability.spark.publish import postgis


class FakeCursor:
    """Minimal cursor wrapper for psycopg-style tests."""

    def __init__(self, rows: object = None) -> None:
        self._rows = rows

    def fetchall(self) -> object:
        return self._rows

    def fetchone(self) -> object:
        return self._rows


class FakeConnection:
    """Connection object that records executed statements."""

    def __init__(self) -> None:
        self.executed: list[tuple[object, object]] = []
        self.committed = False

    def execute(self, statement: object, parameters: object = None) -> FakeCursor:
        self.executed.append((statement, parameters))
        return FakeCursor()

    def commit(self) -> None:
        self.committed = True

    def __enter__(self) -> FakeConnection:
        return self

    def __exit__(self, *_args: object) -> None:
        return None


def write_publish_cache(cache_root: Path) -> None:
    """Create minimal publishable API cache fixtures."""
    records = {
        "parcel_build_profiles": {
            "parcel_id": "1",
            "parcel_number": "1",
            "precinct_name": "X",
            "unit_id": "200905_2",
            "plan_id": "plan",
            "plan_title": "Plan",
            "zone_symbol": None,
            "zone_name": None,
            "match_strategy": "plan_zone",
            "coverage_status": "normalized",
            "summary": "ok",
            "citation_excerpt": "x",
            "citation_url": "https://example.invalid",
            "geometry_wkt": "POLYGON ((23 54, 23.1 54, 23.1 54.1, 23 54.1, 23 54))",
        },
        "parcel_zone_matches": {
            "parcel_id": "1",
            "plan_id": "plan",
            "zone_id": "zone",
            "zone_symbol": "MN",
            "zone_name": "Housing",
            "land_use": "Housing",
            "rule_summary": "rule",
            "zone_share": 1.0,
            "geometry_wkt": "POLYGON ((23 54, 23.1 54, 23.1 54.1, 23 54.1, 23 54))",
        },
        "coverage_summary": {
            "unit_id": "200905_2",
            "total_parcels": 1,
            "profiled_parcels": 1,
            "profiled_ratio": 1.0,
            "matched_zone_profiles": 1,
            "legacy_default_profiles": 0,
            "source_documents": 10,
            "public_wz_documents": 0,
            "generated_at": "2026-04-22T00:00:00+00:00",
        },
    }
    for directory, record in records.items():
        part_path = cache_root / directory / "part-00000.json"
        part_path.parent.mkdir(parents=True, exist_ok=True)
        part_path.write_text(json.dumps(record) + "\n", encoding="utf-8")


def test_iter_json_records_reads_part_files(tmp_path: Path) -> None:
    """JSON helpers should read Spark part files line by line."""
    path = tmp_path / "parcel_build_profiles" / "part-00000.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"parcel_id": "1"}) + "\n", encoding="utf-8")

    records = postgis.iter_json_records(path.parent)

    assert records == [{"parcel_id": "1"}]


def test_publish_api_cache_executes_table_setup_and_inserts(monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """Publisher should create tables, truncate them, and insert cached records."""
    cache_root = tmp_path / "api-cache"
    write_publish_cache(cache_root)

    connection = FakeConnection()
    monkeypatch.setattr(postgis.psycopg, "connect", lambda _dsn: connection)

    postgis.publish_api_cache(AppSettings(api_cache_root=cache_root, data_root=tmp_path / "lakehouse"))

    assert connection.committed is True
    assert any("CREATE EXTENSION IF NOT EXISTS postgis" in str(statement) for statement, _ in connection.executed)
    assert any("TRUNCATE TABLE parcel_build_profiles" in str(statement) for statement, _ in connection.executed)


def test_publish_api_cache_restores_spark_omitted_nullable_fields(monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """Publisher should restore nullable fields Spark omits from JSON output."""
    cache_root = tmp_path / "api-cache"
    write_publish_cache(cache_root)
    profile_path = cache_root / "parcel_build_profiles" / "part-00000.json"
    profile_record = json.loads(profile_path.read_text(encoding="utf-8"))
    profile_record.pop("zone_symbol")
    profile_record.pop("zone_name")
    profile_path.write_text(json.dumps(profile_record) + "\n", encoding="utf-8")
    match_path = cache_root / "parcel_zone_matches" / "part-00000.json"
    match_record = json.loads(match_path.read_text(encoding="utf-8"))
    match_record.pop("zone_name")
    match_record.pop("land_use")
    match_record.pop("rule_summary")
    match_path.write_text(json.dumps(match_record) + "\n", encoding="utf-8")
    connection = FakeConnection()
    monkeypatch.setattr(postgis.psycopg, "connect", lambda _dsn: connection)

    postgis.publish_api_cache(AppSettings(api_cache_root=cache_root, data_root=tmp_path / "lakehouse"))

    profile_parameters = connection.executed[2][1]
    match_parameters = connection.executed[3][1]
    assert profile_parameters["zone_symbol"] is None
    assert profile_parameters["zone_name"] is None
    assert match_parameters["zone_name"] is None
    assert match_parameters["land_use"] is None
    assert match_parameters["rule_summary"] is None


def test_publish_api_cache_retries_transient_postgis_startup(monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """Publish should retry short-lived container startup races before failing."""
    cache_root = tmp_path / "api-cache"
    write_publish_cache(cache_root)

    connection = FakeConnection()
    attempts = {"count": 0}

    def fake_connect(_dsn: str) -> FakeConnection:
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise OperationalError("connection refused")
        return connection

    monkeypatch.setattr(postgis.psycopg, "connect", fake_connect)
    monkeypatch.setattr(postgis.time, "sleep", lambda _seconds: None)

    postgis.publish_api_cache(AppSettings(api_cache_root=cache_root, data_root=tmp_path / "lakehouse"))

    assert attempts["count"] == 2
    assert connection.committed is True


def test_publish_api_cache_reports_stale_postgis_volume(monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """Publish should explain how to recover from a reused PostgreSQL volume with mismatched roles."""
    cache_root = tmp_path / "api-cache"
    write_publish_cache(cache_root)

    monkeypatch.setattr(
        postgis.psycopg,
        "connect",
        lambda _dsn: (_ for _ in ()).throw(OperationalError('FATAL:  role "postgres" does not exist')),
    )

    with pytest.raises(
        RuntimeError,
        match=r"shadowing the configured host port.*make compose-reset-postgis",
    ):
        postgis.publish_api_cache(AppSettings(api_cache_root=cache_root, data_root=tmp_path / "lakehouse"))


def test_publish_api_cache_fails_fast_without_gold_outputs(tmp_path: Path) -> None:
    """Publish should stop before touching PostGIS when gold caches are missing."""
    settings = AppSettings(api_cache_root=tmp_path / "api-cache", data_root=tmp_path / "lakehouse")

    with pytest.raises(RuntimeError, match="PostGIS publish inputs are missing"):
        postgis.publish_api_cache(settings)
