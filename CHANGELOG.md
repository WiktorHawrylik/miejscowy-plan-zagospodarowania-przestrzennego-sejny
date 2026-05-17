# Changelog

All notable changes to Sejny Buildability Atlas are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the repository uses Semantic Versioning for tagged releases.

## [Unreleased]

### Added

- `sejny_buildability` Python package with shared parcel, plan, citation, and coverage models.
- Bronze, silver, gold, and PostGIS publish jobs built on `PySpark 3.5` and `Apache Sedona`.
- Official-source ingestion for the Sejny parcel WFS and curated MPZP registry from eDziennik.
- `FastAPI` application with parcel lookup, coverage summary, plan metadata, and vector-tile endpoints.
- `React + MapLibre` frontend scaffold for interactive parcel exploration.
- Docker Compose workflow for `PostGIS`, API, and frontend services.

### Changed

- Repository runtime is now pinned to `Python 3.10 + Java 11` instead of the original generic template baseline.
- Documentation, Make targets, and CI expectations were rewritten around the Sejny buildability workflow instead of the template example package.
- Setup documentation now explains the `VITE_API_BASE_URL` and API-port coupling that controls frontend search and map initialization.
