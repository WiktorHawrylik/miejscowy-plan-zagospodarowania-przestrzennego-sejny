# Application API

The HTTP service is implemented in `sejny_buildability.api.app` and backed by repositories in `sejny_buildability.api.repository`.

## Endpoints

- `GET /api/parcels/search`
- `GET /api/parcels/{parcel_id}`
- `GET /api/plans/{plan_id}`
- `GET /api/coverage/summary`
- `GET /api/runtime`
- `GET /api/tiles/parcels/{z}/{x}/{y}.mvt`
- `GET /api/tiles/zones/{z}/{x}/{y}.mvt`

## Repository modes

- `filesystem`: Tier 1 backend/API mode that reads JSON caches emitted by the gold layer
- `postgis`: Tier 2 fast-map mode that reads serving tables and vector tiles from PostGIS

Use `GET /api/runtime` to confirm the mode serving the current frontend. It
returns `tiles_enabled: false` in filesystem mode and `tiles_enabled: true` in
PostGIS mode.

## Local launch

```bash
make api
```
