"""Tests for gold-layer buildability helpers.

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

import pytest
from pyspark.sql import SparkSession
from pyspark.sql import functions as sf

from sejny_buildability.settings import AppSettings
from sejny_buildability.spark.gold import buildability
from sejny_buildability.spark.gold.buildability import (
    LEGACY_PLAN_CITATION_EXCERPT,
    LEGACY_PLAN_ID,
    build_coverage_metrics,
    build_parcel_profiles,
    build_profile_summary,
    export_api_cache,
    legacy_plan_source_url,
)


def test_build_profile_summary_covers_legacy_and_normalized_messages() -> None:
    """User-facing summaries should distinguish normalized and legacy coverage."""
    assert "domyślnego profilu MPZP" in build_profile_summary("Plan", None, "legacy_default")
    assert "przecina strefę „MN”" in build_profile_summary("Plan", "MN", "normalized")


def test_build_parcel_profiles_creates_best_match_and_legacy_fallback(
    local_spark: SparkSession,
    tmp_path: Path,
) -> None:
    """Profiles should prefer the top match and fall back to the legacy plan when unmatched."""
    parcels_df = local_spark.createDataFrame(
        [
            ("parcel-1", "1/1", "Berzalowce", "200905_2", "geom-1"),
            ("parcel-2", "2/2", "Berzalowce", "200905_2", "geom-2"),
        ],
        "parcel_id string, parcel_number string, precinct_name string, unit_id string, geometry string",
    )
    matches_df = local_spark.createDataFrame(
        [
            (
                "parcel-1",
                "1/1",
                "Berzalowce",
                "200905_2",
                "geom-1",
                "plan-1",
                "zone-a",
                "MN",
                "Housing",
                "MN",
                "rule",
                0.9,
                "plan_zone",
            ),
            (
                "parcel-1",
                "1/1",
                "Berzalowce",
                "200905_2",
                "geom-1",
                "plan-1",
                "zone-b",
                "U",
                "Service",
                "U",
                "rule",
                0.1,
                "plan_zone",
            ),
        ],
        (
            "parcel_id string, parcel_number string, precinct_name string, unit_id string, geometry string, "
            "plan_id string, zone_id string, zone_symbol string, zone_name string, land_use string, "
            "rule_summary string, zone_share double, match_strategy string"
        ),
    )
    plan_acts_df = local_spark.createDataFrame(
        [
            (
                "plan-1",
                "plan-1",
                "Plan 1",
                "Rada Gminy Sejny",
                "active",
                "https://example.invalid/plan-1.pdf",
                None,
            )
        ],
        (
            "plan_id string, source_document_id string, title string, authority string, "
            "plan_status string, source_url string, notes string"
        ),
    )

    ranked_matches_df, profiles_df = build_parcel_profiles(parcels_df, matches_df, plan_acts_df)
    coverage_df = build_coverage_metrics(
        profiles_df,
        AppSettings(data_root=tmp_path / "lakehouse", api_cache_root=tmp_path / "api-cache"),
    )

    ranked_rows = ranked_matches_df.collect()
    profile_rows = {row["parcel_id"]: row.asDict() for row in profiles_df.collect()}
    coverage_row = coverage_df.collect()[0].asDict()

    assert len(ranked_rows) == 2
    assert profile_rows["parcel-1"]["zone_symbol"] == "MN"
    assert profile_rows["parcel-2"]["plan_id"] == LEGACY_PLAN_ID
    assert profile_rows["parcel-2"]["citation_excerpt"] == LEGACY_PLAN_CITATION_EXCERPT
    assert profile_rows["parcel-2"]["citation_url"] == legacy_plan_source_url()
    assert profile_rows["parcel-2"]["citation_url"].endswith(".pdf?action_type=3")
    assert coverage_row["total_parcels"] == 2
    assert coverage_row["source_documents"] >= 1


def test_export_api_cache_writes_json_outputs(local_spark: SparkSession, tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """API cache export should materialize JSON records for profiles, matches, and coverage."""
    original_expr = buildability.sf.expr
    settings = AppSettings(data_root=tmp_path / "lakehouse", api_cache_root=tmp_path / "api-cache")

    monkeypatch.setattr(
        buildability.sf,
        "expr",
        lambda expression: sf.col("geometry") if expression == "ST_AsText(geometry)" else original_expr(expression),
    )
    profiles_df = local_spark.createDataFrame(
        [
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
                1.0,
                "quote",
                "https://example.invalid/plan-1.pdf",
                "POLYGON ((23 54, 23.1 54, 23.1 54.1, 23 54.1, 23 54))",
            )
        ],
        (
            "parcel_id string, parcel_number string, precinct_name string, unit_id string, plan_id string, "
            "plan_title string, zone_symbol string, zone_name string, match_strategy string, "
            "coverage_status string, summary string, zone_share double, citation_excerpt string, "
            "citation_url string, geometry string"
        ),
    )
    matches_df = local_spark.createDataFrame(
        [
            (
                "parcel-1",
                "plan-1",
                "zone-a",
                "MN",
                "Housing",
                "Housing",
                "rule",
                1.0,
                "POLYGON ((23 54, 23.1 54, 23.1 54.1, 23 54.1, 23 54))",
            )
        ],
        (
            "parcel_id string, plan_id string, zone_id string, zone_symbol string, zone_name string, "
            "land_use string, rule_summary string, zone_share double, geometry string"
        ),
    )
    coverage_df = local_spark.createDataFrame(
        [("200905_2", 1, 1, 1.0, 1, 0, 10, 0, "2026-04-22T00:00:00+00:00")],
        (
            "unit_id string, total_parcels long, profiled_parcels long, profiled_ratio double, "
            "matched_zone_profiles long, legacy_default_profiles long, source_documents long, "
            "public_wz_documents long, generated_at string"
        ),
    )

    export_api_cache(profiles_df, matches_df, coverage_df, settings)

    assert any((settings.api_cache_root / "parcel_build_profiles").glob("*.json"))
    assert any((settings.api_cache_root / "parcel_zone_matches").glob("*.json"))
    assert any((settings.api_cache_root / "coverage_summary").glob("*.json"))


def test_gold_job_fails_fast_when_silver_outputs_are_missing(local_spark: SparkSession, tmp_path: Path) -> None:
    """Gold buildability should not run without required silver datasets."""
    settings = AppSettings(data_root=tmp_path / "lakehouse", api_cache_root=tmp_path / "api-cache")

    with pytest.raises(ValueError, match="Silver parcels dataset is missing"):
        buildability.run_gold_buildability_job(local_spark, settings)
