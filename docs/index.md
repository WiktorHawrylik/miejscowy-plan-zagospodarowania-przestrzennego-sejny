# Sejny Buildability Atlas

This project combines official MPZP documents, official cadastral parcel geometry, and Spark-based spatial joins to answer parcel-level buildability questions for gmina wiejska Sejny.

## Core layers

- `bronze`: raw PDFs, GML attachments, WFS snapshots, and source registries
- `silver`: normalized parcel, plan, citation, and WZ tables
- `gold`: parcel buildability profiles, zone matches, and coverage metrics
- `serving`: PostGIS-backed vector tiles plus a FastAPI layer for search and parcel detail

## Official sources

- Parcel geometry: [sejny.geoportal2.pl WFS](https://sejny.geoportal2.pl/map/geoportal/wfs.php?service=WFS&request=GetCapabilities)
- MPZP acts: [eDziennik Województwa Podlaskiego](https://edziennik.bialystok.uw.gov.pl/)

## What the UI shows

- Search by parcel id or parcel number
- Interactive vector-tile map
- Assigned zoning profile with coverage status
- Source-backed citations linking back to the official act

## Start here

- [Installation](guide/installation.md)
- [Quick Start](guide/quickstart.md)
- [Configuration](guide/configuration.md)
- [Pipeline Usage](guide/template-usage.md)
- [Legacy Plan Reconstruction](guide/legacy-plan-reconstruction.md)
- [Contributing](contributing.md)
