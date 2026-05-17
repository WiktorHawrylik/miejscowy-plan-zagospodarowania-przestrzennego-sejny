"""Spark and Sedona session construction.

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
import sys
from pathlib import Path
from typing import cast

from pyspark import SparkContext
from pyspark.sql import SparkSession

from sejny_buildability.settings import AppSettings

try:
    from sedona.spark import SedonaContext
except ImportError:  # pragma: no cover - exercised only in broken envs
    SedonaContext = None


def resolve_python_executable() -> str:
    """Return the Python executable that should be used by Spark workers."""
    return str(Path(sys.executable).resolve())


def prepare_spark_runtime_environment(settings: AppSettings, python_executable: str) -> None:
    """Prepare deterministic local runtime paths before Spark starts."""
    settings.spark_ivy_path.mkdir(parents=True, exist_ok=True)
    os.environ["PYSPARK_PYTHON"] = python_executable
    os.environ["PYSPARK_DRIVER_PYTHON"] = python_executable


def build_sedona_session(
    settings: AppSettings,
    *,
    app_name: str | None = None,
) -> SparkSession:
    """Create a Spark session configured with Sedona for Spark 3.5.

    Args:
        settings: Loaded application settings.
        app_name: Optional override for the Spark application name.

    Returns:
        Configured Spark session with Sedona SQL functions registered.

    Raises:
        RuntimeError: If Sedona is not installed in the current runtime.
    """
    if SedonaContext is None:
        raise RuntimeError(
            "Apache Sedona is required to start Spark jobs. Install project "
            "dependencies with `uv sync --extra dev` using Python 3.10."
        )

    python_executable = resolve_python_executable()
    prepare_spark_runtime_environment(settings, python_executable)

    existing_session = SparkSession.getActiveSession()
    if existing_session is None:
        existing_session = getattr(SparkSession, "_instantiatedSession", None)
    if existing_session is not None:
        configured_packages = existing_session.sparkContext.getConf().get("spark.jars.packages", "")
        required_packages = (settings.spark.sedona_package, settings.spark.geotools_package)
        if not all(package in configured_packages for package in required_packages):
            existing_session.stop()
            SparkSession._instantiatedSession = None
            SparkSession._activeSession = None
            SparkContext._active_spark_context = None

    builder = (
        SedonaContext.builder()
        .master(settings.spark.spark_master)
        .appName(app_name or settings.spark.app_name)
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.jars.packages", settings.spark.jar_packages)
        .config("spark.jars.repositories", settings.spark.jars_repository)
        .config("spark.jars.ivy", str(settings.spark_ivy_path))
        .config("spark.pyspark.python", python_executable)
        .config("spark.pyspark.driver.python", python_executable)
        .config("spark.executorEnv.PYSPARK_PYTHON", python_executable)
        .config("spark.executorEnv.PYSPARK_DRIVER_PYTHON", python_executable)
    )
    session = builder.getOrCreate()
    return cast(SparkSession, SedonaContext.create(session))
