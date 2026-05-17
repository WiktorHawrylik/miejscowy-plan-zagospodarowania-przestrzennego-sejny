"""Bronze source document registry, download, and extraction helpers.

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
import logging
import re
from collections.abc import Iterable
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import quote, urljoin

import httpx
from defusedxml import ElementTree
from pypdf import PdfReader

from sejny_buildability.models import PlanZone, SourceDocument
from sejny_buildability.settings import AppSettings, get_settings

LOGGER = logging.getLogger(__name__)
LINKED_ATTACHMENT_PATTERN = re.compile(rb"/URI\(([^)\r\n]+\.(?:gml|xml))\)")

GML_NAMESPACES = {
    "gml": "http://www.opengis.net/gml",
    "gml32": "http://www.opengis.net/gml/3.2",
    "wfs": "http://www.opengis.net/wfs",
}


def default_source_documents() -> list[SourceDocument]:
    """Return the curated official source document registry for Sejny."""
    return [
        SourceDocument(
            source_id="mpzp-gmina-sejny-2003-base",
            title="Miejscowy plan zagospodarowania przestrzennego Gminy Sejny",
            authority="Rada Gminy Sejny",
            adopted_on=date(2003, 12, 19),
            landing_page_url="https://edziennik.bialystok.uw.gov.pl/legalact/2003/2930",
            pdf_url="https://mapa.inspire-hub.pl/upload/XV_71_2003_tekst__gmina_sejny.pdf?action_type=3",
            journal_year=2003,
            journal_position=2930,
            source_state="needs_manual_enrichment",
            notes=(
                "Legacy base act referenced by later plans; PDF is sourced from the municipal Inspire Hub "
                "because the legacy eDziennik landing page does not expose a stable PDF URL."
            ),
        ),
        SourceDocument(
            source_id="mpzp-dusznica-2005",
            title="Miejscowy plan zagospodarowania przestrzennego gminy Sejny - obszar czesci wsi DUSZNICA",
            authority="Rada Gminy Sejny",
            adopted_on=date(2005, 9, 2),
            source_state="needs_manual_enrichment",
            notes="Official citation verified from later acts. Direct PDF URL is not yet captured in automation.",
        ),
        SourceDocument(
            source_id="mpzp-zaleskie-2005",
            title="Miejscowy plan zagospodarowania przestrzennego gminy Sejny - obszar czesci wsi ZALESKIE",
            authority="Rada Gminy Sejny",
            adopted_on=date(2005, 9, 2),
            source_state="needs_manual_enrichment",
            notes="Official citation verified from later acts. Direct PDF URL is not yet captured in automation.",
        ),
        SourceDocument(
            source_id="mpzp-gmina-sejny-zmiana-2011",
            title="Zmiana miejscowego planu zagospodarowania przestrzennego Gminy Sejny",
            authority="Rada Gminy Sejny",
            adopted_on=date(2011, 2, 28),
            pdf_url="https://edziennik.bialystok.uw.gov.pl/WDU_B/2011/107/1226/akt.pdf",
            journal_year=2011,
            journal_position=1226,
            supersedes_source_ids=["mpzp-gmina-sejny-2003-base"],
            source_state="ready",
            notes="Contains a consolidated text of the 2003 act with later amendments.",
        ),
        SourceDocument(
            source_id="mpzp-line-400kv-2013",
            title=(
                "MPZP dla dwutorowej, napowietrznej linii elektroenergetycznej 400 kV "
                "Elk - granica RP na terenie gminy Sejny"
            ),
            authority="Rada Gminy Sejny",
            adopted_on=date(2013, 3, 4),
            pdf_url="https://edziennik.bialystok.uw.gov.pl/GetActPdf.ashx?book=0&position=1628&year=2013",
            journal_year=2013,
            journal_position=1628,
            source_state="ready",
        ),
        SourceDocument(
            source_id="mpzp-pockuny-2013",
            title='MPZP czesci obrebu Pockuny "Pockuny - kolonia nad jeziorem Samanis"',
            authority="Rada Gminy Sejny",
            adopted_on=date(2013, 10, 29),
            pdf_url="https://edziennik.bialystok.uw.gov.pl/GetActPdf.ashx?book=0&position=3875&year=2013",
            journal_year=2013,
            journal_position=3875,
            source_state="ready",
        ),
        SourceDocument(
            source_id="mpzp-sztabinki-2013",
            title='MPZP czesci obrebu Sztabinki "Sztabinki - kolonia wschodnia nad jeziorem Sztabinki"',
            authority="Rada Gminy Sejny",
            adopted_on=date(2013, 12, 20),
            pdf_url="https://edziennik.bialystok.uw.gov.pl/GetActPdf.ashx?book=0&position=4685&year=2013",
            journal_year=2013,
            journal_position=4685,
            source_state="ready",
        ),
        SourceDocument(
            source_id="mpzp-konstantynowka-2020",
            title="MPZP części obrębu geodezyjnego Konstantynówka",
            authority="Rada Gminy Sejny",
            adopted_on=date(2020, 12, 16),
            pdf_url="https://edziennik.bialystok.uw.gov.pl/WDU_B/2020/5417/oryginal/akt.pdf",
            journal_year=2020,
            journal_position=5417,
            has_embedded_gml=True,
            source_state="ready",
        ),
        SourceDocument(
            source_id="mpzp-radziuszki-2023",
            title="MPZP części obrębu geodezyjnego Radziuszki",
            authority="Rada Gminy Sejny",
            adopted_on=date(2023, 11, 17),
            pdf_url="https://edziennik.bialystok.uw.gov.pl/WDU_B/2023/5929/oryginal/akt.pdf",
            journal_year=2023,
            journal_position=5929,
            has_embedded_gml=True,
            source_state="ready",
        ),
        SourceDocument(
            source_id="mpzp-klejwy-2025",
            title="MPZP części obrębu geodezyjnego Klejwy",
            authority="Rada Gminy Sejny",
            adopted_on=date(2025, 11, 21),
            pdf_url="https://edziennik.bialystok.uw.gov.pl/WDU_B/2025/4804/oryginal/akt.pdf",
            journal_year=2025,
            journal_position=4804,
            has_embedded_gml=True,
            source_state="ready",
        ),
    ]


def write_source_registry(registry: Iterable[SourceDocument], *, output_path: Path) -> Path:
    """Persist a source registry snapshot as newline-delimited JSON."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        for document in registry:
            handle.write(document.model_dump_json())
            handle.write("\n")
    return output_path


