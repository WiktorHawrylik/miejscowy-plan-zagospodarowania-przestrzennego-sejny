"""Silver layer Spark transformations for parcels and plan zones.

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

import argparse
import logging
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as sf

from sejny_buildability.settings import AppSettings, get_settings
from sejny_buildability.spark.session import build_sedona_session

LOGGER = logging.getLogger(__name__)
PLAN_ZONE_BRONZE_SCHEMA = (
    "plan_id string, source_document_id string, zone_id string, zone_symbol string, "
    "zone_name string, land_use string, rule_summary string, geometry_wkt string, "
    "srid int, parsing_status string"
)


def path_contains_bronze_json(path: Path) -> bool:
    """Return whether a bronze JSON or JSONL input path currently has files."""
    if path.is_file():
        return path.suffix in {".json", ".jsonl"} and path.stat().st_size > 0
    if not path.exists():
        return False
    return any(
        candidate.is_file() and candidate.suffix in {".json", ".jsonl"} and candidate.stat().st_size > 0
        for candidate in path.rglob("*")
    )


def run_silver_parcels_job(spark: SparkSession, settings: AppSettings) -> DataFrame:
    """Convert bronze parcel JSONL into Sedona GeoParquet."""
    if not path_contains_bronze_json(settings.bronze_parcels_path):
        raise ValueError("Bronze parcel snapshot is missing or empty. Run `make bronze-parcels` before `make silver`.")
    dataframe = spark.read.json(str(settings.bronze_parcels_path))
    dataframe = dataframe.withColumn("geometry", sf.expr("ST_GeomFromWKT(geometry_wkt)"))
    (dataframe.write.mode("overwrite").format("geoparquet").save(str(settings.silver_parcels_path)))
    return dataframe


def run_silver_plan_zones_job(spark: SparkSession, settings: AppSettings) -> DataFrame:
    """Convert bronze plan zone JSONL extracts into Sedona GeoParquet."""
    if path_contains_bronze_json(settings.bronze_plan_zone_path):
        dataframe = spark.read.json(str(settings.bronze_plan_zone_path))
    else:
        LOGGER.warning(
            "Bronze plan zones are missing at %s; writing an empty silver plan_zones dataset. "
            "Re-run `make bronze-documents` after successful GML extraction for full coverage.",
            settings.bronze_plan_zone_path,
        )
        dataframe = spark.createDataFrame([], schema=PLAN_ZONE_BRONZE_SCHEMA)
    dataframe = dataframe.withColumn("geometry", sf.expr("ST_GeomFromWKT(geometry_wkt)"))
    (dataframe.write.mode("overwrite").format("geoparquet").save(str(settings.silver_plan_zones_path)))
    return dataframe


def run_silver_plan_acts_job(spark: SparkSession, settings: AppSettings) -> DataFrame:
    """Normalize the curated source registry into plan act metadata."""
    if not path_contains_bronze_json(settings.bronze_source_registry_path):
        raise ValueError(
            "Bronze source registry is missing or empty. Run `make bronze-documents` before `make silver`."
        )
    dataframe = spark.read.json(str(settings.bronze_source_registry_path))
    dataframe = dataframe.withColumn("plan_id", sf.col("source_id"))
    dataframe = dataframe.withColumn("source_document_id", sf.col("source_id"))
    dataframe = dataframe.withColumn(
        "plan_status",
        sf.when(sf.col("source_state") == "ready", sf.lit("active")).otherwise(sf.lit("pending")),
    )
    dataframe = dataframe.withColumn("source_url", sf.coalesce(sf.col("pdf_url"), sf.col("landing_page_url")))
    dataframe = dataframe.select(
        "plan_id",
        "source_document_id",
        "title",
        "authority",
        "adopted_on",
        "plan_status",
        "source_url",
        "notes",
    )
    dataframe.write.mode("overwrite").parquet(str(settings.silver_plan_acts_path))
    return dataframe


def run_silver_rule_citations_job(spark: SparkSession, settings: AppSettings) -> DataFrame:
    """Build parcel-facing rule citations from normalized plan zones."""
    plan_zones_df = spark.read.format("geoparquet").load(str(settings.silver_plan_zones_path))
    plan_acts_df = spark.read.parquet(str(settings.silver_plan_acts_path)).select(
        "plan_id",
        sf.col("source_url").alias("source_url"),
    )
    dataframe = plan_zones_df.join(plan_acts_df, on="plan_id", how="left")
    dataframe = dataframe.select(
        sf.concat_ws(":", sf.col("zone_id"), sf.lit("summary")).alias("citation_id"),
        "source_document_id",
        "plan_id",
        "zone_id",
        sf.coalesce(
            sf.col("rule_summary"),
            sf.col("land_use"),
            sf.concat(sf.lit("Strefa "), sf.col("zone_symbol")),
        ).alias("excerpt"),
        "source_url",
        sf.lit(None).cast("string").alias("page_hint"),
    )
    dataframe.write.mode("overwrite").parquet(str(settings.silver_rule_citations_path))
    return dataframe


def run_silver_wz_decisions_job(spark: SparkSession, settings: AppSettings) -> DataFrame:
    """Create an empty WZ table until public document ingestion is implemented."""
    schema = (
        "wz_id string, title string, parcel_ids array<string>, source_document_id string, "
        "source_url string, publication_date string, summary string"
    )
    dataframe = spark.createDataFrame([], schema=schema)
    dataframe.write.mode("overwrite").parquet(str(settings.silver_wz_decisions_path))
    return dataframe


def main() -> None:
    """CLI entrypoint for silver Spark transformations."""
    parser = argparse.ArgumentParser(description="Run silver layer Spark transformations.")
    parser.add_argument(
        "--dataset",
        choices=["parcels", "plan-acts", "plan-zones", "rule-citations", "wz-decisions", "all"],
        default="all",
        help="Silver dataset to build.",
    )
    args = parser.parse_args()

    settings = get_settings()
    spark = build_sedona_session(settings, app_name="sejny-buildability-silver")
    try:
        if args.dataset in {"parcels", "all"}:
            run_silver_parcels_job(spark, settings)
        if args.dataset in {"plan-acts", "all"}:
            run_silver_plan_acts_job(spark, settings)
        if args.dataset in {"plan-zones", "all"}:
            run_silver_plan_zones_job(spark, settings)
        if args.dataset in {"rule-citations", "all"}:
            run_silver_rule_citations_job(spark, settings)
        if args.dataset in {"wz-decisions", "all"}:
            run_silver_wz_decisions_job(spark, settings)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
