"""Domain and API models for the Sejny buildability application.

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

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

SourceDocumentState = Literal["discovered", "ready", "needs_manual_enrichment"]
ProfileCoverageStatus = Literal["normalized", "legacy_default", "manual_review"]
MatchStrategy = Literal["plan_zone", "legacy_default"]
ArtifactExtractionStatus = Literal["pending", "succeeded", "failed", "skipped"]
PlanZoneNormalizationStatus = Literal["pending", "normalized", "manual_review", "failed", "skipped"]


class SourceDocument(BaseModel):
    """Metadata for a planning or zoning source document."""

    source_id: str
    document_kind: Literal["mpzp", "wz", "study", "other"] = "mpzp"
    title: str
    authority: str
    adopted_on: date | None = None
    landing_page_url: str | None = None
    pdf_url: str | None = None
    journal_year: int | None = None
    journal_position: int | None = None
    has_embedded_gml: bool = False
    supersedes_source_ids: list[str] = Field(default_factory=list)
    source_state: SourceDocumentState = "discovered"
    text_extraction_status: ArtifactExtractionStatus = "pending"
    attachment_extraction_status: ArtifactExtractionStatus = "pending"
    plan_zone_normalization_status: PlanZoneNormalizationStatus = "pending"
    fallback_reason: str | None = None
    notes: str | None = None


class PlanAct(BaseModel):
    """Normalized metadata for a plan act."""

    plan_id: str
    source_document_id: str
    title: str
    authority: str
    adopted_on: date | None = None
    plan_status: Literal["active", "legacy", "superseded", "pending"] = "active"
    source_url: str | None = None
    notes: str | None = None


class PlanZone(BaseModel):
    """Spatial zone coming from a plan attachment or curated reconstruction."""

    plan_id: str
    source_document_id: str
    zone_id: str
    zone_symbol: str
    zone_name: str | None = None
    land_use: str | None = None
    rule_summary: str | None = None
    geometry_wkt: str
    srid: int = 4326
    parsing_status: Literal["parsed", "curated", "legacy_default"] = "parsed"


class RuleCitation(BaseModel):
    """Traceable quote or paraphrase derived from a source document."""

    citation_id: str
    source_document_id: str
    plan_id: str | None = None
    zone_id: str | None = None
    excerpt: str
    source_url: str | None = None
    page_hint: str | None = None


class ParcelRecord(BaseModel):
    """Single parcel fetched from the official WFS endpoint."""

    parcel_id: str
    parcel_number: str
    precinct_id: str
    unit_id: str
    precinct_name: str
    municipality_name: str
    cadastral_area_ha: float | None = None
    land_use_classification: str | None = None
    registration_group: str
    source_date: date | None = None
    geometry_wkt: str
    srid: int = 4326
    fetched_at: datetime


class ParcelZoneMatch(BaseModel):
    """Spatial relationship between a parcel and a plan zone."""

    parcel_id: str
    plan_id: str
    zone_id: str
    zone_symbol: str
    match_strategy: MatchStrategy
    zone_share: float
    citation_ids: list[str] = Field(default_factory=list)


class WzDecision(BaseModel):
    """Publicly visible zoning decision or notice."""

    wz_id: str
    title: str
    parcel_ids: list[str] = Field(default_factory=list)
    source_document_id: str | None = None
    source_url: str | None = None
    publication_date: date | None = None
    summary: str | None = None


class ParcelBuildProfile(BaseModel):
    """Parcel-facing buildability response."""

    parcel_id: str
    parcel_number: str
    precinct_name: str
    unit_id: str
    plan_id: str
    plan_title: str
    zone_symbol: str | None = None
    zone_name: str | None = None
    match_strategy: MatchStrategy
    coverage_status: ProfileCoverageStatus
    summary: str
    zone_share: float | None = None
    citations: list[RuleCitation] = Field(default_factory=list)
    wz_decisions: list[WzDecision] = Field(default_factory=list)
    geometry_wkt: str | None = None


class ParcelSearchResult(BaseModel):
    """Lightweight parcel item used by search results."""

    parcel_id: str
    parcel_number: str
    precinct_name: str
    plan_id: str
    coverage_status: ProfileCoverageStatus
    summary: str


class CoverageSummary(BaseModel):
    """Rollup metrics for data completeness and publish status."""

    unit_id: str
    total_parcels: int
    profiled_parcels: int
    profiled_ratio: float
    matched_zone_profiles: int
    legacy_default_profiles: int
    source_documents: int
    public_wz_documents: int
    generated_at: datetime


class RuntimeStatus(BaseModel):
    """Current API serving mode and map tile capability."""

    repository_kind: Literal["filesystem", "postgis"]
    tiles_enabled: bool
