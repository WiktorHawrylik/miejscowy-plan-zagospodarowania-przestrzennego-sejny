"""Application settings and runtime paths.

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

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_API_HOST = "0.0.0.0"  # noqa: S104 - local development API should be reachable from Docker/frontend tooling.


class SparkRuntimeSettings(BaseModel):
    """Spark and Sedona settings used by local jobs."""

    spark_master: str = "local[*]"
    spark_version: str = "3.5"
    sedona_version: str = "1.8.1"
    scala_binary_version: str = "2.12"
    java_version: str = "11"
    geotools_wrapper_version: str = "1.8.1-33.1"
    app_name: str = "sejny-buildability"
    jars_repository: str = "https://artifacts.unidata.ucar.edu/repository/unidata-all"
    extra_packages: tuple[str, ...] = ()

    @property
    def sedona_package(self) -> str:
        """Return the Maven coordinate for the Sedona shaded jar."""
        return (
            "org.apache.sedona:"
            f"sedona-spark-shaded-{self.spark_version}_{self.scala_binary_version}:{self.sedona_version}"
        )

    @property
    def geotools_package(self) -> str:
        """Return the Maven coordinate for the GeoTools wrapper."""
        return f"org.datasyslab:geotools-wrapper:{self.geotools_wrapper_version}"

    @property
    def jar_packages(self) -> str:
        """Return a comma-delimited package string for Spark."""
        ordered_packages = [self.sedona_package, self.geotools_package, *self.extra_packages]
        return ",".join(ordered_packages)


class AppSettings(BaseSettings):
    """Repository paths, API settings, and local runtime defaults."""

    model_config = SettingsConfigDict(
        env_prefix="SEJNY_",
        env_file=".env",
        env_nested_delimiter="__",
        extra="ignore",
    )

    project_name: str = "Sejny Buildability Atlas"
    default_unit_id: str = "200905_2"
    data_root: Path = Path("data/lakehouse")
    api_cache_root: Path = Path("data/api-cache")
    repository_kind: Literal["filesystem", "postgis"] = "filesystem"
    postgis_dsn: str = "postgresql://postgres:postgres@localhost:15432/sejny_buildability"
    frontend_origin: str = "http://localhost:5173"
    api_host: str = DEFAULT_API_HOST
    api_port: int = 8000
    spark: SparkRuntimeSettings = Field(default_factory=SparkRuntimeSettings)

    @property
    def bronze_root(self) -> Path:
        """Return the bronze layer root."""
        return self.data_root / "bronze"

    @property
    def silver_root(self) -> Path:
        """Return the silver layer root."""
        return self.data_root / "silver"

    @property
    def gold_root(self) -> Path:
        """Return the gold layer root."""
        return self.data_root / "gold"

    @property
    def spark_runtime_root(self) -> Path:
        """Return the local runtime directory used by Spark helpers."""
        return (self.data_root / "_runtime").resolve()

    @property
    def spark_ivy_path(self) -> Path:
        """Return the writable Ivy cache location for Spark package resolution."""
        return self.spark_runtime_root / "ivy"

    @property
    def bronze_source_registry_path(self) -> Path:
        """Return the JSONL registry file path."""
        return self.bronze_root / "source_documents" / "registry.jsonl"

    @property
    def bronze_parcels_path(self) -> Path:
        """Return the bronze parcel snapshot path."""
        return self.bronze_root / "parcels" / "parcels.jsonl"

    @property
    def bronze_plan_zone_path(self) -> Path:
        """Return the bronze plan zone extraction directory."""
        return self.bronze_root / "plan_zones"

    @property
    def silver_parcels_path(self) -> Path:
        """Return the silver parcels GeoParquet path."""
        return self.silver_root / "parcels"

    @property
    def silver_plan_zones_path(self) -> Path:
        """Return the silver plan zones GeoParquet path."""
        return self.silver_root / "plan_zones"

    @property
    def silver_plan_acts_path(self) -> Path:
        """Return the silver plan act metadata path."""
        return self.silver_root / "plan_acts"

    @property
    def silver_rule_citations_path(self) -> Path:
        """Return the silver rule citations path."""
        return self.silver_root / "rule_citations"

    @property
    def silver_wz_decisions_path(self) -> Path:
        """Return the silver public WZ decisions path."""
        return self.silver_root / "wz_decisions"

    @property
    def gold_profiles_path(self) -> Path:
        """Return the gold parcel profile GeoParquet path."""
        return self.gold_root / "parcel_build_profiles"

    @property
    def gold_matches_path(self) -> Path:
        """Return the gold parcel match GeoParquet path."""
        return self.gold_root / "parcel_zone_matches"

    @property
    def gold_coverage_path(self) -> Path:
        """Return the gold coverage metrics Parquet path."""
        return self.gold_root / "coverage_metrics"


@lru_cache(maxsize=1)
def get_settings() -> AppSettings:
    """Return a cached settings instance."""
    return AppSettings()