def export_source_registry(settings: AppSettings, *, output_path: Path | None = None) -> Path:
    """Write the curated source document registry to bronze storage."""
    target_path = output_path or settings.bronze_source_registry_path
    return write_source_registry(default_source_documents(), output_path=target_path)


def download_source_documents(settings: AppSettings, *, registry: Iterable[SourceDocument] | None = None) -> list[Path]:
    """Download PDFs and extract text and GML attachments where possible."""
    downloaded_paths: list[Path] = []
    source_documents = list(registry or default_source_documents())
    updated_documents: list[SourceDocument] = []
    target_root = settings.bronze_root / "source_documents" / "artifacts"
    target_root.mkdir(parents=True, exist_ok=True)

    with httpx.Client(timeout=60.0) as client:
        for document in source_documents:
            if document.pdf_url is None:
                updated_documents.append(
                    document.model_copy(
                        update={
                            "text_extraction_status": "skipped",
                            "attachment_extraction_status": "skipped",
                            "plan_zone_normalization_status": "manual_review",
                            "fallback_reason": document.notes
                            or "Official PDF URL still requires manual enrichment before automation can continue.",
                        }
                    )
                )
                continue
            pdf_response = client.get(str(document.pdf_url))
            pdf_response.raise_for_status()
            document_root = target_root / document.source_id
            document_root.mkdir(parents=True, exist_ok=True)

            pdf_path = document_root / "document.pdf"
            pdf_path.write_bytes(pdf_response.content)
            downloaded_paths.append(pdf_path)

            text_path = document_root / "document.txt"
            extracted_text, text_status, text_reason = extract_text_artifact(
                pdf_response.content,
                source_document=document,
            )
            text_path.write_text(extracted_text, encoding="utf-8")

            attachment_map = collect_plan_attachments(
                client,
                pdf_response.content,
                source_document=document,
            )
            attachment_status = (
                "succeeded" if attachment_map else ("failed" if document.has_embedded_gml else "skipped")
            )
            attachment_reason = None
            if not attachment_map:
                attachment_reason = (
                    "No machine-readable attachments were extracted from the official PDF."
                    if document.has_embedded_gml
                    else "Document does not publish machine-readable attachments."
                )

            plan_zone_status = "skipped"
            fallback_reason = text_reason or attachment_reason
            if document.has_embedded_gml:
                plan_zone_status = "manual_review"
                if fallback_reason is None:
                    fallback_reason = "Expected a machine-readable GML attachment but none could be normalized."

            normalized_status, normalized_reason = normalize_gml_attachments(
                attachment_map,
                settings=settings,
                source_document=document,
            )
            if normalized_status != "skipped":
                plan_zone_status = normalized_status
                fallback_reason = normalized_reason

            updated_documents.append(
                document.model_copy(
                    update={
                        "text_extraction_status": text_status,
                        "attachment_extraction_status": attachment_status,
                        "plan_zone_normalization_status": plan_zone_status,
                        "fallback_reason": fallback_reason,
                    }
                )
            )

    write_source_registry(updated_documents, output_path=settings.bronze_source_registry_path)

    return downloaded_paths


