"""Tests for filesystem-backed API repositories.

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

from sejny_buildability.api.repository import FileSystemParcelRepository


def test_filesystem_repository_searches_cached_profiles(filesystem_settings) -> None:  # type: ignore[no-untyped-def]
    """Search should return parcel matches from the JSON cache."""
    repository = FileSystemParcelRepository(filesystem_settings)

    results = repository.search_parcels("1/1", limit=10)

    assert len(results) == 1
    assert results[0].parcel_id == "200905_2.0001.1/1"


def test_filesystem_repository_returns_parcel_detail(filesystem_settings) -> None:  # type: ignore[no-untyped-def]
    """Parcel detail should include citations and geometry."""
    repository = FileSystemParcelRepository(filesystem_settings)

    parcel = repository.get_parcel("200905_2.0001.1/1")

    assert parcel is not None
    assert parcel.plan_id == "mpzp-konstantynowka-2020"
    assert parcel.citations[0].excerpt == "Teren zabudowy mieszkaniowej jednorodzinnej."
    assert parcel.geometry_wkt is not None


def test_filesystem_repository_returns_coverage_summary(filesystem_settings) -> None:  # type: ignore[no-untyped-def]
    """Coverage summaries should deserialize from the cache."""
    repository = FileSystemParcelRepository(filesystem_settings)

    summary = repository.get_coverage_summary()

    assert summary.total_parcels == 12810
    assert summary.source_documents == 10
