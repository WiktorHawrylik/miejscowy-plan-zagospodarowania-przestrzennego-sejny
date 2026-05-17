"""Tests for silver-layer job orchestration helpers.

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

import sys
from pathlib import Path

import pytest

from sejny_buildability.settings import AppSettings
from sejny_buildability.spark.silver import transformations
from sejny_buildability.spark.silver.transformations import (
    path_contains_bronze_json,
    run_silver_parcels_job,
    run_silver_plan_acts_job,
    run_silver_plan_zones_job,
    run_silver_rule_citations_job,
    run_silver_wz_decisions_job,
)


class FakeWriter:
    """Minimal chainable DataFrameWriter fake."""

    def __init__(self) -> None:
        self.mode_calls: list[str] = []
        self.format_calls: list[str] = []
        self.saved_paths: list[str] = []

    def mode(self, mode_name: str) -> FakeWriter:
        self.mode_calls.append(mode_name)
        return self

    def format(self, format_name: str) -> FakeWriter:
        self.format_calls.append(format_name)
        return self

    def save(self, path: str) -> None:
        self.saved_paths.append(path)

    def parquet(self, path: str) -> None:
        self.saved_paths.append(path)


class FakeDataFrame:
    """Small fake DataFrame that supports the operations used by silver jobs."""

    def __init__(self) -> None:
        self.write = FakeWriter()
        self.selected_columns: tuple[object, ...] | None = None

    def withColumn(self, *_args: object, **_kwargs: object) -> FakeDataFrame:
        return self

    def select(self, *columns: object) -> FakeDataFrame:
        self.selected_columns = columns
        return self

    def join(self, *_args: object, **_kwargs: object) -> FakeDataFrame:
        return self


class FakeReader:
    """Fake DataFrameReader for json/parquet/geoparquet paths."""

    def __init__(self, dataframe: FakeDataFrame) -> None:
        self.dataframe = dataframe
        self.last_path: str | None = None

    def json(self, path: str) -> FakeDataFrame:
        self.last_path = path
        return self.dataframe

    def parquet(self, path: str) -> FakeDataFrame:
        self.last_path = path
        return self.dataframe

    def format(self, _format_name: str) -> FakeReader:
        return self

    def load(self, path: str) -> FakeDataFrame:
        self.last_path = path
        return self.dataframe


class FakeSpark:
    """Fake Spark session with just enough surface for silver jobs."""

    def __init__(self) -> None:
        self.dataframe = FakeDataFrame()
        self.read = FakeReader(self.dataframe)
        self.stopped = False
        self.created_schemas: list[object] = []

    def createDataFrame(self, _rows: object, schema: object | None = None) -> FakeDataFrame:
        self.created_schemas.append(schema)
        return self.dataframe

    def stop(self) -> None:
        self.stopped = True


class FakeExpression:
    """Placeholder Spark expression supporting alias chaining."""

    def cast(self, _type_name: str) -> FakeExpression:
        return self

    def alias(self, _name: str) -> FakeExpression:
        return self


class FakeWhenExpression(FakeExpression):
    """Placeholder object returned by fake `when` expressions."""

    def otherwise(self, _value: object) -> FakeExpression:
        return self


class FakeSparkFunctions:
    """Subset of `pyspark.sql.functions` used by silver tests."""

    def expr(self, _value: str) -> FakeExpression:
        return FakeExpression()

    def col(self, _value: str) -> FakeExpression:
        return FakeExpression()

    def when(self, _condition: object, _value: object) -> FakeWhenExpression:
        return FakeWhenExpression()

    def lit(self, _value: object) -> FakeExpression:
        return FakeExpression()

    def coalesce(self, *_values: object) -> FakeExpression:
        return FakeExpression()

    def concat_ws(self, _separator: str, *_values: object) -> FakeExpression:
        return FakeExpression()

    def concat(self, *_values: object) -> FakeExpression:
        return FakeExpression()


def test_silver_jobs_write_expected_targets(monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """Silver jobs should target the configured storage paths."""
    spark = FakeSpark()
    settings = AppSettings(data_root=tmp_path / "lakehouse")
    monkeypatch.setattr(transformations, "sf", FakeSparkFunctions())
    settings.bronze_parcels_path.parent.mkdir(parents=True, exist_ok=True)
    settings.bronze_parcels_path.write_text("{}\n", encoding="utf-8")
    settings.bronze_source_registry_path.parent.mkdir(parents=True, exist_ok=True)
    settings.bronze_source_registry_path.write_text("{}\n", encoding="utf-8")

    run_silver_parcels_job(spark, settings)
    run_silver_plan_zones_job(spark, settings)
    run_silver_plan_acts_job(spark, settings)
    run_silver_rule_citations_job(spark, settings)
    run_silver_wz_decisions_job(spark, settings)

    assert str(settings.silver_parcels_path) in spark.dataframe.write.saved_paths
    assert str(settings.silver_plan_zones_path) in spark.dataframe.write.saved_paths
    assert str(settings.silver_plan_acts_path) in spark.dataframe.write.saved_paths
    assert str(settings.silver_rule_citations_path) in spark.dataframe.write.saved_paths
    assert str(settings.silver_wz_decisions_path) in spark.dataframe.write.saved_paths


def test_plan_zone_job_writes_empty_dataset_when_bronze_dir_is_missing(  # type: ignore[no-untyped-def]
    monkeypatch,
    tmp_path: Path,
    caplog,
) -> None:
    """Missing bronze plan zone extracts should yield an empty silver dataset instead of crashing."""
    spark = FakeSpark()
    settings = AppSettings(data_root=tmp_path / "lakehouse")
    monkeypatch.setattr(transformations, "sf", FakeSparkFunctions())

    result = run_silver_plan_zones_job(spark, settings)

    assert result is spark.dataframe
    assert spark.read.last_path is None
    assert spark.created_schemas[-1] == transformations.PLAN_ZONE_BRONZE_SCHEMA
    assert str(settings.silver_plan_zones_path) in spark.dataframe.write.saved_paths
    assert "Bronze plan zones are missing" in caplog.text


def test_parcel_job_fails_when_bronze_parcels_are_missing(tmp_path: Path) -> None:
    """Parcel normalization should fail fast when the bronze snapshot is missing."""
    spark = FakeSpark()
    settings = AppSettings(data_root=tmp_path / "lakehouse")

    with pytest.raises(ValueError, match="Bronze parcel snapshot is missing or empty"):
        run_silver_parcels_job(spark, settings)


def test_plan_acts_job_fails_when_registry_is_missing(tmp_path: Path) -> None:
    """Plan-act normalization should fail fast when the bronze registry is missing."""
    spark = FakeSpark()
    settings = AppSettings(data_root=tmp_path / "lakehouse")

    with pytest.raises(ValueError, match="Bronze source registry is missing or empty"):
        run_silver_plan_acts_job(spark, settings)


def test_path_contains_bronze_json_ignores_empty_files(tmp_path: Path) -> None:
    """Empty JSONL placeholders should not be treated as valid bronze inputs."""
    bronze_dir = tmp_path / "plan_zones"
    bronze_dir.mkdir()
    (bronze_dir / "empty.jsonl").write_text("", encoding="utf-8")

    assert path_contains_bronze_json(bronze_dir) is False

    (bronze_dir / "filled.jsonl").write_text("{}\n", encoding="utf-8")

    assert path_contains_bronze_json(bronze_dir) is True


def test_main_runs_all_silver_jobs_and_stops_spark(monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """The CLI should build all silver datasets and always stop Spark."""
    spark = FakeSpark()
    settings = AppSettings(data_root=tmp_path / "lakehouse")
    calls: list[str] = []

    monkeypatch.setattr(sys, "argv", ["sejny-buildability-silver"])
    monkeypatch.setattr(transformations, "get_settings", lambda: settings)
    monkeypatch.setattr(transformations, "build_sedona_session", lambda _settings, app_name: spark)
    monkeypatch.setattr(
        transformations,
        "run_silver_parcels_job",
        lambda _spark, _settings: calls.append("parcels") or spark.dataframe,
    )
    monkeypatch.setattr(
        transformations,
        "run_silver_plan_acts_job",
        lambda _spark, _settings: calls.append("plan-acts") or spark.dataframe,
    )
    monkeypatch.setattr(
        transformations,
        "run_silver_plan_zones_job",
        lambda _spark, _settings: calls.append("plan-zones") or spark.dataframe,
    )
    monkeypatch.setattr(
        transformations,
        "run_silver_rule_citations_job",
        lambda _spark, _settings: calls.append("rule-citations") or spark.dataframe,
    )
    monkeypatch.setattr(
        transformations,
        "run_silver_wz_decisions_job",
        lambda _spark, _settings: calls.append("wz-decisions") or spark.dataframe,
    )

    transformations.main()

    assert calls == ["parcels", "plan-acts", "plan-zones", "rule-citations", "wz-decisions"]
    assert spark.stopped is True
