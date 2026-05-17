"""Integration tests for the local Sedona runtime.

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

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from sejny_buildability.settings import AppSettings
from sejny_buildability.spark import session as spark_session


def should_skip_sedona_integration(stderr: str) -> bool:
    """Return whether the Sedona integration test failed due to offline dependency resolution."""
    offline_markers = (
        "Host repo1.maven.org not found",
        "Host repos.spark-packages.org not found",
        "Host artifacts.unidata.ucar.edu not found",
        "UNRESOLVED DEPENDENCIES",
    )
    return any(marker in stderr for marker in offline_markers)


class FakeBuilder:
    """Builder double that records Spark config values."""

    def __init__(self) -> None:
        self.config_values: dict[str, str] = {}

    def master(self, _value: str) -> FakeBuilder:
        return self

    def appName(self, _value: str) -> FakeBuilder:
        return self

    def config(self, key: str, value: str) -> FakeBuilder:
        self.config_values[key] = value
        return self

    def getOrCreate(self) -> object:
        return object()


class FakeSedonaContext:
    """SedonaContext double used for unit testing session configuration."""

    builder_instance = FakeBuilder()
    created_session: object | None = None

    @classmethod
    def builder(cls) -> FakeBuilder:
        cls.builder_instance = FakeBuilder()
        return cls.builder_instance

    @classmethod
    def create(cls, session: object) -> object:
        cls.created_session = session
        return session


def test_resolve_python_executable_returns_canonical_path(monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """Spark helpers should resolve the repository interpreter symlink before passing it to workers."""
    real_python = tmp_path / "python3.10"
    real_python.write_text("", encoding="utf-8")
    symlink_path = tmp_path / "venv-python"
    symlink_path.symlink_to(real_python)

    monkeypatch.setattr(spark_session.sys, "executable", str(symlink_path))

    assert spark_session.resolve_python_executable() == str(real_python.resolve())


def test_build_sedona_session_pins_same_python_for_driver_and_workers(monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """Spark config should force workers to use the same Python minor version as the driver."""
    settings = AppSettings(data_root=tmp_path / "lakehouse")
    fake_python = str(tmp_path / "python-3.10")

    monkeypatch.setattr(spark_session, "SedonaContext", FakeSedonaContext)
    monkeypatch.setattr(spark_session.SparkSession, "getActiveSession", staticmethod(lambda: None))
    monkeypatch.setattr(spark_session, "resolve_python_executable", lambda: fake_python)
    monkeypatch.setattr(spark_session.SparkSession, "_instantiatedSession", None, raising=False)
    monkeypatch.setattr(spark_session.SparkSession, "_activeSession", None, raising=False)

    session = spark_session.build_sedona_session(settings, app_name="unit-test")

    assert session is FakeSedonaContext.created_session
    assert settings.spark_ivy_path.is_dir()
    assert os.environ["PYSPARK_PYTHON"] == fake_python
    assert os.environ["PYSPARK_DRIVER_PYTHON"] == fake_python
    assert FakeSedonaContext.builder_instance.config_values["spark.jars.ivy"] == str(settings.spark_ivy_path)
    assert FakeSedonaContext.builder_instance.config_values["spark.pyspark.python"] == fake_python
    assert FakeSedonaContext.builder_instance.config_values["spark.pyspark.driver.python"] == fake_python
    assert FakeSedonaContext.builder_instance.config_values["spark.executorEnv.PYSPARK_PYTHON"] == fake_python
    assert FakeSedonaContext.builder_instance.config_values["spark.executorEnv.PYSPARK_DRIVER_PYTHON"] == fake_python


@pytest.mark.integration
@pytest.mark.spark
def test_build_sedona_session_registers_spatial_functions(tmp_path: Path) -> None:
    """A clean Python process should expose Sedona SQL functions after session startup."""
    pytest.importorskip("sedona")
    script = textwrap.dedent(
        f"""
        from pathlib import Path

        from sejny_buildability.settings import AppSettings, SparkRuntimeSettings
        from sejny_buildability.spark.session import build_sedona_session

        settings = AppSettings(
            data_root=Path({str(tmp_path / "lakehouse")!r}),
            spark=SparkRuntimeSettings(spark_master="local[1]"),
        )

        spark = build_sedona_session(settings, app_name="sejny-buildability-test")
        try:
            row = spark.sql("SELECT ST_AsText(ST_Point(23.0D, 54.0D)) AS point_wkt").collect()[0]
            print(row["point_wkt"])
        finally:
            spark.stop()
        """
    )

    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )

    if result.returncode != 0 and should_skip_sedona_integration(result.stderr):
        pytest.skip("Sedona integration jars are unavailable in the current offline test environment.")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "POINT" in result.stdout