def extract_text_from_pdf_bytes(pdf_bytes: bytes) -> str:
    """Extract concatenated text from a PDF document."""
    reader = PdfReader(BytesIO(pdf_bytes))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def extract_text_artifact(
    pdf_bytes: bytes,
    *,
    source_document: SourceDocument,
) -> tuple[str, str, str | None]:
    """Extract PDF text together with a machine-readable status."""
    try:
        return extract_text_from_pdf_bytes(pdf_bytes), "succeeded", None
    except Exception as exc:  # pragma: no cover - exercised via monkeypatched regression test
        LOGGER.warning(
            "Skipping text extraction for %s because PDF parsing failed: %s",
            source_document.source_id,
            exc,
        )
        return "", "failed", str(exc)


def safe_extract_text_from_pdf_bytes(pdf_bytes: bytes, *, source_document: SourceDocument) -> str:
    """Best-effort text extraction for official PDFs.

    Some eDziennik PDFs contain malformed XRef structures that cause `pypdf`
    to raise during reader initialization. The bronze ingest should still
    persist the PDF artifact and continue with the remaining documents.
    """
    text, _status, _reason = extract_text_artifact(pdf_bytes, source_document=source_document)
    return text


def extract_pdf_attachments(pdf_bytes: bytes) -> dict[str, list[bytes]]:
    """Extract embedded attachments from a PDF reader using best-effort APIs."""
    reader = PdfReader(BytesIO(pdf_bytes))
    attachment_map: dict[str, list[bytes]] = {}
    attachments = getattr(reader, "attachments", None)
    if isinstance(attachments, dict):
        for name, payload in attachments.items():
            if isinstance(payload, list):
                attachment_map[name] = [ensure_bytes(item) for item in payload]
            else:
                attachment_map[name] = [ensure_bytes(payload)]
        return attachment_map

    attachment_list = getattr(reader, "attachment_list", None)
    if attachment_list is None:
        return attachment_map

    for attachment in attachment_list:
        attachment_map.setdefault(str(attachment.name), []).append(ensure_bytes(attachment.content))
    return attachment_map


def safe_extract_pdf_attachments(pdf_bytes: bytes, *, source_document: SourceDocument) -> dict[str, list[bytes]]:
    """Best-effort attachment extraction for official PDFs."""
    try:
        return extract_pdf_attachments(pdf_bytes)
    except Exception as exc:  # pragma: no cover - exercised via monkeypatched regression test
        LOGGER.warning(
            "Skipping attachment extraction for %s because PDF parsing failed: %s",
            source_document.source_id,
            exc,
        )
        return {}


def extract_linked_attachment_names_from_pdf(pdf_bytes: bytes) -> list[str]:
    """Extract relative linked attachment names referenced by PDF annotations."""
    attachment_names = {
        match.group(1).decode("latin-1").strip() for match in LINKED_ATTACHMENT_PATTERN.finditer(pdf_bytes)
    }
    return sorted(name for name in attachment_names if name)


