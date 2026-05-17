"""Tests for bronze source document helpers.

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

import json
import logging
from datetime import date
from io import BytesIO
from pathlib import Path

import pytest
from defusedxml import ElementTree
from pypdf import PdfWriter

from sejny_buildability.models import SourceDocument
from sejny_buildability.settings import AppSettings
from sejny_buildability.spark.bronze import source_documents
from sejny_buildability.spark.bronze.source_documents import (
    collect_plan_attachments,
    default_source_documents,
    ensure_bytes,
    export_source_registry,
    extract_linked_attachment_names_from_pdf,
    extract_pdf_attachments,
    extract_text_from_pdf_bytes,
    is_plan_zone_feature,
    parse_gml_pos_list,
    parse_plan_zone_records,
)


def test_extract_pdf_attachments_reads_embedded_gml() -> None:
    """The attachment extractor should return embedded files from a PDF."""
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.add_attachment("zones.gml", b"<root />")
    buffer = BytesIO()
    writer.write(buffer)

    attachments = extract_pdf_attachments(buffer.getvalue())

    assert attachments["zones.gml"] == [b"<root />"]
    assert extract_text_from_pdf_bytes(buffer.getvalue()) == ""


def test_parse_plan_zone_records_extracts_minimum_zone_contract() -> None:
    """GML attachments should produce plan zones with geometry and symbol."""
    gml_text = b"""
    <wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs"
                           xmlns:gml="http://www.opengis.net/gml/3.2"
                           xmlns:app="http://example.com/app">
      <wfs:member>
        <app:zone>
          <app:oznaczenie>MN</app:oznaczenie>
          <app:nazwa>Zabudowa jednorodzinna</app:nazwa>
          <app:przeznaczenie>Mieszkaniowa</app:przeznaczenie>
          <app:geom>
            <gml:Polygon>
              <gml:exterior>
                <gml:LinearRing>
                  <gml:posList>23.0 54.0 23.1 54.0 23.1 54.1 23.0 54.1 23.0 54.0</gml:posList>
                </gml:LinearRing>
              </gml:exterior>
            </gml:Polygon>
          </app:geom>
        </app:zone>
      </wfs:member>
    </wfs:FeatureCollection>
    """

    document = SourceDocument(
        source_id="mpzp-test",
        title="Test plan",
        authority="Rada Gminy Sejny",
        adopted_on=date(2026, 4, 22),
        source_state="ready",
    )

    zones = parse_plan_zone_records(gml_text, source_document=document)

    assert len(zones) == 1
    assert zones[0].zone_symbol == "MN"
    assert zones[0].land_use == "Mieszkaniowa"
    assert zones[0].geometry_wkt.startswith("POLYGON ((")


def test_parse_plan_zone_records_supports_wfs_2_members() -> None:
    """Official APP GML attachments use WFS 2.0 member elements."""
    gml_text = b"""
    <wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0"
                           xmlns:gml="http://www.opengis.net/gml/3.2"
                           xmlns:app="http://example.com/app">
      <wfs:member>
        <app:teren>
          <app:symbolTerenu>U</app:symbolTerenu>
          <app:funkcja>Uslugowa</app:funkcja>
          <app:geom>
            <gml:Polygon>
              <gml:exterior>
                <gml:LinearRing>
                  <gml:posList>23.0 54.0 23.2 54.0 23.2 54.2 23.0 54.2 23.0 54.0</gml:posList>
                </gml:LinearRing>
              </gml:exterior>
            </gml:Polygon>
          </app:geom>
        </app:teren>
      </wfs:member>
    </wfs:FeatureCollection>
    """
    document = SourceDocument(
        source_id="mpzp-wfs2",
        title="WFS 2 plan",
        authority="Rada Gminy Sejny",
        adopted_on=date(2026, 4, 22),
        source_state="ready",
    )

    zones = parse_plan_zone_records(gml_text, source_document=document)

    assert len(zones) == 1
    assert zones[0].zone_symbol == "U"
    assert zones[0].land_use == "Uslugowa"


def test_parse_plan_zone_records_skips_metadata_gml_members(caplog) -> None:  # type: ignore[no-untyped-def]
    """Metadata-only GML attachments should not be misclassified as plan zones."""
    gml_text = b"""
    <wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs"
                           xmlns:gml="http://www.opengis.net/gml/3.2"
                           xmlns:app="https://www.gov.pl/static/zagospodarowanieprzestrzenne/schemas/app/1.0">
      <wfs:member>
        <app:AktPlanowaniaPrzestrzennego>
          <app:tytul>Konstantynowka</app:tytul>
          <app:zasiegPrzestrzenny>
            <gml:MultiSurface>
              <gml:surfaceMember>
                <gml:Polygon>
                  <gml:exterior>
                    <gml:LinearRing>
                      <gml:posList>23.0 54.0 23.1 54.0 23.1 54.1 23.0 54.1 23.0 54.0</gml:posList>
                    </gml:LinearRing>
                  </gml:exterior>
                </gml:Polygon>
              </gml:surfaceMember>
            </gml:MultiSurface>
          </app:zasiegPrzestrzenny>
        </app:AktPlanowaniaPrzestrzennego>
      </wfs:member>
    </wfs:FeatureCollection>
    """

    document = SourceDocument(
        source_id="mpzp-konstantynowka-2020",
        title="Konstantynowka",
        authority="Rada Gminy Sejny",
        adopted_on=date(2020, 12, 16),
        source_state="ready",
    )

    zones = parse_plan_zone_records(gml_text, source_document=document)

    assert zones == []
    assert "No zone-like features were found in GML attachment" in caplog.text


def test_source_registry_helpers_cover_bytes_and_export(tmp_path: Path) -> None:
    """Registry export and low-level helpers should preserve the official catalog."""
    settings = AppSettings(data_root=tmp_path / "lakehouse")

    registry_path = export_source_registry(settings)
    registry_lines = registry_path.read_text(encoding="utf-8").splitlines()
    legacy_document = next(
        document for document in default_source_documents() if document.source_id == "mpzp-gmina-sejny-2003-base"
    )

    assert len(default_source_documents()) == len(registry_lines)
    assert legacy_document.pdf_url is not None
    assert str(legacy_document.pdf_url).endswith("XV_71_2003_tekst__gmina_sejny.pdf?action_type=3")
    assert ensure_bytes(b"abc") == b"abc"
    assert ensure_bytes(bytearray(b"abc")) == b"abc"
    assert parse_gml_pos_list("23.0 54.0 23.1 54.1") == [(23.0, 54.0), (23.1, 54.1)]
    with pytest.raises(TypeError):
        ensure_bytes("abc")
    with pytest.raises(ValueError):
        parse_gml_pos_list("23.0 54.0 23.1")


def test_is_plan_zone_feature_requires_zone_semantics() -> None:
    """The parser should distinguish real zoning features from plan metadata."""
    zone_like_fields = {"oznaczenie": "MN", "nazwa": "Housing"}
    metadata_fields = {"tytul": "Konstantynowka"}

    zone_feature = ElementTree.fromstring(b"<app:strefa xmlns:app='urn:test' />")
    assert is_plan_zone_feature(zone_feature, zone_like_fields) is True
    assert (
        is_plan_zone_feature(
            ElementTree.fromstring(b"<app:AktPlanowaniaPrzestrzennego xmlns:app='urn:test' />"),
            metadata_fields,
        )
        is False
    )


def test_extract_linked_attachment_names_from_pdf_reads_relative_gml_uris() -> None:
    """Relative GML/XML links should be discoverable even without valid PDF xrefs."""
    pdf_bytes = b"""
    10 0 obj
    <</Type/Annot/A<</S/URI/URI(Zalacznik4.gml)>> >>
    endobj
    11 0 obj
    <</Type/Annot/A<</S/URI/URI(zalacznik-opis.xml)>> >>
    endobj
    """

    names = extract_linked_attachment_names_from_pdf(pdf_bytes)

    assert names == ["Zalacznik4.gml", "zalacznik-opis.xml"]


def test_download_source_documents_writes_pdf_text_and_attachments(monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """The bronze downloader should persist PDFs, extracted text, and GML attachments."""

    class FakeResponse:
        def __init__(self, content: bytes) -> None:
            self.content = content

        def raise_for_status(self) -> None:
            """Mirror a successful HTTP response."""

    class FakeClient:
        def __enter__(self) -> FakeClient:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def get(self, _url: str) -> FakeResponse:
            return FakeResponse(b"%PDF-1.7 mock")

    persisted_outputs: list[Path] = []
    document = SourceDocument(
        source_id="mpzp-test-download",
        title="Test download",
        authority="Rada Gminy Sejny",
        adopted_on=date(2026, 4, 22),
        pdf_url="https://example.invalid/test.pdf",
        has_embedded_gml=True,
        source_state="ready",
    )
    settings = AppSettings(data_root=tmp_path / "lakehouse")

    monkeypatch.setattr(source_documents.httpx, "Client", lambda timeout: FakeClient())
    monkeypatch.setattr(source_documents, "extract_text_from_pdf_bytes", lambda _pdf_bytes: "parsed text")
    monkeypatch.setattr(
        source_documents,
        "extract_pdf_attachments",
        lambda _pdf_bytes: {"zones.gml": [b"<root />"], "appendix.txt": [b"hello"]},
    )

    def fake_persist_plan_zone_records(
        gml_bytes: bytes,
        *,
        source_document: SourceDocument,
        output_path: Path,
    ) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(gml_bytes.decode("utf-8"), encoding="utf-8")
        persisted_outputs.append(output_path)
        return output_path

    monkeypatch.setattr(source_documents, "persist_plan_zone_records", fake_persist_plan_zone_records)

    downloaded = source_documents.download_source_documents(settings, registry=[document])
    artifact_root = settings.bronze_root / "source_documents" / "artifacts" / document.source_id

    assert downloaded == [artifact_root / "document.pdf"]
    assert (artifact_root / "document.pdf").read_bytes() == b"%PDF-1.7 mock"
    assert (artifact_root / "document.txt").read_text(encoding="utf-8") == "parsed text"
    assert (artifact_root / "appendix.txt").read_bytes() == b"hello"
    assert persisted_outputs == [settings.bronze_root / "plan_zones" / f"{document.source_id}.jsonl"]

    registry_record = json.loads(settings.bronze_source_registry_path.read_text(encoding="utf-8").splitlines()[0])
    assert registry_record["text_extraction_status"] == "succeeded"
    assert registry_record["attachment_extraction_status"] == "succeeded"
    assert registry_record["plan_zone_normalization_status"] == "normalized"
    assert registry_record["fallback_reason"] is None


def test_collect_plan_attachments_downloads_linked_gml_when_pdf_parser_fails() -> None:
    """Linked sibling attachments should be fetched when embedded extraction is unavailable."""

    class FakeResponse:
        def __init__(self, content: bytes) -> None:
            self.content = content

        def raise_for_status(self) -> None:
            """Mirror a successful HTTP response."""

    class FakeClient:
        def __init__(self) -> None:
            self.urls: list[str] = []

        def get(self, url: str) -> FakeResponse:
            self.urls.append(url)
            return FakeResponse(b"<root />")

    document = SourceDocument(
        source_id="mpzp-konstantynowka-2020",
        title="Konstantynowka",
        authority="Rada Gminy Sejny",
        adopted_on=date(2020, 12, 16),
        pdf_url="https://edziennik.bialystok.uw.gov.pl/WDU_B/2020/5417/oryginal/akt.pdf",
        has_embedded_gml=True,
        source_state="ready",
    )
    client = FakeClient()
    pdf_bytes = b"<</Type/Annot/A<</S/URI/URI(Zalacznik4.gml)>> >>"

    attachments = collect_plan_attachments(client, pdf_bytes, source_document=document)

    assert attachments == {"Zalacznik4.gml": [b"<root />"]}
    assert client.urls == ["https://edziennik.bialystok.uw.gov.pl/WDU_B/2020/5417/oryginal/Zalacznik4.gml"]


def test_download_source_documents_survives_pdf_parser_errors(  # type: ignore[no-untyped-def]
    monkeypatch,
    tmp_path: Path,
    caplog,
) -> None:
    """Bronze download should keep the PDF even when `pypdf` cannot parse it."""

    class FakeResponse:
        def __init__(self, content: bytes) -> None:
            self.content = content

        def raise_for_status(self) -> None:
            """Mirror a successful HTTP response."""

    class FakeClient:
        def __enter__(self) -> FakeClient:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def get(self, _url: str) -> FakeResponse:
            return FakeResponse(b"%PDF-1.7 mock")

    document = SourceDocument(
        source_id="mpzp-broken-pdf",
        title="Broken PDF",
        authority="Rada Gminy Sejny",
        adopted_on=date(2026, 4, 22),
        pdf_url="https://example.invalid/broken.pdf",
        has_embedded_gml=True,
        source_state="ready",
    )
    settings = AppSettings(data_root=tmp_path / "lakehouse")
    caplog.set_level(logging.WARNING)
    pdf_bytes = b"%PDF-1.7\n<</Type/Annot/A<</S/URI/URI(Zalacznik4.gml)>> >>"

    monkeypatch.setattr(source_documents.httpx, "Client", lambda timeout: FakeClient())
    monkeypatch.setattr(
        source_documents,
        "extract_text_from_pdf_bytes",
        lambda _pdf_bytes: (_ for _ in ()).throw(TypeError("'NumberObject' object is not subscriptable")),
    )
    monkeypatch.setattr(
        source_documents,
        "extract_pdf_attachments",
        lambda _pdf_bytes: (_ for _ in ()).throw(TypeError("'NumberObject' object is not subscriptable")),
    )
    original_get = FakeClient.get

    def fake_get(self: FakeClient, url: str) -> FakeResponse:
        if url.endswith("broken.pdf"):
            return FakeResponse(pdf_bytes)
        if url.endswith("Zalacznik4.gml"):
            return FakeResponse(b"<root />")
        return original_get(self, url)

    monkeypatch.setattr(FakeClient, "get", fake_get)

    downloaded = source_documents.download_source_documents(settings, registry=[document])
    artifact_root = settings.bronze_root / "source_documents" / "artifacts" / document.source_id

    assert downloaded == [artifact_root / "document.pdf"]
    assert (artifact_root / "document.pdf").read_bytes() == pdf_bytes
    assert (artifact_root / "document.txt").read_text(encoding="utf-8") == ""
    assert (artifact_root / "Zalacznik4.gml").read_bytes() == b"<root />"
    assert "Skipping text extraction for mpzp-broken-pdf" in caplog.text
    assert "Skipping attachment extraction for mpzp-broken-pdf" in caplog.text
    registry_record = json.loads(settings.bronze_source_registry_path.read_text(encoding="utf-8").splitlines()[0])
    assert registry_record["text_extraction_status"] == "failed"
    assert registry_record["attachment_extraction_status"] == "succeeded"
    assert registry_record["plan_zone_normalization_status"] == "manual_review"


def test_download_source_documents_marks_manual_only_documents_in_registry(tmp_path: Path) -> None:
    """Registry snapshots should preserve explicit manual-review states for non-downloadable acts."""
    document = SourceDocument(
        source_id="legacy-manual-only",
        title="Legacy",
        authority="Rada Gminy Sejny",
        adopted_on=date(2003, 12, 19),
        source_state="needs_manual_enrichment",
        notes="Direct PDF URL still requires manual enrichment.",
    )
    settings = AppSettings(data_root=tmp_path / "lakehouse")

    downloaded = source_documents.download_source_documents(settings, registry=[document])

    assert downloaded == []
    registry_record = json.loads(settings.bronze_source_registry_path.read_text(encoding="utf-8").splitlines()[0])
    assert registry_record["text_extraction_status"] == "skipped"
    assert registry_record["attachment_extraction_status"] == "skipped"
    assert registry_record["plan_zone_normalization_status"] == "manual_review"
    assert registry_record["fallback_reason"] == "Direct PDF URL still requires manual enrichment."
