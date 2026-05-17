"""Tests for runtime settings and derived paths.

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

from sejny_buildability.settings import DEFAULT_API_HOST, AppSettings, SparkRuntimeSettings


def test_app_settings_expose_lakehouse_paths(tmp_path: Path) -> None:
    """Derived lakehouse paths should reflect the configured root."""
    settings = AppSettings(data_root=tmp_path / "lakehouse")

    assert settings.bronze_parcels_path == tmp_path / "lakehouse" / "bronze" / "parcels" / "parcels.jsonl"
    assert settings.bronze_plan_zone_path == tmp_path / "lakehouse" / "bronze" / "plan_zones"
    assert settings.silver_plan_acts_path == tmp_path / "lakehouse" / "silver" / "plan_acts"
    assert settings.silver_rule_citations_path == tmp_path / "lakehouse" / "silver" / "rule_citations"
    assert settings.gold_profiles_path == tmp_path / "lakehouse" / "gold" / "parcel_build_profiles"
    assert settings.spark_runtime_root == tmp_path / "lakehouse" / "_runtime"
    assert settings.spark_ivy_path == tmp_path / "lakehouse" / "_runtime" / "ivy"
    assert settings.postgis_dsn == "postgresql://postgres:postgres@localhost:15432/sejny_buildability"
    assert settings.api_host == DEFAULT_API_HOST
    assert settings.api_port == 8000


def test_spark_runtime_settings_build_expected_package_coordinates() -> None:
    """Sedona runtime settings should build Spark package coordinates."""
    runtime = SparkRuntimeSettings()

    assert "sedona-spark-shaded-3.5_2.12:1.8.1" in runtime.jar_packages
    assert "org.datasyslab:geotools-wrapper:1.8.1-33.1" in runtime.jar_packages
