"""Gold layer buildability profiles and API cache exports.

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
from datetime import datetime, timezone
from pathlib import Path

from pyspark.sql import Column, DataFrame, SparkSession, Window
from pyspark.sql import functions as sf

from sejny_buildability.settings import AppSettings, get_settings
from sejny_buildability.spark.bronze.source_documents import default_source_documents
from sejny_buildability.spark.session import build_sedona_session

LEGACY_PLAN_ID = "mpzp-gmina-sejny-2003-base"
LEGACY_PLAN_TITLE = "Miejscowy plan zagospodarowania przestrzennego Gminy Sejny (2003 legacy baseline)"
LEGACY_PLAN_CITATION_EXCERPT = "Akt bazowy obowiązuje do czasu szczegółowego odtworzenia geometrii planu."


def legacy_plan_source_url() -> str:
    """Return the curated source URL used by legacy fallback parcel citations."""
    for document in default_source_documents():
        if document.source_id == LEGACY_PLAN_ID:
            if document.pdf_url is not None:
                return str(document.pdf_url)
            if document.landing_page_url is not None:
                return str(document.landing_page_url)
            break
    raise ValueError(f"Default source registry is missing a URL for {LEGACY_PLAN_ID}.")


def parquet_dataset_exists(path: Path) -> bool:
    """Return whether a Parquet or GeoParquet dataset directory has data files."""
    if not path.exists():
        return False
    return any(candidate.is_file() and candidate.suffix in {".parquet"} for candidate in path.rglob("*"))


def build_profile_summary(plan_title: str, zone_symbol: str | None, coverage_status: str) -> str:
    """Build a user-facing summary for a parcel profile."""
    if coverage_status == "legacy_default":
        return (
            "Działka korzysta obecnie z domyślnego profilu MPZP dla gminy. "
            "Konkretna geometria strefy nadal wymaga ręcznego odtworzenia."
        )
    if zone_symbol:
        return f"Działka jest objęta planem „{plan_title}” i przecina strefę „{zone_symbol}”."
    return f"Działka jest objęta planem „{plan_title}”."


def build_profile_summary_column(plan_title: Column, zone_symbol: Column, coverage_status: Column) -> Column:
    """Build the profile summary as a native Spark expression to avoid Python UDF workers."""
    return (
        sf.when(
            coverage_status == "legacy_default",
            sf.lit(
                "Działka korzysta obecnie z domyślnego profilu MPZP dla gminy. "
                "Konkretna geometria strefy nadal wymaga ręcznego odtworzenia."
            ),
        )
        .when(
            zone_symbol.isNotNull() & (zone_symbol != ""),
            sf.concat(
                sf.lit("Działka jest objęta planem „"),
                plan_title,
                sf.lit("” i przecina strefę „"),
                zone_symbol,
                sf.lit("”."),
            ),
        )
        .otherwise(
            sf.concat(
                sf.lit("Działka jest objęta planem „"),
                plan_title,
                sf.lit("”."),
            )
        )
    )


def build_parcel_zone_matches(parcels_df: DataFrame, plan_zones_df: DataFrame) -> DataFrame:
    """Compute parcel to zone intersections in Sedona."""
    matches = parcels_df.alias("parcels").join(
        plan_zones_df.alias("zones"),
        sf.expr("ST_Intersects(parcels.geometry, zones.geometry)"),
        how="inner",
    )
    matches = (
        matches.withColumn(
            "intersection_geometry",
            sf.expr("ST_Intersection(parcels.geometry, zones.geometry)"),
        )
        .withColumn("intersection_area", sf.expr("ST_Area(intersection_geometry)"))
        .withColumn("parcel_area", sf.expr("ST_Area(parcels.geometry)"))
        .withColumn(
            "zone_share",
            sf.when(sf.col("parcel_area") > 0, sf.col("intersection_area") / sf.col("parcel_area")).otherwise(
                sf.lit(0.0)
            ),
        )
        .withColumn("match_strategy", sf.lit("plan_zone"))
    )
    return matches.select(
        sf.col("parcels.parcel_id"),
        sf.col("parcels.parcel_number"),
        sf.col("parcels.precinct_name"),
        sf.col("parcels.unit_id"),
        sf.col("parcels.geometry"),
        sf.col("zones.plan_id"),
        sf.col("zones.zone_id"),
        sf.col("zones.zone_symbol"),
        sf.col("zones.zone_name"),
        sf.col("zones.land_use"),
        sf.col("zones.rule_summary"),
        sf.col("zone_share"),
        sf.col("match_strategy"),
    )


def build_parcel_profiles(
    parcels_df: DataFrame,
    matches_df: DataFrame,
    plan_acts_df: DataFrame,
) -> tuple[DataFrame, DataFrame]:
    """Build parcel profiles with explicit legacy fallback coverage."""
    ranked_matches = matches_df.withColumn(
        "zone_rank",
        sf.row_number().over(Window.partitionBy("parcel_id").orderBy(sf.col("zone_share").desc())),
    )
    best_matches = ranked_matches.filter(sf.col("zone_rank") == 1).join(
        plan_acts_df.select(
            "plan_id",
            sf.col("title").alias("resolved_plan_title"),
            sf.col("source_url").alias("resolved_source_url"),
        ),
        on="plan_id",
        how="left",
    )
    matched_profiles = (
        best_matches.withColumn("coverage_status", sf.lit("normalized"))
        .withColumn("plan_title", sf.coalesce(sf.col("resolved_plan_title"), sf.col("plan_id")))
        .withColumn(
            "summary",
            build_profile_summary_column(
                sf.col("plan_title"),
                sf.col("zone_symbol"),
                sf.col("coverage_status"),
            ),
        )
        .withColumn("citation_excerpt", sf.coalesce(sf.col("rule_summary"), sf.col("land_use")))
        .withColumn("citation_url", sf.col("resolved_source_url"))
        .drop("resolved_plan_title", "resolved_source_url", "zone_rank")
    )

    unmatched_parcels = parcels_df.join(best_matches.select("parcel_id"), on="parcel_id", how="left_anti")
    legacy_profiles = (
        unmatched_parcels.withColumn("plan_id", sf.lit(LEGACY_PLAN_ID))
        .withColumn("plan_title", sf.lit(LEGACY_PLAN_TITLE))
        .withColumn("zone_id", sf.lit(None).cast("string"))
        .withColumn("zone_symbol", sf.lit(None).cast("string"))
        .withColumn("zone_name", sf.lit(None).cast("string"))
        .withColumn("land_use", sf.lit(None).cast("string"))
        .withColumn("rule_summary", sf.lit(None).cast("string"))
        .withColumn("zone_share", sf.lit(None).cast("double"))
        .withColumn("match_strategy", sf.lit("legacy_default"))
        .withColumn("coverage_status", sf.lit("legacy_default"))
        .withColumn(
            "summary",
            build_profile_summary_column(
                sf.col("plan_title"),
                sf.col("zone_symbol"),
                sf.col("coverage_status"),
            ),
        )
        .withColumn(
            "citation_excerpt",
            sf.lit(LEGACY_PLAN_CITATION_EXCERPT),
        )
        .withColumn("citation_url", sf.lit(legacy_plan_source_url()))
    )

    profiles = matched_profiles.unionByName(legacy_profiles.select(matched_profiles.columns))
    return ranked_matches, profiles


def build_coverage_metrics(profiles_df: DataFrame, settings: AppSettings) -> DataFrame:
    """Build top-level coverage metrics."""
    total_profiles = profiles_df.count()
    matched_profiles = profiles_df.filter(sf.col("coverage_status") == "normalized").count()
    legacy_profiles = profiles_df.filter(sf.col("coverage_status") == "legacy_default").count()
    generated_at = datetime.now(timezone.utc).isoformat()
    source_documents = len(default_source_documents())
    rows = [
        (
            settings.default_unit_id,
            total_profiles,
            total_profiles,
            1.0 if total_profiles else 0.0,
            matched_profiles,
            legacy_profiles,
            source_documents,
            0,
            generated_at,
        )
    ]
    return profiles_df.sparkSession.createDataFrame(
        rows,
        schema=(
            "unit_id string, total_parcels long, profiled_parcels long, profiled_ratio double, "
            "matched_zone_profiles long, legacy_default_profiles long, source_documents long, "
            "public_wz_documents long, generated_at string"
        ),
    )


def export_api_cache(
    profiles_df: DataFrame,
    matches_df: DataFrame,
    coverage_df: DataFrame,
    settings: AppSettings,
) -> None:
    """Write JSON caches for the filesystem repository and publisher."""
    settings.api_cache_root.mkdir(parents=True, exist_ok=True)

    (
        profiles_df.withColumn("geometry_wkt", sf.expr("ST_AsText(geometry)"))
        .drop("geometry")
        .write.mode("overwrite")
        .json(str(settings.api_cache_root / "parcel_build_profiles"))
    )
    (
        matches_df.withColumn("geometry_wkt", sf.expr("ST_AsText(geometry)"))
        .drop("geometry", "intersection_geometry", "intersection_area", "parcel_area", "zone_rank")
        .write.mode("overwrite")
        .json(str(settings.api_cache_root / "parcel_zone_matches"))
    )
    coverage_df.write.mode("overwrite").json(str(settings.api_cache_root / "coverage_summary"))


def run_gold_buildability_job(spark: SparkSession, settings: AppSettings) -> tuple[DataFrame, DataFrame, DataFrame]:
    """Build gold outputs from silver parcel and zone data."""
    if not parquet_dataset_exists(settings.silver_parcels_path):
        raise ValueError("Silver parcels dataset is missing. Run `make silver` before `make gold`.")
    if not parquet_dataset_exists(settings.silver_plan_acts_path):
        raise ValueError("Silver plan acts dataset is missing. Run `make silver` before `make gold`.")
    if not parquet_dataset_exists(settings.silver_plan_zones_path):
        raise ValueError("Silver plan zones dataset is missing. Run `make silver` before `make gold`.")

    parcels_df = spark.read.format("geoparquet").load(str(settings.silver_parcels_path))
    plan_zones_df = spark.read.format("geoparquet").load(str(settings.silver_plan_zones_path))
    plan_acts_df = spark.read.parquet(str(settings.silver_plan_acts_path))

    matches_df = build_parcel_zone_matches(parcels_df, plan_zones_df)
    ranked_matches_df, profiles_df = build_parcel_profiles(parcels_df, matches_df, plan_acts_df)
    coverage_df = build_coverage_metrics(profiles_df, settings)

    profiles_df.write.mode("overwrite").format("geoparquet").save(str(settings.gold_profiles_path))
    ranked_matches_df.write.mode("overwrite").format("geoparquet").save(str(settings.gold_matches_path))
    coverage_df.write.mode("overwrite").parquet(str(settings.gold_coverage_path))
    export_api_cache(profiles_df, ranked_matches_df, coverage_df, settings)

    return ranked_matches_df, profiles_df, coverage_df


def main() -> None:
    """CLI entrypoint for gold buildability generation."""
    parser = argparse.ArgumentParser(description="Build gold parcel buildability outputs.")
    parser.parse_args()

    settings = get_settings()
    spark = build_sedona_session(settings, app_name="sejny-buildability-gold")
    try:
        run_gold_buildability_job(spark, settings)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
