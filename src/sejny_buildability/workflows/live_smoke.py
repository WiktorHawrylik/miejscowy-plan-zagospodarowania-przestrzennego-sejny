"""Live smoke checks for Tier 1 and Tier 2 local workflows.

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
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from sejny_buildability.api.app import create_app
from sejny_buildability.api.repository import directory_has_json_records
from sejny_buildability.settings import AppSettings, get_settings

HTTP_OK = 200
MVT_CONTENT_TYPE = "application/vnd.mapbox-vector-tile"
MAP_SMOKE_TILE_ZOOM = 12
WEB_MERCATOR_MAX_LATITUDE = 85.05112878
WKT_COORDINATE_PATTERN = re.compile(r"(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)")


@dataclass(frozen=True)
class SmokeTarget:
    """Known-good identifiers harvested from generated API caches."""

    parcel_id: str
    parcel_number: str
    plan_id: str
    geometry_wkt: str


def load_json_records(directory: Path) -> list[dict[str, Any]]:
    """Load newline-delimited JSON records from a Spark output directory."""
    records: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.json")):
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    records.append(json.loads(line))
    return records


def count_lines(path: Path) -> int:
    """Count non-empty lines in a text file if it exists."""
    if not path.exists():
        return 0
    with path.open("r", encoding="utf-8") as handle:
        return sum(1 for line in handle if line.strip())


def assert_local_pipeline_outputs(settings: AppSettings) -> None:
    """Verify that the Tier 1 pipeline produced the minimum required artifacts."""
    if count_lines(settings.bronze_parcels_path) <= 0:
        raise RuntimeError("Bronze parcel snapshot is missing or empty. Run `make bronze-parcels`.")
    if count_lines(settings.bronze_source_registry_path) <= 0:
        raise RuntimeError("Bronze source registry is missing or empty. Run `make bronze-documents`.")
    if not directory_has_json_records(settings.api_cache_root / "parcel_build_profiles"):
        raise RuntimeError("Gold parcel build profiles are missing. Run `make gold`.")
    if not directory_has_json_records(settings.api_cache_root / "coverage_summary"):
        raise RuntimeError("Gold coverage summary is missing. Run `make gold`.")


def build_smoke_target(settings: AppSettings) -> SmokeTarget:
    """Read one generated parcel profile and use it to drive API smoke requests."""
    profile_records = load_json_records(settings.api_cache_root / "parcel_build_profiles")
    if not profile_records:
        raise RuntimeError("No parcel build profile records are available for API smoke verification.")
    first_record = profile_records[0]
    return SmokeTarget(
        parcel_id=str(first_record["parcel_id"]),
        parcel_number=str(first_record["parcel_number"]),
        plan_id=str(first_record["plan_id"]),
        geometry_wkt=str(first_record.get("geometry_wkt", "")),
    )


def tile_xyz_for_wkt(wkt: str, *, zoom: int = MAP_SMOKE_TILE_ZOOM) -> tuple[int, int, int]:
    """Return the Web Mercator tile containing the center of a WKT geometry."""
    coordinates = [(float(match[1]), float(match[2])) for match in WKT_COORDINATE_PATTERN.finditer(wkt)]
    if not coordinates:
        raise RuntimeError("Known generated parcel does not include geometry for map smoke verification.")
    longitudes = [longitude for longitude, _latitude in coordinates]
    latitudes = [latitude for _longitude, latitude in coordinates]
    longitude = (min(longitudes) + max(longitudes)) / 2.0
    latitude = max(min((min(latitudes) + max(latitudes)) / 2.0, WEB_MERCATOR_MAX_LATITUDE), -WEB_MERCATOR_MAX_LATITUDE)
    tile_count = 2**zoom
    x = int((longitude + 180.0) / 360.0 * tile_count)
    latitude_radians = math.radians(latitude)
    y = int((1.0 - math.asinh(math.tan(latitude_radians)) / math.pi) / 2.0 * tile_count)
    return zoom, min(max(x, 0), tile_count - 1), min(max(y, 0), tile_count - 1)


def ensure(condition: bool, message: str) -> None:
    """Raise a runtime error when a smoke assertion fails."""
    if not condition:
        raise RuntimeError(message)


def run_api_smoke(settings: AppSettings) -> None:
    """Verify core API endpoints against the currently generated data."""
    target = build_smoke_target(settings)
    with TestClient(create_app(settings)) as client:
        coverage_response = client.get("/api/coverage/summary")
        ensure(coverage_response.status_code == HTTP_OK, coverage_response.text)
        ensure(coverage_response.json()["total_parcels"] > 0, "Coverage summary reported zero parcels.")

        search_response = client.get("/api/parcels/search", params={"q": target.parcel_number})
        ensure(search_response.status_code == HTTP_OK, search_response.text)
        ensure(search_response.json(), "Parcel search returned no matches for a known generated parcel.")

        parcel_response = client.get(f"/api/parcels/{target.parcel_id}")
        ensure(parcel_response.status_code == HTTP_OK, parcel_response.text)

        plan_response = client.get(f"/api/plans/{target.plan_id}")
        ensure(plan_response.status_code == HTTP_OK, plan_response.text)


def run_map_smoke(settings: AppSettings) -> None:
    """Verify PostGIS-backed API routes, including vector tiles."""
    target = build_smoke_target(settings)
    runtime_settings = settings.model_copy(update={"repository_kind": "postgis"})
    with TestClient(create_app(runtime_settings)) as client:
        search_response = client.get("/api/parcels/search", params={"q": target.parcel_number})
        ensure(search_response.status_code == HTTP_OK, search_response.text)

        parcel_response = client.get(f"/api/parcels/{target.parcel_id}")
        ensure(parcel_response.status_code == HTTP_OK, parcel_response.text)

        z, x, y = tile_xyz_for_wkt(target.geometry_wkt)
        parcel_tile_response = client.get(f"/api/tiles/parcels/{z}/{x}/{y}.mvt")
        ensure(parcel_tile_response.status_code == HTTP_OK, parcel_tile_response.text)
        ensure(parcel_tile_response.headers["content-type"] == MVT_CONTENT_TYPE, "Parcel tile content-type changed.")
        ensure(bool(parcel_tile_response.content), "Parcel tile endpoint returned an empty response.")

        zone_tile_response = client.get(f"/api/tiles/zones/{z}/{x}/{y}.mvt")
        ensure(zone_tile_response.status_code == HTTP_OK, zone_tile_response.text)
        ensure(zone_tile_response.headers["content-type"] == MVT_CONTENT_TYPE, "Zone tile content-type changed.")


def main() -> None:
    """CLI entrypoint for live workflow smoke checks."""
    parser = argparse.ArgumentParser(description="Run Tier 1 or Tier 2 smoke checks.")
    parser.add_argument(
        "--mode",
        choices=("filesystem", "postgis"),
        default="filesystem",
        help="Smoke mode to run against generated outputs.",
    )
    args = parser.parse_args()

    settings = get_settings()
    assert_local_pipeline_outputs(settings)
    if args.mode == "postgis":
        run_map_smoke(settings)
        return
    run_api_smoke(settings)


if __name__ == "__main__":
    main()