def download_linked_plan_attachments(
    client: httpx.Client,
    pdf_bytes: bytes,
    *,
    source_document: SourceDocument,
) -> dict[str, list[bytes]]:
    """Download sibling GML/XML files linked from an official PDF."""
    if source_document.pdf_url is None:
        return {}

    attachment_map: dict[str, list[bytes]] = {}
    base_url = f"{str(source_document.pdf_url).rsplit('/', maxsplit=1)[0]}/"
    for attachment_name in extract_linked_attachment_names_from_pdf(pdf_bytes):
        attachment_url = urljoin(base_url, quote(attachment_name))
        try:
            response = client.get(attachment_url)
            response.raise_for_status()
        except Exception as exc:  # pragma: no cover - depends on remote source availability
            LOGGER.warning(
                "Skipping linked attachment download for %s (%s) because HTTP fetch failed: %s",
                source_document.source_id,
                attachment_name,
                exc,
            )
            continue
        attachment_map[attachment_name] = [response.content]
    return attachment_map


def collect_plan_attachments(
    client: httpx.Client,
    pdf_bytes: bytes,
    *,
    source_document: SourceDocument,
) -> dict[str, list[bytes]]:
    """Collect plan attachments from embedded files first, then linked companions."""
    attachment_map = safe_extract_pdf_attachments(pdf_bytes, source_document=source_document)
    if attachment_map:
        return attachment_map
    return download_linked_plan_attachments(
        client,
        pdf_bytes,
        source_document=source_document,
    )


def count_jsonl_records(path: Path) -> int:
    """Count newline-delimited JSON records in a file if it exists."""
    if not path.exists():
        return 0
    with path.open("r", encoding="utf-8") as handle:
        return sum(1 for line in handle if line.strip())


def normalize_gml_attachments(
    attachment_map: dict[str, list[bytes]],
    *,
    settings: AppSettings,
    source_document: SourceDocument,
) -> tuple[str, str | None]:
    """Persist GML attachments and summarize plan-zone normalization status."""
    plan_zone_status = "skipped"
    fallback_reason: str | None = None
    for name, payloads in attachment_map.items():
        attachment_path = settings.bronze_root / "source_documents" / "artifacts" / source_document.source_id / name
        attachment_path.write_bytes(payloads[0])
        if not name.lower().endswith(".gml"):
            continue
        zone_output = settings.bronze_root / "plan_zones" / f"{source_document.source_id}.jsonl"
        try:
            persist_plan_zone_records(payloads[0], source_document=source_document, output_path=zone_output)
        except Exception as exc:  # pragma: no cover - depends on source-specific GML defects
            LOGGER.warning(
                "Skipping plan-zone normalization for %s (%s) because GML parsing failed: %s",
                source_document.source_id,
                name,
                exc,
            )
            plan_zone_status = "manual_review"
            fallback_reason = str(exc)
            continue
        zone_record_count = count_jsonl_records(zone_output)
        if zone_record_count > 0:
            plan_zone_status = "normalized"
            fallback_reason = None
            continue
        plan_zone_status = "manual_review"
        fallback_reason = (
            f"GML attachment {name} did not yield parcel-ready zone records and still requires manual review."
        )
    return plan_zone_status, fallback_reason


def ensure_bytes(payload: Any) -> bytes:
    """Normalize a PDF attachment payload to bytes."""
    if isinstance(payload, bytes):
        return payload
    if isinstance(payload, bytearray):
        return bytes(payload)
    raise TypeError(f"Unsupported attachment payload type: {type(payload).__name__}")


