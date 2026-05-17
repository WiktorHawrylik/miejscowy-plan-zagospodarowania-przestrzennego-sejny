"""Tests for bronze parcel parsing from WFS responses.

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
from pathlib import Path

import pytest

from sejny_buildability.models import ParcelRecord
from sejny_buildability.settings import AppSettings
from sejny_buildability.spark.bronze import parcels
from sejny_buildability.spark.bronze.parcels import (
    deduplicate_parcels,
    fetch_all_parcels,
    fetch_hit_count,
    fetch_parcel_page,
    parse_pos_list,
    parse_wfs_feature_collection,
)

FEATURE_COLLECTION_XML = """
<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0"
                       xmlns:ewns="http://xsd.geoportal2.pl/ewns"
                       xmlns:gml="http://www.opengis.net/gml/3.2">
  <wfs:member>
    <ewns:dzialki>
      <ewns:ID_DZIALKI>200905_2.0001.1/1</ewns:ID_DZIALKI>
      <ewns:NUMER_DZIALKI>1/1</ewns:NUMER_DZIALKI>
      <ewns:NUMER_OBREBU>0001</ewns:NUMER_OBREBU>
      <ewns:NUMER_JEDNOSTKI>200905_2</ewns:NUMER_JEDNOSTKI>
      <ewns:NAZWA_OBREBU>Berżałowce</ewns:NAZWA_OBREBU>
      <ewns:NAZWA_GMINY>Sejny</ewns:NAZWA_GMINY>
      <ewns:POLE_EWIDENCYJNE>1.2300</ewns:POLE_EWIDENCYJNE>
      <ewns:KLASOUZYTKI_EGIB>RIVa</ewns:KLASOUZYTKI_EGIB>
      <ewns:GRUPA_REJESTROWA>7</ewns:GRUPA_REJESTROWA>
      <ewns:DATA>2026-04-21</ewns:DATA>
      <ewns:geometria>
        <gml:Polygon>
          <gml:exterior>
            <gml:LinearRing>
              <gml:posList>54.0 23.0 54.0 23.1 54.1 23.1 54.1 23.0 54.0 23.0</gml:posList>
            </gml:LinearRing>
          </gml:exterior>
        </gml:Polygon>
      </ewns:geometria>
    </ewns:dzialki>
  </wfs:member>
</wfs:FeatureCollection>
"""


class FakeResponse:
    """Minimal HTTP response used by WFS tests."""

    def __init__(self, text: str) -> None:
        self.text = text

    def raise_for_status(self) -> None:
        """Mirror a successful HTTP response."""


class FakeClient:
    """Small HTTP client fake that replays preloaded responses."""

    def __init__(self, responses: list[FakeResponse]) -> None:
        self.responses = responses
        self.calls: list[dict[str, str]] = []

    def get(self, _url: str, *, params: dict[str, str]) -> FakeResponse:
        self.calls.append(params)
        return self.responses.pop(0)


def test_parse_pos_list_swaps_epsg_4326_axis_order() -> None:
    """EPSG:4326 coordinates should be converted from lat/lon to lon/lat for WKT."""
    coordinates = parse_pos_list("54.0 23.0 54.1 23.1", srs_name="EPSG:4326")

    assert coordinates == [(23.0, 54.0), (23.1, 54.1)]


def test_parse_wfs_feature_collection_reads_expected_parcel_fields() -> None:
    """The parcel parser should map required WFS properties into ParcelRecord."""
    parcels = parse_wfs_feature_collection(
        FEATURE_COLLECTION_XML,
        fetched_at=datetime(2026, 4, 22, tzinfo=timezone.utc),
        srs_name="EPSG:4326",
    )

    assert len(parcels) == 1
    assert parcels[0].parcel_id == "200905_2.0001.1/1"
    assert parcels[0].parcel_number == "1/1"
    assert parcels[0].cadastral_area_ha == 1.23
    assert parcels[0].geometry_wkt.startswith("POLYGON ((")


def test_fetch_hit_count_and_fetch_parcel_page_use_expected_wfs_parameters() -> None:
    """WFS helpers should request both hit counts and paged feature collections."""
    client = FakeClient(
        [
            FakeResponse('<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" numberMatched="12810"/>'),
            FakeResponse(FEATURE_COLLECTION_XML),
        ]
    )

    matched = fetch_hit_count(client, "200905_2")
    page = fetch_parcel_page(client, unit_id="200905_2", start_index=1000, page_size=500)

    assert matched == 12810
    assert page[0].parcel_id == "200905_2.0001.1/1"
    assert client.calls[0]["resultType"] == "hits"
    assert client.calls[1]["startIndex"] == "1000"
    assert client.calls[1]["count"] == "500"


def test_fetch_all_parcels_requests_full_snapshot_and_deduplicates(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Full bronze fetch should request the full matched count and remove duplicates."""
    parcel = ParcelRecord(
        parcel_id="200905_2.0001.1/1",
        parcel_number="1/1",
        precinct_id="0001",
        unit_id="200905_2",
        precinct_name="Berzalowce",
        municipality_name="Sejny",
        cadastral_area_ha=1.23,
        land_use_classification="RIVa",
        registration_group="7",
        source_date=None,
        geometry_wkt="POLYGON ((23 54, 23.1 54, 23.1 54.1, 23 54.1, 23 54))",
        fetched_at=datetime(2026, 4, 22, tzinfo=timezone.utc),
    )
    requested_args: dict[str, int] = {}

    def fake_fetch_parcel_page(_client, *, unit_id: str, start_index: int, page_size: int, srs_name: str = "EPSG:4326"):  # type: ignore[no-untyped-def]
        requested_args["start_index"] = start_index
        requested_args["page_size"] = page_size
        assert unit_id == "200905_2"
        assert srs_name == "EPSG:4326"
        return [parcel, parcel]

    monkeypatch.setattr(parcels, "fetch_parcel_page", fake_fetch_parcel_page)

    unique_records = fetch_all_parcels(
        object(),  # type: ignore[arg-type]
        unit_id="200905_2",
        expected_count=12811,
        page_size=1000,
    )

    assert requested_args == {"start_index": 0, "page_size": 12811}
    assert [record.parcel_id for record in unique_records] == ["200905_2.0001.1/1"]


