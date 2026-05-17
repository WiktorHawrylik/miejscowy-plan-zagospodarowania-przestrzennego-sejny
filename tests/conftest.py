"""Shared pytest fixtures for API cache and settings tests.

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
from pyspark import SparkContext
from pyspark.sql import SparkSession

from sejny_buildability.settings import AppSettings
from sejny_buildability.spark.session import prepare_spark_runtime_environment, resolve_python_executable


def write_json_lines(path: Path, records: list[dict[str, object]]) -> None:
    """Write newline-delimited JSON records."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record))
            handle.write("\n")


@pytest.fixture
def sample_api_cache(tmp_path: Path) -> Path:
    """Create a filesystem API cache layout."""
    cache_root = tmp_path / "api-cache"
    write_json_lines(
        cache_root / "parcel_build_profiles" / "part-00000.json",
        [
            {
                "parcel_id": "200905_2.0001.1/1",
                "parcel_number": "1/1",
                "precinct_name": "Berżałowce",
                "unit_id": "200905_2",
                "plan_id": "mpzp-konstantynowka-2020",
                "plan_title": "MPZP części obrębu geodezyjnego Konstantynówka",
                "zone_symbol": "MN",
                "zone_name": "Zabudowa mieszkaniowa jednorodzinna",
                "match_strategy": "plan_zone",
                "coverage_status": "normalized",
                "summary": "Parcel is covered by plan 'Konstantynówka' and intersects zone 'MN'.",
                "zone_share": 0.91,
                "citation_excerpt": "Teren zabudowy mieszkaniowej jednorodzinnej.",
                "citation_url": "https://example.invalid/konstantynowka.pdf",
                "geometry_wkt": "POLYGON ((23.0 54.0, 23.1 54.0, 23.1 54.1, 23.0 54.1, 23.0 54.0))",
            }
        ],
    )
    write_json_lines(
        cache_root / "parcel_zone_matches" / "part-00000.json",
        [
            {
                "parcel_id": "200905_2.0001.1/1",
                "plan_id": "mpzp-konstantynowka-2020",
                "zone_id": "mpzp-konstantynowka-2020:MN",
                "zone_symbol": "MN",
                "zone_name": "Zabudowa mieszkaniowa jednorodzinna",
                "land_use": "Mieszkaniowa",
                "rule_summary": "Teren zabudowy mieszkaniowej jednorodzinnej.",
                "zone_share": 0.91,
                "geometry_wkt": "POLYGON ((23.0 54.0, 23.1 54.0, 23.1 54.1, 23.0 54.1, 23.0 54.0))",
            }
        ],
    )
    write_json_lines(
        cache_root / "coverage_summary" / "part-00000.json",
        [
            {
                "unit_id": "200905_2",
                "total_parcels": 12810,
                "profiled_parcels": 12810,
                "profiled_ratio": 1.0,
                "matched_zone_profiles": 42,
                "legacy_default_profiles": 12768,
                "source_documents": 10,
                "public_wz_documents": 0,
                "generated_at": "2026-04-22T00:00:00+00:00",
            }
        ],
    )
    return cache_root


@pytest.fixture
def filesystem_settings(tmp_path: Path, sample_api_cache: Path) -> AppSettings:
    """Return app settings backed by temporary filesystem caches."""
    return AppSettings(
        api_cache_root=sample_api_cache,
        data_root=tmp_path / "lakehouse",
        repository_kind="filesystem",
    )


@pytest.fixture
def local_spark(tmp_path: Path) -> SparkSession:
    """Create a lightweight local Spark session for unit tests."""
    settings = AppSettings(data_root=tmp_path / "lakehouse")
    python_executable = resolve_python_executable()
    prepare_spark_runtime_environment(settings, python_executable)
    try:
        spark = (
            SparkSession.builder.master("local[1]")
            .appName("sejny-buildability-unit-tests")
            .config("spark.pyspark.python", python_executable)
            .config("spark.pyspark.driver.python", python_executable)
            .config("spark.executorEnv.PYSPARK_PYTHON", python_executable)
            .config("spark.executorEnv.PYSPARK_DRIVER_PYTHON", python_executable)
            .getOrCreate()
        )
    except Exception as exc:  # pragma: no cover - depends on sandbox socket permissions
        message = str(exc)
        if "JAVA_GATEWAY_EXITED" in message or "Bind failed" in message:
            pytest.skip("Local Spark runtime is unavailable in the current test environment.")
        raise
    try:
        yield spark
    finally:
        spark.stop()
        SparkSession._instantiatedSession = None
        SparkSession._activeSession = None
        SparkContext._active_spark_context = None