def persist_plan_zone_records(
    gml_bytes: bytes,
    *,
    source_document: SourceDocument,
    output_path: Path,
) -> Path:
    """Parse a plan GML attachment and persist JSONL plan zones."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    plan_zones = parse_plan_zone_records(gml_bytes, source_document=source_document)
    with output_path.open("w", encoding="utf-8") as handle:
        for plan_zone in plan_zones:
            handle.write(plan_zone.model_dump_json())
            handle.write("\n")
    return output_path


def parse_plan_zone_records(gml_bytes: bytes, *, source_document: SourceDocument) -> list[PlanZone]:
    """Parse a GML attachment into raw plan zone records.

    The GML structures published with eDziennik attachments vary between acts.
    This parser intentionally extracts the stable minimum contract: feature id,
    zone symbol candidates, optional land-use labels, and polygon geometry.
    """
    root = ElementTree.fromstring(gml_bytes)
    feature_elements = list(iter_feature_elements(root))
    plan_id = source_document.source_id
    zones: list[PlanZone] = []
    for index, feature in enumerate(feature_elements, start=1):
        fields = extract_feature_fields(feature)
        if not is_plan_zone_feature(feature, fields):
            continue
        geometry_wkt = extract_feature_geometry_wkt(feature)
        zone_symbol = fields.get("oznaczenie") or fields.get("symbol") or fields.get("symbolterenu")
        if zone_symbol is None:
            zone_symbol = f"{plan_id}-zone-{index}"
        zones.append(
            PlanZone(
                plan_id=plan_id,
                source_document_id=source_document.source_id,
                zone_id=f"{plan_id}:{zone_symbol}",
                zone_symbol=zone_symbol,
                zone_name=fields.get("nazwa") or fields.get("name"),
                land_use=fields.get("przeznaczenie") or fields.get("funkcja") or fields.get("opis"),
                rule_summary=None,
                geometry_wkt=geometry_wkt,
            )
        )
    if not zones:
        LOGGER.warning(
            "No zone-like features were found in GML attachment for %s; "
            "keeping attachment but skipping plan zone extraction.",
            source_document.source_id,
        )
    return zones


def iter_feature_elements(root: ElementTree.Element) -> Iterable[ElementTree.Element]:
    """Yield likely feature elements from a GML tree."""
    for member_path in (
        ".//{http://www.opengis.net/wfs/2.0}member",
        ".//{http://www.opengis.net/wfs}member",
        ".//{http://www.opengis.net/gml}featureMember",
        ".//{http://www.opengis.net/gml/3.2}featureMember",
    ):
        members = list(root.findall(member_path))
        if members:
            for member in members:
                for child in list(member):
                    yield child
            return
    for child in list(root):
        if list(child):
            yield child


def extract_feature_fields(feature: ElementTree.Element) -> dict[str, str]:
    """Extract scalar child fields from a feature element."""
    fields: dict[str, str] = {}
    for child in feature:
        if list(child):
            continue
        text = child.text.strip() if child.text else ""
        if not text:
            continue
        fields[local_name(child.tag).lower()] = text
    return fields


def is_plan_zone_feature(feature: ElementTree.Element, fields: dict[str, str]) -> bool:
    """Return whether a feature element looks like a zoning area definition."""
    local_tag = local_name(feature.tag).lower()
    if any(key in fields for key in ("oznaczenie", "symbol", "symbolterenu", "przeznaczenie", "funkcja")):
        return True
    return any(token in local_tag for token in ("zone", "stref", "teren"))


def extract_feature_geometry_wkt(feature: ElementTree.Element) -> str:
    """Extract the first polygon-like geometry from a feature."""
    pos_list_element = feature.find(".//{http://www.opengis.net/gml/3.2}posList")
    if pos_list_element is None:
        pos_list_element = feature.find(".//{http://www.opengis.net/gml}posList")
    if pos_list_element is None or not pos_list_element.text:
        raise ValueError("Plan GML feature does not contain a polygon posList.")
    coordinates = parse_gml_pos_list(pos_list_element.text)
    if coordinates[0] != coordinates[-1]:
        coordinates.append(coordinates[0])
    coordinate_text = ", ".join(f"{x:.8f} {y:.8f}" for x, y in coordinates)
    return f"POLYGON (({coordinate_text}))"


def parse_gml_pos_list(pos_list_text: str) -> list[tuple[float, float]]:
    """Parse a GML posList string into coordinate tuples."""
    ordinates = [float(token) for token in pos_list_text.split()]
    if len(ordinates) % 2 != 0:
        raise ValueError("GML posList must contain an even number of ordinates.")
    return [(ordinates[index], ordinates[index + 1]) for index in range(0, len(ordinates), 2)]


def local_name(tag: str) -> str:
    """Return the local portion of an XML tag."""
    return tag.rsplit("}", maxsplit=1)[-1]


def main() -> None:
    """CLI entrypoint for registry export and source downloads."""
    parser = argparse.ArgumentParser(description="Prepare official source document artifacts.")
    parser.add_argument(
        "--download",
        action="store_true",
        help="Also download PDFs and extract text / GML attachments.",
    )
    args = parser.parse_args()

    settings = get_settings()
    registry_path = export_source_registry(settings)
    print(f"Exported source registry to {registry_path}")
    if args.download:
        downloaded = download_source_documents(settings)
        print(f"Downloaded {len(downloaded)} PDF artifacts.")


if __name__ == "__main__":
    main()
