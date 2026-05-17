"""Repository implementations used by the FastAPI service.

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
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

import psycopg
from psycopg import sql

from sejny_buildability.models import CoverageSummary, ParcelBuildProfile, ParcelSearchResult, PlanAct, RuleCitation
from sejny_buildability.settings import AppSettings
from sejny_buildability.spark.bronze.source_documents import default_source_documents

TILE_LAYER_CONFIG: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "parcels": (
        "parcel_build_profiles",
        "parcels",
        (
            "parcel_id",
            "parcel_number",
            "precinct_name",
            "plan_id",
            "zone_symbol",
            "coverage_status",
            "summary",
        ),
    ),
    "zones": (
        "parcel_zone_matches",
        "zones",
        (
            "parcel_id",
            "plan_id",
            "zone_id",
            "zone_symbol",
            "zone_name",
            "land_use",
            "zone_share",
        ),
    ),
}


class ParcelRepository(Protocol):
    """Persistence contract consumed by the FastAPI routes."""

    def search_parcels(self, query: str, *, limit: int) -> list[ParcelSearchResult]:
        """Return parcel matches for a user search string."""

    def get_parcel(self, parcel_id: str) -> ParcelBuildProfile | None:
        """Return a parcel build profile by parcel id."""

    def get_plan(self, plan_id: str) -> PlanAct | None:
        """Return a plan metadata record by plan id."""

    def get_coverage_summary(self) -> CoverageSummary:
        """Return API coverage metrics."""

    def get_tile(self, *, layer: str, z: int, x: int, y: int) -> bytes:
        """Return an MVT tile for parcels or zones."""


def directory_has_json_records(directory: Path) -> bool:
    """Return whether a Spark JSON export directory contains at least one record."""
    for path in sorted(directory.glob("*.json")):
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    return True
    return False


def ensure_filesystem_api_cache_ready(settings: AppSettings) -> None:
    """Validate that Tier 1 filesystem API caches were produced by the gold job."""
    required_directories = {
        settings.api_cache_root / "parcel_build_profiles": "Run `make gold` to export parcel build profiles.",
        settings.api_cache_root / "coverage_summary": "Run `make gold` to export coverage metrics.",
    }
    missing_paths = [path for path in required_directories if not directory_has_json_records(path)]
    if not missing_paths:
        return
    missing_labels = ", ".join(path.name for path in missing_paths)
    remediation = " ".join(required_directories[path] for path in missing_paths)
    raise RuntimeError(
        f"Filesystem API cache is not ready. Missing required JSON records in {missing_labels}. {remediation}"
    )


class FileSystemParcelRepository:
    """Read API cache files created by the gold Spark layer."""

    def __init__(self, settings: AppSettings) -> None:
        """Store filesystem-backed runtime settings."""
        self._settings = settings

    def search_parcels(self, query: str, *, limit: int) -> list[ParcelSearchResult]:
        """Search local JSON caches for parcel records."""
        query_lower = query.lower()
        results: list[ParcelSearchResult] = []
        for record in self._load_json_records(self._settings.api_cache_root / "parcel_build_profiles"):
            haystack = " ".join(
                [
                    str(record.get("parcel_id", "")),
                    str(record.get("parcel_number", "")),
                    str(record.get("precinct_name", "")),
                    str(record.get("plan_id", "")),
                ]
            ).lower()
            if query_lower in haystack:
                results.append(
                    ParcelSearchResult(
                        parcel_id=record["parcel_id"],
                        parcel_number=record["parcel_number"],
                        precinct_name=record["precinct_name"],
                        plan_id=record["plan_id"],
                        coverage_status=record["coverage_status"],
                        summary=record["summary"],
                    )
                )
            if len(results) >= limit:
                break
        return results

    def get_parcel(self, parcel_id: str) -> ParcelBuildProfile | None:
        """Return a parcel from JSON API caches."""
        for record in self._load_json_records(self._settings.api_cache_root / "parcel_build_profiles"):
            if record["parcel_id"] != parcel_id:
                continue
            citations = [
                RuleCitation(
                    citation_id=f"{parcel_id}:summary",
                    source_document_id=record["plan_id"],
                    plan_id=record["plan_id"],
                    excerpt=record.get("citation_excerpt") or record["summary"],
                    source_url=record.get("citation_url"),
                )
            ]
            return ParcelBuildProfile(
                parcel_id=record["parcel_id"],
                parcel_number=record["parcel_number"],
                precinct_name=record["precinct_name"],
                unit_id=record["unit_id"],
                plan_id=record["plan_id"],
                plan_title=record["plan_title"],
                zone_symbol=record.get("zone_symbol"),
                zone_name=record.get("zone_name"),
                match_strategy=record["match_strategy"],
                coverage_status=record["coverage_status"],
                summary=record["summary"],
                zone_share=record.get("zone_share"),
                citations=citations,
                geometry_wkt=record.get("geometry_wkt"),
            ).model_copy(
                update={
                    "wz_decisions": [],
                    "citations": citations,
                    "summary": record["summary"],
                }
            )
        return None

    def get_plan(self, plan_id: str) -> PlanAct | None:
        """Return plan metadata from the curated source registry."""
        for source_document in default_source_documents():
            if source_document.source_id == plan_id:
                return PlanAct(
                    plan_id=source_document.source_id,
                    source_document_id=source_document.source_id,
                    title=source_document.title,
                    authority=source_document.authority,
                    adopted_on=source_document.adopted_on,
                    plan_status="active" if source_document.source_state == "ready" else "pending",
                    source_url=source_document.pdf_url or source_document.landing_page_url,
                    notes=source_document.notes,
                )
        return None

    def get_coverage_summary(self) -> CoverageSummary:
        """Return coverage stats from the JSON cache if present."""
        coverage_records = self._load_json_records(self._settings.api_cache_root / "coverage_summary")
        if coverage_records:
            record = coverage_records[0]
            return CoverageSummary.model_validate(record)
        profile_records = self._load_json_records(self._settings.api_cache_root / "parcel_build_profiles")
        return CoverageSummary(
            unit_id=self._settings.default_unit_id,
            total_parcels=len(profile_records),
            profiled_parcels=len(profile_records),
            profiled_ratio=1.0 if profile_records else 0.0,
            matched_zone_profiles=sum(1 for record in profile_records if record["coverage_status"] == "normalized"),
            legacy_default_profiles=sum(
                1 for record in profile_records if record["coverage_status"] == "legacy_default"
            ),
            source_documents=len(default_source_documents()),
            public_wz_documents=0,
            generated_at=datetime(1970, 1, 1, tzinfo=timezone.utc),
        )

    def get_tile(self, *, layer: str, z: int, x: int, y: int) -> bytes:
        """Filesystem mode does not serve tiles."""
        raise NotImplementedError(
            "Tile serving requires the PostGIS repository. Run the publish job and set SEJNY_REPOSITORY_KIND=postgis."
        )

    def _load_json_records(self, directory: Path) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for path in sorted(directory.glob("*.json")):
            with path.open("r", encoding="utf-8") as handle:
                for line in handle:
                    records.append(json.loads(line))
        return records


class PostGISParcelRepository:
    """Read serving tables from PostGIS for the API and vector tiles."""

    def __init__(self, settings: AppSettings) -> None:
        """Store PostGIS-backed runtime settings."""
        self._settings = settings

    def search_parcels(self, query: str, *, limit: int) -> list[ParcelSearchResult]:
        """Search PostGIS serving tables."""
        pattern = f"%{query}%"
        with psycopg.connect(self._settings.postgis_dsn) as connection:
            rows = connection.execute(
                """
                SELECT parcel_id, parcel_number, precinct_name, plan_id, coverage_status, summary
                FROM parcel_build_profiles
                WHERE parcel_id ILIKE %(pattern)s
                   OR parcel_number ILIKE %(pattern)s
                   OR precinct_name ILIKE %(pattern)s
                ORDER BY parcel_number
                LIMIT %(limit)s
                """,
                {"pattern": pattern, "limit": limit},
            ).fetchall()
        return [
            ParcelSearchResult(
                parcel_id=row[0],
                parcel_number=row[1],
                precinct_name=row[2],
                plan_id=row[3],
                coverage_status=row[4],
                summary=row[5],
            )
            for row in rows
        ]

    def get_parcel(self, parcel_id: str) -> ParcelBuildProfile | None:
        """Read a parcel build profile from PostGIS."""
        with psycopg.connect(self._settings.postgis_dsn) as connection:
            row = connection.execute(
                """
                SELECT parcel_id, parcel_number, precinct_name, unit_id, plan_id, plan_title,
                       zone_symbol, zone_name, match_strategy, coverage_status, summary,
                       citation_excerpt, citation_url, ST_AsText(geometry) AS geometry_wkt
                FROM parcel_build_profiles
                WHERE parcel_id = %(parcel_id)s
                """,
                {"parcel_id": parcel_id},
            ).fetchone()
        if row is None:
            return None
        citations = [
            RuleCitation(
                citation_id=f"{parcel_id}:summary",
                source_document_id=row[4],
                plan_id=row[4],
                excerpt=row[11] or row[10],
                source_url=row[12],
            )
        ]
        return ParcelBuildProfile(
            parcel_id=row[0],
            parcel_number=row[1],
            precinct_name=row[2],
            unit_id=row[3],
            plan_id=row[4],
            plan_title=row[5],
            zone_symbol=row[6],
            zone_name=row[7],
            match_strategy=row[8],
            coverage_status=row[9],
            summary=row[10],
            citations=citations,
            geometry_wkt=row[13],
        )

    def get_plan(self, plan_id: str) -> PlanAct | None:
        """Return a plan from the curated registry."""
        for source_document in default_source_documents():
            if source_document.source_id == plan_id:
                return PlanAct(
                    plan_id=source_document.source_id,
                    source_document_id=source_document.source_id,
                    title=source_document.title,
                    authority=source_document.authority,
                    adopted_on=source_document.adopted_on,
                    plan_status="active" if source_document.source_state == "ready" else "pending",
                    source_url=source_document.pdf_url or source_document.landing_page_url,
                    notes=source_document.notes,
                )
        return None

    def get_coverage_summary(self) -> CoverageSummary:
        """Return coverage metrics from PostGIS."""
        with psycopg.connect(self._settings.postgis_dsn) as connection:
            row = connection.execute(
                """
                SELECT unit_id, total_parcels, profiled_parcels, profiled_ratio,
                       matched_zone_profiles, legacy_default_profiles, source_documents,
                       public_wz_documents, generated_at
                FROM coverage_metrics
                LIMIT 1
                """
            ).fetchone()
        if row is None:
            raise ValueError("Coverage metrics table is empty.")
        return CoverageSummary(
            unit_id=row[0],
            total_parcels=row[1],
            profiled_parcels=row[2],
            profiled_ratio=row[3],
            matched_zone_profiles=row[4],
            legacy_default_profiles=row[5],
            source_documents=row[6],
            public_wz_documents=row[7],
            generated_at=row[8],
        )

    def get_tile(self, *, layer: str, z: int, x: int, y: int) -> bytes:
        """Render a Mapbox vector tile directly from PostGIS."""
        try:
            table_name, layer_name, property_columns = TILE_LAYER_CONFIG[layer]
        except KeyError as exc:
            raise ValueError(f"Unsupported tile layer: {layer}") from exc
        property_select = sql.SQL(",\n                    ").join(
            sql.Identifier("tile_source", column) for column in property_columns
        )
        tile_query = sql.SQL(
            """
            WITH bounds AS (
                SELECT ST_TileEnvelope(%(z)s, %(x)s, %(y)s) AS tile_geom
            ),
            mvtgeom AS (
                SELECT
                    ST_AsMVTGeom(
                        ST_Transform(tile_source.geometry, 3857),
                        bounds.tile_geom,
                        4096,
                        64,
                        true
                    ) AS geom,
                    {property_select}
                FROM {table_name} AS tile_source, bounds
                WHERE tile_source.geometry IS NOT NULL
                  AND ST_Transform(tile_source.geometry, 3857) && bounds.tile_geom
            )
            SELECT ST_AsMVT(mvtgeom, %(layer_name)s, 4096, 'geom')
            FROM mvtgeom
            WHERE geom IS NOT NULL
            """
        ).format(table_name=sql.Identifier(table_name), property_select=property_select)
        with psycopg.connect(self._settings.postgis_dsn) as connection:
            row = connection.execute(
                tile_query,
                {"z": z, "x": x, "y": y, "layer_name": layer_name},
            ).fetchone()
        return row[0] if row and row[0] is not None else b""


def build_repository(settings: AppSettings) -> ParcelRepository:
    """Build the repository configured for the current runtime."""
    if settings.repository_kind == "postgis":
        return PostGISParcelRepository(settings)
    return FileSystemParcelRepository(settings)
