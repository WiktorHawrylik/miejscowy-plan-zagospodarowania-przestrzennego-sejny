"""Tests for Tier 1 and Tier 2 workflow smoke helpers.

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

from datetime import datetime, timezone

from sejny_buildability.api import app as api_app
from sejny_buildability.models import CoverageSummary, ParcelBuildProfile, ParcelSearchResult, PlanAct, RuleCitation
from sejny_buildability.workflows import live_smoke


def seed_bronze_artifacts(filesystem_settings) -> None:  # type: ignore[no-untyped-def]
    """Seed the minimum bronze artifacts required by live smoke helpers."""
    filesystem_settings.bronze_parcels_path.parent.mkdir(parents=True, exist_ok=True)
    filesystem_settings.bronze_parcels_path.write_text('{"parcel_id":"200905_2.0001.1/1"}\n', encoding="utf-8")
    filesystem_settings.bronze_source_registry_path.parent.mkdir(parents=True, exist_ok=True)
    filesystem_settings.bronze_source_registry_path.write_text(
        '{"source_id":"mpzp-konstantynowka-2020"}\n',
        encoding="utf-8",
    )


def test_local_pipeline_output_check_accepts_seeded_outputs(filesystem_settings) -> None:  # type: ignore[no-untyped-def]
    """Tier 1 smoke should accept generated bronze and gold artifacts."""
    seed_bronze_artifacts(filesystem_settings)

    live_smoke.assert_local_pipeline_outputs(filesystem_settings)


def test_run_api_smoke_uses_generated_filesystem_cache(filesystem_settings) -> None:  # type: ignore[no-untyped-def]
    """Tier 1 smoke should validate the filesystem-backed API contract."""
    seed_bronze_artifacts(filesystem_settings)

    live_smoke.run_api_smoke(filesystem_settings)


def test_run_map_smoke_checks_tile_endpoints(monkeypatch, filesystem_settings) -> None:  # type: ignore[no-untyped-def]
    """Tier 2 smoke should verify PostGIS-backed parcel and tile endpoints."""
    seed_bronze_artifacts(filesystem_settings)

    class FakeRepository:
        def search_parcels(self, query: str, *, limit: int) -> list[ParcelSearchResult]:
            return [
                ParcelSearchResult(
                    parcel_id="200905_2.0001.1/1",
                    parcel_number="1/1",
                    precinct_name="Berżałowce",
                    plan_id="mpzp-konstantynowka-2020",
                    coverage_status="normalized",
                    summary=f"query={query}, limit={limit}",
                )
            ]

        def get_parcel(self, parcel_id: str) -> ParcelBuildProfile | None:
            return ParcelBuildProfile(
                parcel_id=parcel_id,
                parcel_number="1/1",
                precinct_name="Berżałowce",
                unit_id="200905_2",
                plan_id="mpzp-konstantynowka-2020",
                plan_title="MPZP części obrębu geodezyjnego Konstantynówka",
                zone_symbol="MN",
                zone_name="Zabudowa mieszkaniowa jednorodzinna",
                match_strategy="plan_zone",
                coverage_status="normalized",
                summary="ok",
                citations=[
                    RuleCitation(
                        citation_id="parcel:1",
                        source_document_id="mpzp-konstantynowka-2020",
                        plan_id="mpzp-konstantynowka-2020",
                        excerpt="Teren zabudowy mieszkaniowej jednorodzinnej.",
                    )
                ],
            )

        def get_plan(self, plan_id: str) -> PlanAct | None:
            return PlanAct(
                plan_id=plan_id,
                source_document_id=plan_id,
                title="MPZP części obrębu geodezyjnego Konstantynówka",
                authority="Rada Gminy Sejny",
                plan_status="active",
            )

        def get_coverage_summary(self) -> CoverageSummary:
            return CoverageSummary(
                unit_id="200905_2",
                total_parcels=12810,
                profiled_parcels=12810,
                profiled_ratio=1.0,
                matched_zone_profiles=42,
                legacy_default_profiles=12768,
                source_documents=10,
                public_wz_documents=0,
                generated_at=datetime(2026, 4, 22, tzinfo=timezone.utc),
            )

        def get_tile(self, *, layer: str, z: int, x: int, y: int) -> bytes:
            return f"{layer}:{z}:{x}:{y}".encode()

    monkeypatch.setattr(api_app, "build_repository", lambda _settings: FakeRepository())

    live_smoke.run_map_smoke(filesystem_settings)
