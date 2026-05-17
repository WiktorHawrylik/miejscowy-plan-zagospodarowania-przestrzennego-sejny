"""Preflight checks for the local Sejny buildability workflow.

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
import importlib.util
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import httpx

from sejny_buildability.settings import AppSettings, get_settings
from sejny_buildability.spark.bronze.parcels import fetch_hit_count
from sejny_buildability.spark.bronze.source_documents import default_source_documents
from sejny_buildability.spark.session import resolve_python_executable

JAVA_VERSION_PATTERN = re.compile(r'"(?P<version>\d+(?:\.\d+){0,2})"')


@dataclass(frozen=True)
class DoctorCheckResult:
    """Single preflight check outcome."""

    name: str
    ok: bool
    detail: str


def build_python_check() -> DoctorCheckResult:
    """Confirm that the active interpreter uses Python 3.10."""
    if sys.version_info[:2] == (3, 10):
        return DoctorCheckResult("Python runtime", True, f"Using Python {sys.version.split()[0]}.")
    return DoctorCheckResult(
        "Python runtime",
        False,
        f"Expected Python 3.10 but found {sys.version.split()[0]}. Run `uv python install 3.10` and `uv sync`.",
    )


def build_virtualenv_check() -> DoctorCheckResult:
    """Confirm that the command runs from the repository virtual environment."""
    expected_python = Path(".venv/bin/python").resolve()
    current_python = Path(sys.executable).resolve()
    if expected_python.exists() and current_python == expected_python:
        return DoctorCheckResult("Virtual environment", True, f"Using repository interpreter {current_python}.")
    return DoctorCheckResult(
        "Virtual environment",
        False,
        "The active interpreter is not .venv/bin/python. Re-run the command through `make` or `./.venv/bin/python`.",
    )


def build_java_check() -> DoctorCheckResult:
    """Confirm that Java 11 is installed and on PATH."""
    java_executable = shutil.which("java")
    if java_executable is None:
        return DoctorCheckResult("Java runtime", False, "Java is not available on PATH. Install Java 11.")
    result = subprocess.run(  # noqa: S603 - validated executable path from shutil.which("java")
        [java_executable, "-version"],
        capture_output=True,
        text=True,
        check=False,
    )
    output = result.stderr or result.stdout
    match = JAVA_VERSION_PATTERN.search(output)
    if result.returncode == 0 and match and match.group("version").startswith("11"):
        return DoctorCheckResult("Java runtime", True, f"Using Java {match.group('version')}.")
    return DoctorCheckResult(
        "Java runtime",
        False,
        f"Expected Java 11 but received: {output.splitlines()[0] if output else 'unknown java output'}.",
    )


def build_python_dependency_check() -> DoctorCheckResult:
    """Confirm that core runtime dependencies are installed."""
    required_modules = ("pyspark", "sedona", "fastapi", "httpx")
    missing_modules = [name for name in required_modules if importlib.util.find_spec(name) is None]
    if not missing_modules:
        return DoctorCheckResult("Python dependencies", True, "PySpark, Sedona, FastAPI, and HTTPX are importable.")
    return DoctorCheckResult(
        "Python dependencies",
        False,
        f"Missing required modules: {', '.join(missing_modules)}. Run `uv sync --extra dev --extra docs`.",
    )


def build_spark_config_check(settings: AppSettings) -> DoctorCheckResult:
    """Confirm that Spark runtime configuration is internally consistent."""
    resolved_python = resolve_python_executable()
    expected_python = str(Path(sys.executable).resolve())
    jar_packages = settings.spark.jar_packages
    if resolved_python != expected_python:
        return DoctorCheckResult(
            "Spark runtime config",
            False,
            "Spark worker interpreter does not match the active Python executable.",
        )
    if settings.spark.sedona_package not in jar_packages or settings.spark.geotools_package not in jar_packages:
        return DoctorCheckResult(
            "Spark runtime config",
            False,
            "Sedona or GeoTools package coordinates are missing from Spark jar configuration.",
        )
    return DoctorCheckResult(
        "Spark runtime config",
        True,
        f"Spark uses {resolved_python} with local Ivy cache at {settings.spark_ivy_path}.",
    )


def build_runtime_path_check(settings: AppSettings) -> DoctorCheckResult:
    """Confirm that local runtime/cache directories are writable."""
    probe_root = settings.spark_runtime_root
    probe_root.mkdir(parents=True, exist_ok=True)
    settings.spark_ivy_path.mkdir(parents=True, exist_ok=True)
    settings.api_cache_root.mkdir(parents=True, exist_ok=True)
    probe_path = probe_root / ".doctor-write-test"
    probe_path.write_text("ok", encoding="utf-8")
    probe_path.unlink()
    return DoctorCheckResult(
        "Runtime paths",
        True,
        f"Verified writable runtime paths under {settings.data_root} and {settings.api_cache_root}.",
    )


def build_wfs_check(settings: AppSettings) -> DoctorCheckResult:
    """Confirm that the official WFS endpoint is reachable and non-empty."""
    with httpx.Client(timeout=30.0) as client:
        matched = fetch_hit_count(client, settings.default_unit_id)
    if matched <= 0:
        return DoctorCheckResult(
            "Official WFS",
            False,
            f"The official WFS returned {matched} parcels for unit {settings.default_unit_id}.",
        )
    return DoctorCheckResult(
        "Official WFS",
        True,
        f"The official WFS returned {matched} parcels for unit {settings.default_unit_id}.",
    )


def build_edziennik_check() -> DoctorCheckResult:
    """Confirm that the official eDziennik source remains reachable."""
    sample_document = next(
        document
        for document in default_source_documents()
        if document.pdf_url is not None and document.source_state == "ready"
    )
    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        response = client.get(
            str(sample_document.pdf_url),
            headers={"Range": "bytes=0-0"},
        )
        response.raise_for_status()
    return DoctorCheckResult(
        "Official eDziennik",
        True,
        f"Reached sample source document {sample_document.source_id} at {sample_document.pdf_url}.",
    )


def run_doctor(settings: AppSettings) -> list[DoctorCheckResult]:
    """Run all local preflight checks and collect their results."""
    checks = [
        build_python_check,
        build_virtualenv_check,
        build_java_check,
        build_python_dependency_check,
        lambda: build_spark_config_check(settings),
        lambda: build_runtime_path_check(settings),
        lambda: build_wfs_check(settings),
        build_edziennik_check,
    ]

    results: list[DoctorCheckResult] = []
    for check in checks:
        try:
            results.append(check())
        except Exception as exc:  # pragma: no cover - exercised through unit-level monkeypatches
            check_name = getattr(check, "__name__", "doctor_check").replace("build_", "").replace("_", " ")
            results.append(DoctorCheckResult(check_name.title(), False, str(exc)))
    return results


def print_report(results: list[DoctorCheckResult]) -> None:
    """Render a human-readable report to stdout."""
    for result in results:
        prefix = "[OK]" if result.ok else "[FAIL]"
        print(f"{prefix} {result.name}: {result.detail}")


def main() -> None:
    """CLI entrypoint for local workflow preflight checks."""
    parser = argparse.ArgumentParser(description="Run local Sejny workflow preflight checks.")
    parser.parse_args()

    results = run_doctor(get_settings())
    print_report(results)
    if not all(result.ok for result in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
