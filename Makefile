.PHONY: help install install-dev install-docs install-all frontend-install frontend-dev frontend-build api api-stop doctor e2e-local e2e-map bronze-parcels bronze-documents silver gold publish compose-up compose-down compose-reset-postgis test test-cov test-fast lint format format-check docs docs-serve license-audit clean clean-data pre-commit setup-claude

.NOTPARALLEL: e2e-local e2e-map

PYTHON ?= ./.venv/bin/python
PYTEST ?= ./.venv/bin/pytest
RUFF ?= ./.venv/bin/ruff
MYPY ?= ./.venv/bin/mypy
MKDOCS ?= ./.venv/bin/mkdocs
PRE_COMMIT ?= ./.venv/bin/pre-commit
SPARK_PYTHON_ENV = PYSPARK_PYTHON=$(PYTHON) PYSPARK_DRIVER_PYTHON=$(PYTHON)
LEGACY_POSTGIS_VOLUME = $(notdir $(CURDIR))_postgis-data
API_PORT ?= 8000

help:
	@echo "Sejny Buildability Atlas - Development Commands"
	@echo ""
	@echo "Available targets:"
	@echo "  install           - Install package in development mode"
	@echo "  install-dev       - Install package with development dependencies"
	@echo "  install-docs      - Install package with documentation dependencies"
	@echo "  install-all       - Install all optional Python dependencies"
	@echo "  frontend-install  - Install frontend dependencies"
	@echo "  frontend-dev      - Start the Vite frontend"
	@echo "  frontend-build    - Build the frontend bundle"
	@echo "  api               - Start the FastAPI backend"
	@echo "  api-stop          - Stop the local FastAPI backend on API_PORT"
	@echo "  doctor            - Run local environment and source preflight checks"
	@echo "  e2e-local         - Run the Tier 1 live pipeline and filesystem API smoke"
	@echo "  e2e-map           - Run the Tier 2 PostGIS publish and map smoke"
	@echo "  bronze-parcels    - Download parcel data from the official WFS"
	@echo "  bronze-documents  - Export source registry and download MPZP artifacts"
	@echo "  silver            - Build silver parquet and geoparquet datasets"
	@echo "  gold              - Build parcel buildability profiles"
	@echo "  publish           - Publish API caches to PostGIS"
	@echo "  compose-up        - Start PostGIS, API, and frontend with Docker Compose"
	@echo "  compose-down      - Stop Docker Compose services"
	@echo "  compose-reset-postgis - Recreate the local PostGIS development volume"
	@echo "  test              - Run tests"
	@echo "  test-cov          - Run tests with coverage report"
	@echo "  test-fast         - Run fast tests only (exclude slow and integration)"
	@echo "  lint              - Run ruff and mypy"
	@echo "  format            - Format the codebase"
	@echo "  format-check      - Check formatting without modifying files"
	@echo "  docs              - Build documentation with MkDocs"
	@echo "  docs-serve        - Serve documentation locally"
	@echo "  license-audit     - Run the AGPL compliance audit"
	@echo "  clean             - Clean build artifacts and caches"
	@echo "  clean-data        - Remove lakehouse and API cache data"
	@echo "  pre-commit        - Install pre-commit hooks"
	@echo "  setup-claude      - Set up Claude Code symlinks for repo skills"

install:
	uv pip install -e .

install-dev:
	uv sync --extra dev

install-docs:
	uv sync --extra docs

install-all:
	uv sync --all-extras

frontend-install:
	npm --prefix frontend install

frontend-dev:
	npm --prefix frontend run dev -- --host 0.0.0.0

frontend-build:
	npm --prefix frontend run build

api:
	SEJNY_API_PORT=$(API_PORT) $(PYTHON) -m sejny_buildability.api.app

api-stop:
	@lsof -ti tcp:$(API_PORT) | xargs kill -9 2>/dev/null || true

doctor:
	$(PYTHON) -m sejny_buildability.workflows.doctor

e2e-local:
	$(MAKE) doctor
	$(MAKE) bronze-parcels
	$(MAKE) bronze-documents
	$(MAKE) silver
	$(MAKE) gold
	$(PYTHON) -m sejny_buildability.workflows.live_smoke --mode filesystem

e2e-map:
	$(MAKE) publish
	$(MAKE) frontend-install
	$(MAKE) frontend-build
	SEJNY_REPOSITORY_KIND=postgis $(PYTHON) -m sejny_buildability.workflows.live_smoke --mode postgis

bronze-parcels:
	$(SPARK_PYTHON_ENV) $(PYTHON) -m sejny_buildability.spark.bronze.parcels

bronze-documents:
	$(PYTHON) -m sejny_buildability.spark.bronze.source_documents --download

silver:
	$(SPARK_PYTHON_ENV) $(PYTHON) -m sejny_buildability.spark.silver.transformations --dataset all

gold:
	$(SPARK_PYTHON_ENV) $(PYTHON) -m sejny_buildability.spark.gold.buildability

publish:
	$(SPARK_PYTHON_ENV) $(PYTHON) -m sejny_buildability.spark.publish.postgis

compose-up:
	docker compose up -d postgis api frontend

compose-down:
	docker compose down

compose-reset-postgis:
	docker compose down
	docker volume rm -f sejny-buildability-postgis-data-v2
	docker volume rm -f $(LEGACY_POSTGIS_VOLUME)
	docker compose up -d postgis

test:
	$(PYTEST)

test-cov:
	$(PYTEST) --cov=sejny_buildability --cov-report=html --cov-report=term

test-fast:
	$(PYTEST) -m "not slow and not integration"

lint:
	$(RUFF) check src tests
	$(RUFF) format --check src tests
	$(MYPY) src

format:
	$(RUFF) check --fix src tests
	$(RUFF) format src tests

format-check:
	$(RUFF) format --check src tests

docs:
	$(MKDOCS) build --strict

docs-serve:
	@lsof -ti :8000 | xargs kill -9 2>/dev/null || true
	$(MKDOCS) serve

license-audit:
	.agents/skills/license-audit/scripts/run_license_audit.sh --repo-root .

clean:
	rm -rf build/
	rm -rf dist/
	rm -rf *.egg-info
	rm -rf .pytest_cache/
	rm -rf .mypy_cache/
	rm -rf .ruff_cache/
	rm -rf .coverage
	rm -rf htmlcov/
	rm -rf coverage.xml
	find . -type d -name __pycache__ -exec rm -rf {} +
	find . -type f -name "*.pyc" -delete
	find . -type f -name "*.pyo" -delete

clean-data:
	rm -rf data/lakehouse/
	rm -rf data/api-cache/
	find data/ -name "*.tmp" -delete 2>/dev/null || true
	find data/ -name ".cache" -type d -exec rm -rf {} + 2>/dev/null || true

pre-commit:
	$(PRE_COMMIT) install

setup-claude:
	mkdir -p .claude/skills
	@for link in .claude/skills/*; do \
		[ -L "$$link" ] || continue; \
		target=$$(readlink "$$link"); \
		case "$$target" in \
			../../.agents/skills/*) \
				skill_name=$$(basename "$$link"); \
				[ -d ".agents/skills/$$skill_name" ] || rm -f "$$link"; \
				;; \
		esac; \
	done
	@for skill_dir in .agents/skills/*; do \
		[ -d "$$skill_dir" ] || continue; \
		skill_name=$$(basename "$$skill_dir"); \
		ln -sfn "../../.agents/skills/$$skill_name" ".claude/skills/$$skill_name"; \
	done