def test_deduplicate_parcels_preserves_first_seen_order() -> None:
    """Duplicate parcel ids should collapse to the first record instance."""
    first = ParcelRecord(
        parcel_id="200905_2.0001.1/1",
        parcel_number="1/1",
        precinct_id="0001",
        unit_id="200905_2",
        precinct_name="A",
        municipality_name="Sejny",
        cadastral_area_ha=None,
        land_use_classification=None,
        registration_group="7",
        source_date=None,
        geometry_wkt="POLYGON ((23 54, 23.1 54, 23.1 54.1, 23 54.1, 23 54))",
        fetched_at=datetime(2026, 4, 22, tzinfo=timezone.utc),
    )
    duplicate = first.model_copy(update={"precinct_name": "B"})
    second = first.model_copy(update={"parcel_id": "200905_2.0001.2/2", "parcel_number": "2/2"})

    deduplicated = deduplicate_parcels([first, duplicate, second])

    assert deduplicated == [first, second]


def test_export_bronze_parcels_writes_all_returned_records(monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """The bronze export should persist one JSON line per fetched parcel."""

    class FakeHttpClient:
        def __enter__(self) -> FakeHttpClient:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

    parcel = ParcelRecord(
        parcel_id="200905_2.0001.1/1",
        parcel_number="1/1",
        precinct_id="0001",
        unit_id="200905_2",
        precinct_name="Berzalowce",
        municipality_name="Sejny",
        cadastral_area_ha=1.23,
        land_use_classification="RIVa",
        registration_group="7",
        source_date=None,
        geometry_wkt="POLYGON ((23 54, 23.1 54, 23.1 54.1, 23 54.1, 23 54))",
        fetched_at=datetime(2026, 4, 22, tzinfo=timezone.utc),
    )
    settings = AppSettings(data_root=tmp_path / "lakehouse")
    output_path = tmp_path / "bronze" / "parcels.jsonl"

    monkeypatch.setattr(parcels.httpx, "Client", lambda timeout: FakeHttpClient())
    monkeypatch.setattr(parcels, "fetch_hit_count", lambda _client, _unit_id: 2)
    monkeypatch.setattr(
        parcels,
        "fetch_all_parcels",
        lambda _client, *, unit_id, expected_count, page_size: [
            parcel,
            parcel.model_copy(update={"parcel_id": "200905_2.0001.2/2", "parcel_number": "2/2"}),
        ],
    )

    stats = parcels.export_bronze_parcels(settings, output_path=output_path, page_size=1)

    assert stats.matched_parcels == 2
    assert stats.exported_parcels == 2
    assert output_path.read_text(encoding="utf-8").count("\n") == 2


def test_export_bronze_parcels_fails_when_wfs_count_is_zero(monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """A zero-count WFS response should stop the live workflow immediately."""

    class FakeHttpClient:
        def __enter__(self) -> FakeHttpClient:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

    settings = AppSettings(data_root=tmp_path / "lakehouse")

    monkeypatch.setattr(parcels.httpx, "Client", lambda timeout: FakeHttpClient())
    monkeypatch.setattr(parcels, "fetch_hit_count", lambda _client, _unit_id: 0)

    with pytest.raises(ValueError, match="returned zero matched parcels"):
        parcels.export_bronze_parcels(settings)
