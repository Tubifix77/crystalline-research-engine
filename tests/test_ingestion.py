import hashlib

import pytest
from io import BytesIO
from pypdf import PdfWriter

import cre.ingestion as ingestion

from cre.ingestion import IngestionError, ingest_bytes, ingest_file
from cre.source_store import SQLiteSourceStore


def test_text_ingestion_creates_stable_passages_with_exact_offsets():
    raw = b"First paragraph.\n\nSecond paragraph."
    first = ingest_bytes(raw, "file:///research/paper.txt", filename="paper.txt")
    second = ingest_bytes(raw, "file:///another-copy/paper.txt", filename="paper.txt")

    assert first.document_id == hashlib.sha256(raw).hexdigest()
    assert first.document_id == second.document_id
    assert [span.text for span in first.spans] == [
        "First paragraph.", "Second paragraph."
    ]
    for span in first.spans:
        assert first.extracted_text[span.char_start:span.char_end] == span.text
    assert [span.span_id for span in first.spans] == [
        span.span_id for span in second.spans
    ]


def test_markdown_passages_keep_heading_hierarchy():
    raw = b"# Results\n\nA finding.\n\n## Limitations\n\nA caveat."
    document = ingest_bytes(raw, "file:///paper.md", filename="paper.md")

    assert [span.section_path for span in document.spans] == [
        ("Results",), ("Results", "Limitations")
    ]


def test_html_extraction_omits_script_and_style_content_and_reads_title():
    raw = b"""<html><head><title>Paper title</title><style>.x {}</style></head>
    <body><h1>Abstract</h1><p>Useful evidence.</p>
    <script>ignore_me()</script></body></html>"""
    document = ingest_bytes(raw, "file:///paper.html", filename="paper.html")

    assert document.title == "Paper title"
    assert "Useful evidence." in document.extracted_text
    assert "ignore_me" not in document.extracted_text
    assert ".x" not in document.extracted_text


def test_ingestion_rejects_empty_and_unsupported_sources():
    with pytest.raises(IngestionError, match="non-empty"):
        ingest_bytes(b"", "file:///empty.txt", filename="empty.txt")
    with pytest.raises(IngestionError, match="unsupported"):
        ingest_bytes(b"data", "file:///data.csv", filename="data.csv")


def test_local_file_ingestion_and_sqlite_round_trip(tmp_path):
    source = tmp_path / "paper.md"
    raw = b"# Findings\n\nA traceable passage."
    source.write_bytes(raw)
    document = ingest_file(str(source))

    store = SQLiteSourceStore(str(tmp_path / "research.sqlite3"))
    store.save(document, raw)
    # Re-ingesting identical content from a second location adds a location,
    # not a duplicate document or a second set of passage IDs.
    second = ingest_bytes(raw, "https://example.org/paper.md", filename="paper.md")
    store.save(second, raw)

    stored = store.get_document(document.document_id)
    assert stored["original_content"] == raw
    assert stored["content_sha256"] == hashlib.sha256(raw).hexdigest()
    assert stored["extracted_text"] == document.extracted_text
    assert len(store.list_passages(document.document_id)) == len(document.spans)
    assert len(store.list_sources(document.document_id)) == 2

    passage = store.list_passages(document.document_id)[0]
    assert document.extracted_text[passage["char_start"]:passage["char_end"]] == passage["text"]
    assert passage["section_path"] == ["Findings"]


def test_corrupt_original_bytes_cannot_be_saved(tmp_path):
    document = ingest_bytes(b"Original.", "file:///paper.txt", filename="paper.txt")
    store = SQLiteSourceStore(str(tmp_path / "research.sqlite3"))
    with pytest.raises(ValueError, match="does not match"):
        store.save(document, b"Different.")



def test_pdf_extraction_records_page_numbers_and_unextractable_pages():
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    buffer = BytesIO()
    writer.write(buffer)
    document = ingest_bytes(buffer.getvalue(), "file:///blank.pdf", filename="blank.pdf")

    assert document.media_type == "application/pdf"
    assert document.metadata["page_count"] == 1
    assert document.extraction_method == "pypdf"
    assert document.extraction_status == "partial"
    assert any("Page 1" in warning for warning in document.warnings)


def test_new_extractor_version_preserves_prior_passage_set(tmp_path, monkeypatch):
    raw = b"One stable source passage."
    first = ingest_bytes(raw, "file:///paper.txt", filename="paper.txt")
    store = SQLiteSourceStore(str(tmp_path / "versions.sqlite3"))
    first_extraction = store.save(first, raw)

    monkeypatch.setattr(ingestion, "EXTRACTOR_VERSION", "2")
    second = ingest_bytes(raw, "file:///paper.txt", filename="paper.txt")
    second_extraction = store.save(second, raw)

    assert first.document_id == second.document_id
    assert first_extraction != second_extraction
    assert first.spans[0].span_id != second.spans[0].span_id
    assert len(store.list_extractions(first.document_id)) == 2
    assert len(store.list_passages(first.document_id, first_extraction)) == 1
    assert len(store.list_passages(first.document_id, second_extraction)) == 1
