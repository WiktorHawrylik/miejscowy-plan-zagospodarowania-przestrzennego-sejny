"""Bronze parcel extraction from the official Sejny WFS endpoint.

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
from decimal import Decimal
from pathlib import Path

import httpx
from defusedxml import ElementTree
from pydantic import BaseModel

from sejny_buildability.models import ParcelRecord
from sejny_buildability.settings import AppSettings, get_settings

WFS_URL = "https://sejny.geoportal2.pl/map/geoportal/wfs.php"
NAMESPACES = {
    "ewns": "http://xsd.geoportal2.pl/ewns",
    "fes": "http://www.opengis.net/fes/2.0",
    "gml": "http://www.opengis.net/gml/3.2",
    "wfs": "http://www.opengis.net/wfs/2.0",
}


class ParcelIngestStats(BaseModel):
    """Execution summary for a parcel bronze import."""

    unit_id: str
    matched_parcels: int
    exported_parcels: int
    output_path: Path


def deduplicate_parcels(records: list[ParcelRecord]) -> list[ParcelRecord]:
    """Return parcels keyed by parcel id while preserving first-seen order."""
    unique_records: dict[str, ParcelRecord] = {}
    for record in records:
        unique_records.setdefault(record.parcel_id, record)
    return list(unique_records.values())


def build_unit_filter(unit_id: str) -> str:
    """Build the XML filter expected by the WFS endpoint."""
    return (
        '<fes:Filter xmlns:fes="http://www.opengis.net/fes/2.0">'
        "<fes:PropertyIsEqualTo>"
        "<fes:ValueReference>NUMER_JEDNOSTKI</fes:ValueReference>"
        f"<fes:Literal>{unit_id}</fes:Literal>"
        "</fes:PropertyIsEqualTo>"
        "</fes:Filter>"
    )


def fetch_hit_count(client: httpx.Client, unit_id: str) -> int:
    """Fetch the authoritative parcel count for an ewidencyjna unit."""
    response = client.get(
        WFS_URL,
        params={
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeNames": "ewns:dzialki",
            "resultType": "hits",
            "filter": build_unit_filter(unit_id),
        },
    )
    response.raise_for_status()
    root = ElementTree.fromstring(response.text)
    matched_text = root.attrib.get("numberMatched")
    if matched_text in {None, "unknown"}:
        raise ValueError("WFS did not return a numeric numberMatched value.")
    return int(matched_text)


def fetch_parcel_page(
    client: httpx.Client,
    *,
    unit_id: str,
    start_index: int,
    page_size: int,
    srs_name: str = "EPSG:4326",
) -> list[ParcelRecord]:
    """Fetch and parse a single page of parcels from WFS."""
    response = client.get(
        WFS_URL,
        params={
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeNames": "ewns:dzialki",
            "filter": build_unit_filter(unit_id),
            "count": str(page_size),
            "startIndex": str(start_index),
            "srsName": srs_name,
        },
    )
    response.raise_for_status()
    return parse_wfs_feature_collection(response.text, fetched_at=datetime.now(timezone.utc), srs_name=srs_name)


def fetch_all_parcels(
    client: httpx.Client,
    *,
    unit_id: str,
    expected_count: int,
    page_size: int,
    srs_name: str = "EPSG:4326",
) -> list[ParcelRecord]:
    """Fetch a complete parcel snapshot from a WFS that does not support paging.

    The official Sejny WFS advertises `numberMatched`, but currently ignores
    `startIndex` and repeats the first page for subsequent requests. To
    preserve correctness, the bronze export requests the full matched set in a
    single response and de-duplicates by `parcel_id` as a final integrity
    guard.
    """
    request_count = max(page_size, expected_count)
    parcels = fetch_parcel_page(
        client,
        unit_id=unit_id,
        start_index=0,
        page_size=request_count,
        srs_name=srs_name,
    )
    return deduplicate_parcels(parcels)


def parse_wfs_feature_collection(
    xml_text: str,
    *,
    fetched_at: datetime,
    srs_name: str,
) -> list[ParcelRecord]:
    """Parse a WFS feature collection into parcel records."""
    root = ElementTree.fromstring(xml_text)
    parcels: list[ParcelRecord] = []
    for member in root.findall("wfs:member", NAMESPACES):
        feature = member.find("ewns:dzialki", NAMESPACES)
        if feature is None:
            continue
        geometry_wkt = extract_polygon_wkt(feature, srs_name=srs_name)
        source_date_text = feature.findtext("ewns:DATA", default=None, namespaces=NAMESPACES)
        parcels.append(
            ParcelRecord(
                parcel_id=required_text(feature, "ewns:ID_DZIALKI"),
                parcel_number=required_text(feature, "ewns:NUMER_DZIALKI"),
                precinct_id=required_text(feature, "ewns:NUMER_OBREBU"),
                unit_id=required_text(feature, "ewns:NUMER_JEDNOSTKI"),
                precinct_name=required_text(feature, "ewns:NAZWA_OBREBU"),
                municipality_name=required_text(feature, "ewns:NAZWA_GMINY").strip(),
                cadastral_area_ha=parse_decimal(feature.findtext("ewns:POLE_EWIDENCYJNE", namespaces=NAMESPACES)),
                land_use_classification=feature.findtext("ewns:KLASOUZYTKI_EGIB", default=None, namespaces=NAMESPACES),
                registration_group=required_text(feature, "ewns:GRUPA_REJESTROWA"),
                source_date=datetime.strptime(source_date_text, "%Y-%m-%d").date() if source_date_text else None,
                geometry_wkt=geometry_wkt,
                fetched_at=fetched_at,
            )
        )
    return parcels


def required_text(feature: ElementTree.Element, path: str) -> str:
    """Return a required namespaced text value from a feature."""
    value = feature.findtext(path, default=None, namespaces=NAMESPACES)
    text = None if value is None else str(value).strip()
    if not text:
        raise ValueError(f"Missing required WFS field {path}.")
    return text


def parse_decimal(value: str | None) -> float | None:
    """Safely parse a decimal number to float."""
    if value is None or not value.strip():
        return None
    return float(Decimal(value))


def extract_polygon_wkt(feature: ElementTree.Element, *, srs_name: str) -> str:
    """Extract a polygon from a WFS feature and normalize axis order."""
    pos_list = feature.find(".//gml:Polygon//gml:posList", NAMESPACES)
    if pos_list is None or not pos_list.text:
        raise ValueError("Feature does not contain a polygon posList.")
    coordinates = parse_pos_list(pos_list.text, srs_name=srs_name)
    if coordinates[0] != coordinates[-1]:
        coordinates.append(coordinates[0])
    coordinate_text = ", ".join(f"{x:.8f} {y:.8f}" for x, y in coordinates)
    return f"POLYGON (({coordinate_text}))"


def parse_pos_list(pos_list_text: str, *, srs_name: str) -> list[tuple[float, float]]:
    """Parse a GML posList into WKT-friendly coordinates."""
    tokens = [float(token) for token in pos_list_text.split()]
    if len(tokens) % 2 != 0:
        raise ValueError("GML posList must contain an even number of ordinates.")

    coordinates: list[tuple[float, float]] = []
    for first_axis, second_axis in zip(tokens[::2], tokens[1::2], strict=True):
        if srs_name.endswith("4326"):
            # The WFS response uses EPSG:4326 axis order (lat, lon). WKT and
            # downstream map tooling expect x/y = lon/lat.
            coordinates.append((second_axis, first_axis))
        else:
            coordinates.append((first_axis, second_axis))
    return coordinates


def export_bronze_parcels(
    settings: AppSettings,
    *,
    output_path: Path | None = None,
    page_size: int = 1000,
) -> ParcelIngestStats:
    """Export all parcels for the configured Sejny unit to JSONL."""
    target_path = output_path or settings.bronze_parcels_path
    target_path.parent.mkdir(parents=True, exist_ok=True)

    with httpx.Client(timeout=60.0) as client:
        matched = fetch_hit_count(client, settings.default_unit_id)
        if matched <= 0:
            raise ValueError(
                "Official WFS returned zero matched parcels for the configured unit. "
                "Check source availability before continuing."
            )
        parcels = fetch_all_parcels(
            client,
            unit_id=settings.default_unit_id,
            expected_count=matched,
            page_size=page_size,
        )
        exported = 0
        with target_path.open("w", encoding="utf-8") as handle:
            for parcel in parcels:
                handle.write(parcel.model_dump_json())
                handle.write("\n")
                exported += 1
    if exported != matched:
        raise ValueError(
            "Bronze parcel export is incomplete. "
            f"Expected {matched} parcels from the official WFS but wrote {exported}."
        )

    return ParcelIngestStats(
        unit_id=settings.default_unit_id,
        matched_parcels=matched,
        exported_parcels=exported,
        output_path=target_path,
    )


def main() -> None:
    """CLI entrypoint for the bronze parcel extraction job."""
    parser = argparse.ArgumentParser(description="Fetch Sejny parcel snapshots from the public WFS.")
    parser.add_argument("--output", type=Path, default=None, help="Optional JSONL output path.")
    parser.add_argument("--page-size", type=int, default=1000, help="WFS pagination size.")
    args = parser.parse_args()

    stats = export_bronze_parcels(get_settings(), output_path=args.output, page_size=args.page_size)
    print(stats.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
