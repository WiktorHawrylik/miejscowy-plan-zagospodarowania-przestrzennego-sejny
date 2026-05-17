"""Synchronize API caches into PostGIS serving tables.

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
import time
from pathlib import Path
from typing import Any
from urllib.parse import SplitResult, urlsplit, urlunsplit

import psycopg

from sejny_buildability.settings import AppSettings, get_settings

TRANSIENT_CONNECTION_ERROR_MARKERS = (
    "connection refused",
    "database system is starting up",
    "the database system is starting up",
    "server closed the connection unexpectedly",
    "timeout expired",
    "could not connect to server",
    "no route to host",
)
STALE_VOLUME_ERROR_MARKERS = (
    'role "postgres" does not exist',
    'database "sejny_buildability" does not exist',
)
POSTGIS_CONNECT_RETRIES = 15
POSTGIS_CONNECT_RETRY_DELAY_SECONDS = 1.0
PROFILE_NULLABLE_COLUMNS = ("zone_symbol", "zone_name", "citation_excerpt", "citation_url")
MATCH_NULLABLE_COLUMNS = ("zone_name", "land_use", "rule_summary")


def iter_json_records(directory: Path) -> list[dict[str, Any]]:
    """Load Spark JSON output files from a directory."""
    records: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.json")):
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                records.append(json.loads(line))
    return records


def redact_postgis_dsn(dsn: str) -> str:
    """Return a DSN with the password removed for user-facing errors."""
    parsed = urlsplit(dsn)
    if not parsed.scheme or parsed.hostname is None:
        return dsn
    credentials = parsed.username or ""
    if parsed.password is not None:
        credentials = f"{credentials}:***"
    host = parsed.hostname
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    netloc = f"{credentials}@{host}" if credentials else host
    if parsed.port is not None:
        netloc = f"{netloc}:{parsed.port}"
    sanitized = SplitResult(
        scheme=parsed.scheme,
        netloc=netloc,
        path=parsed.path,
        query=parsed.query,
        fragment=parsed.fragment,
    )
    return urlunsplit(sanitized)


def is_transient_connection_error(message: str) -> bool:
    """Return whether a PostGIS connection failure looks transient."""
    lowered = message.lower()
    return any(marker in lowered for marker in TRANSIENT_CONNECTION_ERROR_MARKERS)


def is_stale_volume_connection_error(message: str) -> bool:
    """Return whether PostGIS likely reused an incompatible development volume."""
    return any(marker in message for marker in STALE_VOLUME_ERROR_MARKERS)


def build_connection_error_message(exc: psycopg.OperationalError, settings: AppSettings) -> str:
    """Translate psycopg connection errors into actionable local workflow guidance."""
    dsn = redact_postgis_dsn(settings.postgis_dsn)
    details = str(exc)
    if is_stale_volume_connection_error(details):
        return (
            "PostGIS is reachable, but the configured host endpoint is not serving the role or database "
            "that this repository expects. This usually means either Docker reused an older PostgreSQL "
            "volume, because POSTGRES_USER and POSTGRES_DB only apply during the first initialization, "
            "or another local PostgreSQL/SSH tunnel is shadowing the configured host port. Run "
            "`make compose-reset-postgis`, confirm that the container is published on the configured host "
            "port, then retry `docker compose up -d postgis` and `make publish`. "
            f"Configured DSN: {dsn}"
        )
    if is_transient_connection_error(details):
        return (
            "PostGIS is not ready to accept connections yet. Start it with `docker compose up -d postgis`, "
            "wait for the container healthcheck to pass, then retry `make publish`. "
            f"Configured DSN: {dsn}"
        )
    return f"Failed to connect to the configured PostGIS instance. Configured DSN: {dsn}. Original error: {details}"


def connect_with_retry(settings: AppSettings) -> psycopg.Connection[Any]:
    """Connect to PostGIS with a short retry loop for container startup races."""
    attempts = 0
    while True:
        try:
            return psycopg.connect(settings.postgis_dsn)
        except psycopg.OperationalError as exc:
            attempts += 1
            if is_transient_connection_error(str(exc)) and attempts < POSTGIS_CONNECT_RETRIES:
                time.sleep(POSTGIS_CONNECT_RETRY_DELAY_SECONDS)
                continue
            raise RuntimeError(build_connection_error_message(exc, settings)) from exc


def with_nullable_defaults(record: dict[str, Any], nullable_columns: tuple[str, ...]) -> dict[str, Any]:
    """Return a record with Spark-omitted nullable JSON fields restored."""
    normalized = dict.fromkeys(nullable_columns)
    normalized.update(record)
    return normalized


def ensure_publish_inputs_ready(settings: AppSettings) -> None:
    """Validate that publish inputs exist before touching PostGIS."""
    required_directories = {
        settings.api_cache_root / "parcel_build_profiles": "Run `make gold` to generate parcel profiles.",
        settings.api_cache_root / "coverage_summary": "Run `make gold` to generate coverage metrics.",
    }
    missing_directories = [
        path
        for path in required_directories
        if not path.exists() or not any(candidate.suffix == ".json" for candidate in path.glob("*.json"))
    ]
    if not missing_directories:
        return
    missing_labels = ", ".join(path.name for path in missing_directories)
    remediation = " ".join(required_directories[path] for path in missing_directories)
    raise RuntimeError(
        f"PostGIS publish inputs are missing. Required cache directories are not ready: {missing_labels}. {remediation}"
    )


def ensure_postgis_tables(connection: psycopg.Connection[Any]) -> None:
    """Create or replace serving tables used by the API."""
    connection.execute(
        """
        CREATE EXTENSION IF NOT EXISTS postgis;
        CREATE TABLE IF NOT EXISTS parcel_build_profiles (
            parcel_id TEXT PRIMARY KEY,
            parcel_number TEXT NOT NULL,
            precinct_name TEXT NOT NULL,
            unit_id TEXT NOT NULL,
            plan_id TEXT NOT NULL,
            plan_title TEXT NOT NULL,
            zone_symbol TEXT NULL,
            zone_name TEXT NULL,
            match_strategy TEXT NOT NULL,
            coverage_status TEXT NOT NULL,
            summary TEXT NOT NULL,
            citation_excerpt TEXT NULL,
            citation_url TEXT NULL,
            geometry geometry(Polygon, 4326)
        );
        CREATE TABLE IF NOT EXISTS parcel_zone_matches (
            parcel_id TEXT NOT NULL,
            plan_id TEXT NOT NULL,
            zone_id TEXT NOT NULL,
            zone_symbol TEXT NOT NULL,
            zone_name TEXT NULL,
            land_use TEXT NULL,
            rule_summary TEXT NULL,
            zone_share DOUBLE PRECISION NOT NULL,
            geometry geometry(Polygon, 4326)
        );
        CREATE TABLE IF NOT EXISTS coverage_metrics (
            unit_id TEXT PRIMARY KEY,
            total_parcels BIGINT NOT NULL,
            profiled_parcels BIGINT NOT NULL,
            profiled_ratio DOUBLE PRECISION NOT NULL,
            matched_zone_profiles BIGINT NOT NULL,
            legacy_default_profiles BIGINT NOT NULL,
            source_documents BIGINT NOT NULL,
            public_wz_documents BIGINT NOT NULL,
            generated_at TEXT NOT NULL
        );
        """
    )


def publish_api_cache(settings: AppSettings) -> None:
    """Publish filesystem API caches into PostGIS serving tables."""
    ensure_publish_inputs_ready(settings)
    profile_records = iter_json_records(settings.api_cache_root / "parcel_build_profiles")
    match_records = iter_json_records(settings.api_cache_root / "parcel_zone_matches")
    coverage_records = iter_json_records(settings.api_cache_root / "coverage_summary")
    if not profile_records:
        raise RuntimeError("PostGIS publish requires non-empty parcel build profiles. Re-run `make gold`.")
    if not coverage_records:
        raise RuntimeError("PostGIS publish requires non-empty coverage metrics. Re-run `make gold`.")

    with connect_with_retry(settings) as connection:
        ensure_postgis_tables(connection)
        connection.execute("TRUNCATE TABLE parcel_build_profiles, parcel_zone_matches, coverage_metrics")
        for record in profile_records:
            profile_record = with_nullable_defaults(record, PROFILE_NULLABLE_COLUMNS)
            connection.execute(
                """
                INSERT INTO parcel_build_profiles (
                    parcel_id, parcel_number, precinct_name, unit_id, plan_id, plan_title,
                    zone_symbol, zone_name, match_strategy, coverage_status, summary,
                    citation_excerpt, citation_url, geometry
                )
                VALUES (
                    %(parcel_id)s, %(parcel_number)s, %(precinct_name)s, %(unit_id)s, %(plan_id)s, %(plan_title)s,
                    %(zone_symbol)s, %(zone_name)s, %(match_strategy)s, %(coverage_status)s, %(summary)s,
                    %(citation_excerpt)s, %(citation_url)s, ST_GeomFromText(%(geometry_wkt)s, 4326)
                )
                """,
                profile_record,
            )
        for record in match_records:
            match_record = with_nullable_defaults(record, MATCH_NULLABLE_COLUMNS)
            connection.execute(
                """
                INSERT INTO parcel_zone_matches (
                    parcel_id, plan_id, zone_id, zone_symbol, zone_name,
                    land_use, rule_summary, zone_share, geometry
                )
                VALUES (
                    %(parcel_id)s, %(plan_id)s, %(zone_id)s, %(zone_symbol)s, %(zone_name)s,
                    %(land_use)s, %(rule_summary)s, %(zone_share)s, ST_GeomFromText(%(geometry_wkt)s, 4326)
                )
                """,
                match_record,
            )
        for record in coverage_records:
            connection.execute(
                """
                INSERT INTO coverage_metrics (
                    unit_id, total_parcels, profiled_parcels, profiled_ratio,
                    matched_zone_profiles, legacy_default_profiles, source_documents,
                    public_wz_documents, generated_at
                )
                VALUES (
                    %(unit_id)s, %(total_parcels)s, %(profiled_parcels)s, %(profiled_ratio)s,
                    %(matched_zone_profiles)s, %(legacy_default_profiles)s, %(source_documents)s,
                    %(public_wz_documents)s, %(generated_at)s
                )
                """,
                record,
            )
        connection.commit()


def main() -> None:
    """CLI entrypoint for PostGIS publishing."""
    parser = argparse.ArgumentParser(description="Publish gold API caches into PostGIS.")
    parser.parse_args()
    try:
        publish_api_cache(get_settings())
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
