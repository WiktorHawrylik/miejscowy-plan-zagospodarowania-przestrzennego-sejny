"""Tests for local workflow doctor checks.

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

from pathlib import Path

from sejny_buildability.settings import AppSettings
from sejny_buildability.workflows import doctor


def test_runtime_path_check_creates_writable_directories(tmp_path: Path) -> None:
    """Doctor should provision and verify local runtime directories."""
    settings = AppSettings(data_root=tmp_path / "lakehouse", api_cache_root=tmp_path / "api-cache")

    result = doctor.build_runtime_path_check(settings)

    assert result.ok is True
    assert settings.spark_runtime_root.is_dir()
    assert settings.spark_ivy_path.is_dir()
    assert settings.api_cache_root.is_dir()


def test_wfs_check_reports_positive_hit_counts(monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """Doctor should report success when the official WFS responds with parcels."""

    class FakeClient:
        def __enter__(self) -> FakeClient:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

    monkeypatch.setattr(doctor.httpx, "Client", lambda timeout: FakeClient())
    monkeypatch.setattr(doctor, "fetch_hit_count", lambda _client, _unit_id: 12810)

    result = doctor.build_wfs_check(AppSettings(data_root=tmp_path / "lakehouse"))

    assert result.ok is True
    assert "12810" in result.detail


def test_run_doctor_collects_stubbed_results(monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """The orchestrator should preserve the order and outcomes of individual checks."""
    settings = AppSettings(data_root=tmp_path / "lakehouse", api_cache_root=tmp_path / "api-cache")
    stubbed_results = {
        "build_python_check": doctor.DoctorCheckResult("Python runtime", True, "ok"),
        "build_virtualenv_check": doctor.DoctorCheckResult("Virtual environment", True, "ok"),
        "build_java_check": doctor.DoctorCheckResult("Java runtime", True, "ok"),
        "build_python_dependency_check": doctor.DoctorCheckResult("Python dependencies", True, "ok"),
        "build_spark_config_check": doctor.DoctorCheckResult("Spark runtime config", True, "ok"),
        "build_runtime_path_check": doctor.DoctorCheckResult("Runtime paths", True, "ok"),
        "build_wfs_check": doctor.DoctorCheckResult("Official WFS", False, "offline"),
        "build_edziennik_check": doctor.DoctorCheckResult("Official eDziennik", True, "ok"),
    }

    for name, result in stubbed_results.items():
        monkeypatch.setattr(doctor, name, lambda *args, _result=result: _result)

    results = doctor.run_doctor(settings)

    assert [result.name for result in results] == [
        "Python runtime",
        "Virtual environment",
        "Java runtime",
        "Python dependencies",
        "Spark runtime config",
        "Runtime paths",
        "Official WFS",
        "Official eDziennik",
    ]
    assert results[6].ok is False
