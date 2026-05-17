# Contributing

Sejny Buildability Atlas is a source-backed geospatial application, so every contribution should preserve three things at once: legal traceability, spatial correctness, and reproducible tooling.

## Development setup

Prerequisites:

- Python `3.10`
- Java `11`
- `uv`
- Docker and Docker Compose for the PostGIS-backed workflow
- Node `20` if you want to run the frontend outside Docker

Install the development environment:

```bash
uv python install 3.10
uv sync --extra dev --extra docs
make pre-commit
```

## Day-to-day workflow

1. Create a branch with a clear prefix, preferably `codex/<topic>`, `feature/<topic>`, or `fix/<topic>`.
2. Implement the change with tests and documentation in the same branch.
3. Run the required validation commands.
4. Update `CHANGELOG.md` when the change is user-visible or operationally important.
5. Open a pull request with a descriptive title and a short explanation of data, API, or UI impact.

## Required validation

Before opening a pull request:

```bash
make format
make lint
make test
make docs
make license-audit
```

If your change affects the frontend, also run:

```bash
make frontend-build
```

If your change affects publish or tile-serving behavior, also validate:

```bash
docker compose up -d postgis
make publish
```

## Data and source rules

- Use official sources for MPZP and parcel geometry.
- Keep citations or source URLs attached to user-facing outputs.
- Do not silently replace source-backed logic with heuristics.
- Legacy plan reconstruction must stay explicit about confidence and manual review requirements.

## Coding rules

- Keep Python typed and docstringed.
- Prefer explicit schemas and stable file formats such as `GeoParquet`, `Parquet`, and JSONL.
- Use `PySpark + Sedona` for canonical transformations and spatial joins.
- Treat PostGIS as a serving cache, not as the source of truth.

## AI-agent notes

AI agents must also read and follow:

- [AGENTS.md](AGENTS.md)
- [docs/development/_constitution.md](docs/development/_constitution.md)
- [docs/development/license-audit.md](docs/development/license-audit.md)

Protected files and directories listed in `AGENTS.md` must never be edited.
