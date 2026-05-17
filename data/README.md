# Data Directory

The project treats `data/` as a working area for source artifacts, lakehouse outputs, and serving caches.

## Main conventions

- `data/lakehouse/bronze`: raw source exports and downloads
- `data/lakehouse/silver`: normalized analytical tables
- `data/lakehouse/gold`: parcel-facing profiles and coverage outputs
- `data/api-cache`: filesystem cache used by the API and PostGIS publisher
