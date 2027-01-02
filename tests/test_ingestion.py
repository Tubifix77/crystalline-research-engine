import hashlib
import sqlite3

import pytest
from io import BytesIO
from pypdf import PdfWriter

import cre.ingestion as ingestion

from cre.ingestion import IngestionError, ingest_bytes, ingest_file, ingest_many
from cre.source_store import SQLiteSourceStore
from cre.research_records import (
    ClaimEvidenceLink, ClaimMethodLink, ClaimRecord, EvidenceRecord,
    ExtractionRun, ResearchMethod,
)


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


def test_html_layout_containers_do_not_split_paragraphs():
    raw = b"""<html><body><article><section><div class="layout">
      <div class="column"><p>Active mechanical metamaterials use tunable
      unit cells to control stiffness.</p></div>
      <div class="column"><p>Thermal actuation changes the buckling response.</p></div>
    </div></section></article></body></html>"""
    document = ingest_bytes(raw, "file:///layout.html", filename="layout.html")

    assert [" ".join(span.text.split()) for span in document.spans] == [
        "Active mechanical metamaterials use tunable unit cells to control stiffness.",
        "Thermal actuation changes the buckling response.",
    ]
    assert document.extractor_version == "6"


def test_html_extraction_omits_semantic_and_class_marked_boilerplate():
    raw = b"""<html><body>
    <header><p>Skip to main content</p></header>
    <nav><a>Home</a><a>Login</a></nav>
    <div class="cookie-consent"><p>We use cookies.</p></div>
    <div id="sidebar"><p>Related articles</p></div>
    <div aria-hidden="true"><p>Hidden overlay text</p></div>
    <main><article>
      <h1>Programmable metamaterials</h1>
      <p>Active unit cells enable tunable mechanical responses.</p>
      <section class="research-banner search-analysis">
        <p>Research on adaptive structures reveals a coupled response.</p>
      </section>
    </article></main>
    <footer><p>Copyright notice</p></footer>
    </body></html>"""
    document = ingest_bytes(raw, "file:///paper.html", filename="paper.html")

    assert "Active unit cells enable tunable mechanical responses." in document.extracted_text
    assert "Research on adaptive structures reveals a coupled response." in document.extracted_text
    for boilerplate in (
        "Skip to main content", "Home", "Login", "We use cookies.",
        "Related articles", "Hidden overlay text", "Copyright notice",
    ):
        assert boilerplate not in document.extracted_text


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
    store.save(document)
    # Re-ingesting identical content from a second location adds a location,
    # not a duplicate document or a second set of passage IDs.
    second = ingest_bytes(
        raw, "https://example.org/paper.md", filename="paper.md",
        metadata={"source_type": "url", "retrieved_at": "2026-12-31T00:00:00+00:00"},
    )
    store.save(second, raw)

    stored = store.get_document(document.document_id)
    assert stored["original_content"] == raw
    assert stored["content_sha256"] == hashlib.sha256(raw).hexdigest()
    assert stored["extracted_text"] == document.extracted_text
    assert len(store.list_passages(document.document_id)) == len(document.spans)
    sources = store.list_sources(document.document_id)
    assert len(sources) == 2
    web_source = next(item for item in sources if item["source_uri"].startswith("https://"))
    assert web_source["metadata"]["source_type"] == "url"
    assert web_source["metadata"]["retrieved_at"] == "2026-12-31T00:00:00+00:00"

    passage = store.list_passages(document.document_id)[0]
    assert document.extracted_text[passage["char_start"]:passage["char_end"]] == passage["text"]
    assert passage["section_path"] == ["Findings"]


def test_corrupt_original_bytes_cannot_be_saved(tmp_path):
    document = ingest_bytes(b"Original.", "file:///paper.txt", filename="paper.txt")
    store = SQLiteSourceStore(str(tmp_path / "research.sqlite3"))
    with pytest.raises(ValueError, match="does not match"):
        store.save(document, b"Different.")



def test_pdf_extraction_uses_unsorted_text_and_nfkc_normalization(monkeypatch):
    import pymupdf

    calls = []

    class FakePage:
        def get_text(self, kind, sort=False):
            calls.append((kind, sort))
            return "Sti\ufb00ness and di\ufb00erent fish\ufb01"

    class FakeDocument:
        metadata = {"title": "Normalization test"}

        def __len__(self):
            return 1

        def __iter__(self):
            return iter([FakePage()])

        def close(self):
            pass

    monkeypatch.setattr(pymupdf, "open", lambda **kwargs: FakeDocument())
    document = ingest_bytes(
        b"synthetic pdf bytes", "file:///normalization.pdf",
        filename="normalization.pdf",
    )

    assert calls == [("text", False)]
    assert "Stiffness and different fishfi" in document.extracted_text
    assert document.extraction_method == "pymupdf"
    assert document.title == "Normalization test"
    assert document.spans[0].page_number == 1
    assert document.content_sha256 == hashlib.sha256(b"synthetic pdf bytes").hexdigest()

def test_pdf_extraction_records_page_numbers_and_unextractable_pages():
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    buffer = BytesIO()
    writer.write(buffer)
    document = ingest_bytes(buffer.getvalue(), "file:///blank.pdf", filename="blank.pdf")

    assert document.media_type == "application/pdf"
    assert document.metadata["page_count"] == 1
    assert document.extraction_method == "pymupdf"
    assert document.extraction_status == "partial"
    assert any("Page 1" in warning for warning in document.warnings)
    assert any("OCR is disabled" in warning for warning in document.warnings)
    assert document.metadata["page_extraction"] == [{
        "page_number": 1, "status": "no_text_ocr_disabled", "character_count": 0
    }]


def test_new_extractor_version_preserves_prior_passage_set(tmp_path, monkeypatch):
    raw = b"One stable source passage."
    first = ingest_bytes(raw, "file:///paper.txt", filename="paper.txt")
    store = SQLiteSourceStore(str(tmp_path / "versions.sqlite3"))
    first_extraction = store.save(first, raw)

    monkeypatch.setattr(ingestion, "EXTRACTOR_VERSION", "7")
    second = ingest_bytes(raw, "file:///paper.txt", filename="paper.txt")
    second_extraction = store.save(second, raw)

    assert first.document_id == second.document_id
    assert first_extraction != second_extraction
    assert first.spans[0].span_id != second.spans[0].span_id
    assert len(store.list_extractions(first.document_id)) == 2
    assert len(store.list_passages(first.document_id, first_extraction)) == 1
    assert len(store.list_passages(first.document_id, second_extraction)) == 1

from email.message import Message
from urllib.request import Request

import pytest

import cre.ingestion as ingestion
from cre.ingestion import IngestionError, ingest_url


class FakeSocket:
    def close(self):
        pass


class FakeResponse:
    def __init__(self, body, content_type="text/html", final_url="https://example.org/paper"):
        self.body = body
        self.status = 200
        self.headers = Message()
        self.headers["Content-Type"] = content_type
        self.headers["Content-Length"] = str(len(body))
        self.final_url = final_url

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def geturl(self):
        return self.final_url

    def read(self, size=-1):
        return self.body[:size]


class FakeOpener:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def open(self, url, timeout):
        self.calls.append((url, timeout))
        return self.response


def test_remote_url_validation_rejects_private_and_non_http_targets():
    with pytest.raises(IngestionError, match="non-public"):
        ingestion._validate_remote_url("http://127.0.0.1/")
    with pytest.raises(IngestionError, match="only HTTP"):
        ingestion._validate_remote_url("file:///etc/passwd")
    with pytest.raises(IngestionError, match="non-standard port"):
        ingestion._validate_remote_url("https://example.com:8443/paper")


def test_remote_url_validation_accepts_public_ip_literal():
    ingestion._validate_remote_url("https://8.8.8.8/paper.pdf")


def test_redirect_handler_rejects_private_destination():
    handler = ingestion._SafeRedirectHandler()
    request = Request("https://example.com/start")
    with pytest.raises(IngestionError, match="non-public"):
        handler.redirect_request(
            request, None, 302, "Found", Message(), "http://127.0.0.1/private"
        )


def test_url_ingestion_records_original_and_final_url(monkeypatch):
    body = b"<html><head><title>Remote study</title></head><body><p>Evidence.</p></body></html>"
    response = FakeResponse(body, final_url="https://cdn.example.org/paper")
    opener = FakeOpener(response)
    validated = []
    monkeypatch.setattr(ingestion, "_validate_remote_url", lambda value: validated.append(value))
    monkeypatch.setattr(ingestion, "build_opener", lambda *handlers: opener)

    document = ingest_url("https://example.org/paper#abstract", timeout=7)

    assert opener.calls == [("https://example.org/paper", 7)]
    assert validated == ["https://example.org/paper", "https://cdn.example.org/paper"]
    assert document.source_uri == "https://example.org/paper"
    assert document.title == "Remote study"
    assert document.metadata["source_type"] == "url"
    assert document.metadata["final_url"] == "https://cdn.example.org/paper"
    assert document.metadata["http_status"] == 200


def test_url_ingestion_enforces_response_size_limit(monkeypatch):
    response = FakeResponse(b"12345", content_type="text/plain")
    opener = FakeOpener(response)
    monkeypatch.setattr(ingestion, "_validate_remote_url", lambda value: None)
    monkeypatch.setattr(ingestion, "build_opener", lambda *handlers: opener)

    with pytest.raises(IngestionError, match="size limit"):
        ingest_url("https://example.org/paper.txt", max_bytes=4)


def test_url_ingestion_rejects_unknown_content_type(monkeypatch):
    response = FakeResponse(b"binary", content_type="application/octet-stream")
    opener = FakeOpener(response)
    monkeypatch.setattr(ingestion, "_validate_remote_url", lambda value: None)
    monkeypatch.setattr(ingestion, "build_opener", lambda *handlers: opener)

    with pytest.raises(IngestionError, match="unsupported URL content type"):
        ingest_url("https://example.org/download")


def test_source_store_migrates_schema_v1_to_v8(tmp_path):
    database = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(str(database)) as db:
        db.execute("CREATE TABLE schema_info (version INTEGER NOT NULL)")
        db.execute("INSERT INTO schema_info(version) VALUES (1)")
        db.execute("""
            CREATE TABLE documents (
                document_id TEXT PRIMARY KEY,
                content_sha256 TEXT NOT NULL,
                original_content BLOB NOT NULL
            )
        """)
        db.execute("""
            CREATE TABLE source_locations (
                source_location_id TEXT PRIMARY KEY,
                document_id TEXT NOT NULL REFERENCES documents(document_id),
                source_uri TEXT NOT NULL,
                UNIQUE(document_id, source_uri)
            )
        """)

    SQLiteSourceStore(str(database))
    with sqlite3.connect(str(database)) as db:
        version = db.execute("SELECT version FROM schema_info").fetchone()[0]
        columns = {row[1] for row in db.execute("PRAGMA table_info(source_locations)")}
    assert version == 8
    assert "metadata_json" in columns
    with sqlite3.connect(str(database)) as db:
        tables = {row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
    assert {"extraction_runs", "claims", "evidence_records", "claim_evidence",
            "research_methods", "claim_methods", "extraction_run_passages", "citations", "citation_verifications", "evidence_embeddings", "research_syntheses", "synthesis_findings"}.issubset(tables)


def test_url_ingestion_rejects_non_finite_timeout():
    with pytest.raises(IngestionError, match="timeout must be positive"):
        ingest_url("https://example.org/paper.txt", timeout=float("inf"))



def test_batch_ingestion_continues_after_bad_sources_and_reports_failures(tmp_path):
    first = tmp_path / "first.txt"
    second = tmp_path / "second.md"
    unsupported = tmp_path / "unsupported.csv"
    first.write_text("First source.", encoding="utf-8")
    second.write_text("# Second\n\nAnother source.", encoding="utf-8")
    unsupported.write_text("not supported", encoding="utf-8")

    result = ingest_many([
        str(first), str(unsupported), str(tmp_path / "missing.txt"), str(second)
    ])

    assert result.succeeded == 2
    assert result.failed == 2
    assert [doc.title for doc in result.documents] == ["first", "second"]
    assert [failure.source for failure in result.failures] == [
        str(unsupported), str(tmp_path / "missing.txt")
    ]
    assert all(failure.message for failure in result.failures)


def test_batch_ingestion_rejects_a_single_string_argument():
    with pytest.raises(TypeError, match="iterable"):
        ingest_many("papers/one.pdf")



def test_html_bibliographic_metadata_and_heading_paths_are_extracted():
    raw = b"""<html><head>
    <title>Browser title</title>
    <meta name="citation_title" content="A Research Study">
    <meta name="citation_author" content="Ada Lovelace">
    <meta name="citation_author" content="Grace Hopper">
    <meta name="citation_doi" content="https://doi.org/10.1234/abc.2024.01">
    <meta name="citation_journal_title" content="Journal of Tests">
    <meta name="citation_publication_date" content="2024-01-02">
    <meta name="citation_abstract" content="A concise abstract.">
    <meta name="citation_keywords" content="AI, evidence; methods">
    <meta name="citation_reference" content="Smith, A. (2020). Prior work.">
    </head><body><h1>Abstract</h1><p>Abstract body.</p>
    <h1>Introduction</h1><p>Context.</p>
    <h1>References</h1><p>[1] Doe, J. (2023). Source.</p></body></html>"""
    document = ingest_bytes(raw, "file:///study.html", filename="study.html")
    bib = document.metadata["bibliographic"]

    assert document.title == "A Research Study"
    assert bib["authors"] == ["Ada Lovelace", "Grace Hopper"]
    assert bib["doi"] == "10.1234/abc.2024.01"
    assert bib["venue"] == "Journal of Tests"
    assert bib["publication_date"] == "2024-01-02"
    assert bib["abstract"] == "A concise abstract."
    assert bib["keywords"] == ["AI", "evidence", "methods"]
    assert len(bib["references"]) == 2
    assert any(span.section_path == ("References",) for span in document.spans)


def test_reference_entries_retain_exact_passage_locations():
    raw = b"""# A Study

## Abstract

An abstract.

## References

[1] Doe, J. (2023). First source.

[2] Roe, R. (2022). Second source.
"""
    document = ingest_bytes(raw, "file:///study.md", filename="study.md")
    references = document.metadata["bibliographic"]["references"]

    assert len(references) == 2
    for reference in references:
        assert document.extracted_text[
            reference["char_start"]:reference["char_end"]
        ] == reference["text"]
        assert any(span.span_id == reference["span_id"] for span in document.spans)
        assert reference["source"] == "document_reference_section"


def test_pdf_metadata_populates_bibliographic_fields():
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.add_metadata({
        "/Title": "A PDF Research Study",
        "/Author": "Ada Lovelace; Grace Hopper",
        "/Keywords": "AI, science",
    })
    buffer = BytesIO()
    writer.write(buffer)
    document = ingest_bytes(buffer.getvalue(), "file:///study.pdf", filename="study.pdf")
    bib = document.metadata["bibliographic"]

    assert document.title == "A PDF Research Study"
    assert bib["authors"] == ["Ada Lovelace", "Grace Hopper"]
    assert bib["keywords"] == ["AI", "science"]


def test_pdf_sections_abstract_and_references_keep_page_and_passage_links(monkeypatch):
    class FakePage:
        def get_text(self, kind, sort=False):
            assert kind == "text"
            assert sort is False
            return (
                "Abstract\nThis is the abstract.\nIntroduction\nMain text.\n"
                "References\n[1] Smith, A. (2020). First.\n"
                "[2] Doe, B. (2021). Second."
            )

    class FakeDocument:
        metadata = {}

        def __len__(self):
            return 1

        def __iter__(self):
            return iter([FakePage()])

        def close(self):
            pass

    monkeypatch.setattr("pymupdf.open", lambda **kwargs: FakeDocument())
    document = ingest_bytes(b"synthetic pdf bytes", "file:///study.pdf", filename="study.pdf")

    abstract_spans = [
        span for span in document.spans
        if span.section_path and span.section_path[-1] == "Abstract"
    ]
    reference_spans = [
        span for span in document.spans
        if span.section_path and span.section_path[-1] == "References"
    ]
    references = document.metadata["bibliographic"]["references"]

    assert [span.text for span in abstract_spans] == ["This is the abstract."]
    assert all(span.page_number == 1 for span in reference_spans)
    assert document.metadata["page_extraction"][0]["status"] == "native_text"
    assert len(references) == 2
    assert all(reference["page_number"] == 1 for reference in references)
    assert all(reference["span_id"] in {span.span_id for span in reference_spans}
               for reference in references)



def test_pdf_ocr_recovers_text_from_scanned_page(monkeypatch):
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    buffer = BytesIO()
    writer.write(buffer)
    calls = []

    def fake_ocr(raw, page_index, language):
        calls.append((page_index, language))
        return "Recognized scanned text."

    monkeypatch.setattr(ingestion, "_ocr_pdf_page", fake_ocr)
    document = ingest_bytes(
        buffer.getvalue(), "file:///scanned.pdf", filename="scanned.pdf",
        ocr=True, ocr_language="deu",
    )

    assert "Recognized scanned text." in document.extracted_text
    assert document.extraction_method == "pymupdf+pytesseract[deu]"
    assert document.metadata["ocr"]["language"] == "deu"
    assert document.metadata["page_extraction"][0]["status"] == "ocr_text"
    assert document.metadata["page_extraction"][0]["character_count"] == len("Recognized scanned text.")
    assert document.extraction_status == "complete"
    assert calls == [(0, "deu")]
    assert document.spans[0].page_number == 1


def test_pdf_ocr_dependency_or_runtime_failure_is_explicit(monkeypatch):
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    buffer = BytesIO()
    writer.write(buffer)

    def unavailable(*args):
        raise IngestionError('OCR requires the optional extra: pip install ".[ocr]"')

    monkeypatch.setattr(ingestion, "_ocr_pdf_page", unavailable)
    with pytest.raises(IngestionError, match="optional extra"):
        ingest_bytes(
            buffer.getvalue(), "file:///scanned.pdf", filename="scanned.pdf", ocr=True
        )


def test_url_ingestion_passes_ocr_option_to_pdf_extraction(monkeypatch):
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    buffer = BytesIO()
    writer.write(buffer)
    response = FakeResponse(
        buffer.getvalue(), content_type="application/pdf",
        final_url="https://example.org/scanned.pdf",
    )
    opener = FakeOpener(response)
    calls = []
    monkeypatch.setattr(ingestion, "_validate_remote_url", lambda value: None)
    monkeypatch.setattr(ingestion, "build_opener", lambda *handlers: opener)
    monkeypatch.setattr(ingestion, "_ocr_pdf_page",
                        lambda raw, page_index, language: calls.append(language) or "OCR from URL")

    document = ingest_url("https://example.org/scanned.pdf", ocr=True, ocr_language="eng")

    assert "OCR from URL" in document.extracted_text
    assert calls == ["eng"]


def test_local_source_size_and_pdf_page_limits_are_enforced(tmp_path):
    source = tmp_path / "large.txt"
    source.write_bytes(b"0123456789")
    with pytest.raises(IngestionError, match="size limit"):
        ingest_file(str(source), max_bytes=5)
    with pytest.raises(IngestionError, match="size limit"):
        ingest_bytes(b"0123456789", "file:///large.txt",
                     filename="large.txt", max_bytes=5)

    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.add_blank_page(width=72, height=72)
    buffer = BytesIO()
    writer.write(buffer)
    with pytest.raises(IngestionError, match="page limit"):
        ingest_bytes(buffer.getvalue(), "file:///many-pages.pdf",
                     filename="many-pages.pdf", max_pages=1)


def test_ingest_many_applies_local_size_limits(tmp_path):
    source = tmp_path / "too-large.txt"
    source.write_bytes(b"0123456789")
    result = ingest_many([str(source)], max_bytes=5)

    assert result.succeeded == 0
    assert result.failed == 1
    assert "size limit" in result.failures[0].message


def test_ocr_language_changes_create_distinct_extraction_records(tmp_path, monkeypatch):
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    buffer = BytesIO()
    writer.write(buffer)
    monkeypatch.setattr(ingestion, "_ocr_pdf_page", lambda *args: "Same OCR text.")
    raw = buffer.getvalue()

    english = ingest_bytes(raw, "file:///scan.pdf", filename="scan.pdf", ocr=True, ocr_language="eng")
    german = ingest_bytes(raw, "file:///scan.pdf", filename="scan.pdf", ocr=True, ocr_language="deu")
    store = SQLiteSourceStore(str(tmp_path / "ocr.sqlite3"))
    english_id = store.save(english)
    german_id = store.save(german)

    assert english.document_id == german.document_id
    assert english_id != german_id
    assert len(store.list_extractions(english.document_id)) == 2


def test_malformed_utf16_is_retained_with_a_warning():
    document = ingest_bytes(
        b"\xff\xfeA\x00\x00", "file:///malformed.txt", filename="malformed.txt"
    )

    assert "A" in document.extracted_text
    assert "\ufffd" in document.extracted_text
    assert document.extraction_status == "partial"
    assert any("replaced" in warning for warning in document.warnings)


def test_malformed_pdf_is_reported_and_batch_continues(tmp_path):
    malformed = tmp_path / "malformed.pdf"
    good = tmp_path / "good.txt"
    malformed.write_bytes(b"this is not a PDF")
    good.write_text("A valid source.", encoding="utf-8")

    result = ingest_many([str(malformed), str(good)])

    assert result.succeeded == 1
    assert result.failed == 1
    assert result.documents[0].title == "good"
    assert "could not extract PDF" in result.failures[0].message


def test_pdf_ocr_adapter_uses_pdfium_and_tesseract(monkeypatch):
    import sys
    import types

    closed = []

    class FakeImage:
        def close(self):
            closed.append("image")

    class FakeBitmap:
        def to_pil(self):
            return FakeImage()

        def close(self):
            closed.append("bitmap")

    class FakePage:
        def render(self, scale):
            assert scale == 2
            return FakeBitmap()

        def close(self):
            closed.append("page")

    class FakePdf:
        def __init__(self, raw):
            assert raw == b"pdf bytes"

        def __getitem__(self, index):
            assert index == 0
            return FakePage()

        def close(self):
            closed.append("pdf")

    pdfium = types.ModuleType("pypdfium2")
    pdfium.PdfDocument = FakePdf
    tesseract = types.ModuleType("pytesseract")
    tesseract.image_to_string = lambda image, lang: "Recognized by Tesseract: " + lang
    monkeypatch.setitem(sys.modules, "pypdfium2", pdfium)
    monkeypatch.setitem(sys.modules, "pytesseract", tesseract)

    assert ingestion._ocr_pdf_page(b"pdf bytes", 0, "eng") == "Recognized by Tesseract: eng"
    assert closed == ["image", "bitmap", "page", "pdf"]


def test_ocr_attempt_with_no_text_is_preserved_in_provenance(monkeypatch):
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    buffer = BytesIO()
    writer.write(buffer)
    monkeypatch.setattr(ingestion, "_ocr_pdf_page", lambda *args: "")

    document = ingest_bytes(
        buffer.getvalue(), "file:///unreadable-scan.pdf",
        filename="unreadable-scan.pdf", ocr=True,
    )

    assert document.extraction_method == "pymupdf+pytesseract[eng]"
    assert document.metadata["ocr"]["text_recovered"] is False
    assert document.metadata["page_extraction"][0]["status"] == "no_text_after_ocr"
    assert document.extraction_status == "partial"


def test_claim_evidence_and_methods_are_stored_with_exact_source_provenance(tmp_path):
    raw = b"Results: the treatment reduced mortality by 12% in a randomized trial."
    document = ingest_bytes(raw, "file:///trial.txt", filename="trial.txt")
    span = document.spans[0]
    store = SQLiteSourceStore(str(tmp_path / "claims.sqlite3"))
    extraction_id = store.save(document)

    run = ExtractionRun.create(
        "claim_evidence_extraction", "structured-json",
        provider="test-provider", model="test-model", prompt_version="claims-v1",
        configuration={"temperature": 0},
    )
    store.save_extraction_run(run)

    claim = ClaimRecord.from_text(
        "The treatment reduced mortality by 12%.",
        span.span_id,
        run.run_id,
        claim_type="empirical",
        attributes={"outcome": "mortality", "effect": "12%"},
    )
    quote = "the treatment reduced mortality by 12%"
    start = document.extracted_text.index(quote)
    evidence = EvidenceRecord.from_span(
        span, run.run_id, quote_text=quote,
        char_start=start, char_end=start + len(quote),
        evidence_type="result",
    )
    link = ClaimEvidenceLink.create(
        claim.claim_id, evidence.evidence_id, run.run_id,
        stance="supports", confidence=0.94,
        rationale="The passage reports the same outcome and effect size.",
    )
    method = ResearchMethod.from_text(
        "Randomized controlled trial", span.span_id, run.run_id,
        method_type="experimental",
        description="Participants were assigned to treatment and control groups.",
    )
    method_link = ClaimMethodLink.create(
        claim.claim_id, method.method_id, run.run_id, relation_type="evaluated_by"
    )

    store.save_claim(claim)
    store.save_evidence(evidence)
    store.link_claim_evidence(link)
    store.save_method(method)
    store.link_claim_method(method_link)
    store.update_extraction_run(run.run_id, "completed")

    claims = store.list_claims_for_document(document.document_id)
    evidence_rows = store.list_evidence_for_claim(claim.claim_id)
    methods = store.list_methods_for_document(document.document_id)
    method_links = store.list_claim_methods(claim.claim_id)

    assert len(claims) == 1
    assert claims[0]["origin_span_id"] == span.span_id
    assert claims[0]["attributes"]["effect"] == "12%"
    assert len(evidence_rows) == 1
    assert evidence_rows[0]["quote_text"] == quote
    assert document.extracted_text[
        evidence_rows[0]["char_start"]:evidence_rows[0]["char_end"]
    ] == quote
    assert evidence_rows[0]["span_id"] == span.span_id
    assert evidence_rows[0]["document_id"] == document.document_id
    assert evidence_rows[0]["stance"] == "supports"
    assert evidence_rows[0]["confidence"] == 0.94
    assert len(methods) == 1
    assert methods[0]["name"] == "Randomized controlled trial"
    assert methods[0]["origin_span_id"] == span.span_id
    assert method_links[0]["relation_type"] == "evaluated_by"
    assert store.get_extraction_run(run.run_id)["status"] == "completed"
    assert extraction_id


def test_evidence_quotes_must_match_their_anchored_source_offsets(tmp_path):
    document = ingest_bytes(
        b"The result was statistically significant.",
        "file:///result.txt", filename="result.txt",
    )
    store = SQLiteSourceStore(str(tmp_path / "bad-evidence.sqlite3"))
    store.save(document)
    run = ExtractionRun.create("claim_evidence_extraction", "test")
    store.save_extraction_run(run)
    span = document.spans[0]

    evidence = EvidenceRecord.from_span(
        span, run.run_id, quote_text="fabricated quotation",
        char_start=span.char_start, char_end=span.char_start + len("fabricated quotation"),
    )
    with pytest.raises(ValueError, match="does not match"):
        store.save_evidence(evidence)


def test_claim_and_method_ids_are_deterministic_within_a_run():
    run = ExtractionRun.create("claim_evidence_extraction", "test")
    claim_a = ClaimRecord.from_text("A result is robust.", "span-1", run.run_id)
    claim_b = ClaimRecord.from_text(" A   result is robust. ", "span-1", run.run_id)
    other_run = ExtractionRun.create("claim_evidence_extraction", "test")
    claim_other_run = ClaimRecord.from_text("A result is robust.", "span-1", other_run.run_id)
    method_a = ResearchMethod.from_text("Randomized trial", "span-1", run.run_id)
    method_b = ResearchMethod.from_text(" Randomized   trial ", "span-1", run.run_id)

    assert claim_a.claim_id == claim_b.claim_id
    assert claim_a.claim_id != claim_other_run.claim_id
    assert method_a.method_id == method_b.method_id


def test_claim_evidence_record_validation_rejects_invalid_relationships():
    with pytest.raises(ValueError, match="stance"):
        ClaimEvidenceLink.create("claim", "evidence", "run", stance="maybe")
    with pytest.raises(ValueError, match="confidence"):
        ClaimEvidenceLink.create(
            "claim", "evidence", "run", stance="supports", confidence=1.5
        )
    with pytest.raises(ValueError, match="offsets"):
        EvidenceRecord(
            evidence_id="evidence", span_id="span", extraction_run_id="run",
            quote_text="quote", char_start=5, char_end=8,
        )


def test_evidence_record_finds_unique_excerpt_offsets():
    document = ingest_bytes(
        b"The result was statistically significant.",
        "file:///result.txt", filename="result.txt",
    )
    span = document.spans[0]
    run = ExtractionRun.create("claim_evidence_extraction", "test")
    quote = "statistically significant"
    evidence = EvidenceRecord.from_span(span, run.run_id, quote_text=quote)

    assert document.extracted_text[evidence.char_start:evidence.char_end] == quote
    assert evidence.char_start == document.extracted_text.index(quote)


def test_evidence_record_requires_offsets_for_repeated_excerpt():
    document = ingest_bytes(
        b"Same result, same result.",
        "file:///repeat.txt", filename="repeat.txt",
    )
    with pytest.raises(ValueError, match="exactly once"):
        EvidenceRecord.from_span(
            document.spans[0], "run", quote_text="result"
        )


def test_source_store_migrates_schema_v2_to_v8(tmp_path):
    database = tmp_path / "version-two.sqlite3"
    SQLiteSourceStore(str(database))
    with sqlite3.connect(str(database)) as db:
        db.execute("UPDATE schema_info SET version = 2")
    SQLiteSourceStore(str(database))
    with sqlite3.connect(str(database)) as db:
        assert db.execute("SELECT version FROM schema_info").fetchone()[0] == 8


def test_research_record_foreign_keys_reject_orphan_relationships(tmp_path):
    store = SQLiteSourceStore(str(tmp_path / "foreign-keys.sqlite3"))
    run = ExtractionRun.create("claim_evidence_extraction", "test")
    store.save_extraction_run(run)
    link = ClaimEvidenceLink.create(
        "missing-claim", "missing-evidence", run.run_id, stance="supports"
    )

    with pytest.raises(sqlite3.IntegrityError):
        store.link_claim_evidence(link)


def test_extraction_run_passage_outputs_and_failures_are_auditable(tmp_path):
    document = ingest_bytes(
        b"An important source passage.", "file:///source.txt", filename="source.txt"
    )
    store = SQLiteSourceStore(str(tmp_path / "run-passages.sqlite3"))
    store.save(document)
    run = ExtractionRun.create("claim_evidence_extraction", "ollama-chat-json")
    store.save_extraction_run(run)
    span = document.spans[0]

    store.save_extraction_run_passage(
        run.run_id, span.span_id, "completed",
        raw_response='{"claims":[]}',
    )
    rows = store.list_extraction_run_passages(run.run_id)
    assert len(rows) == 1
    assert rows[0]["status"] == "completed"
    assert rows[0]["raw_response"] == '{"claims":[]}'
    assert rows[0]["document_id"] == document.document_id

    store.save_extraction_run_passage(
        run.run_id, span.span_id, "failed",
        raw_response="not-json", error="invalid JSON",
    )
    rows = store.list_extraction_run_passages(run.run_id)
    assert rows[0]["status"] == "failed"
    assert rows[0]["error"] == "invalid JSON"
    assert rows[0]["raw_response"] == "not-json"


def test_source_store_migrates_schema_v4_to_v8(tmp_path):
    database = tmp_path / "version-four.sqlite3"
    SQLiteSourceStore(str(database))
    with sqlite3.connect(str(database)) as db:
        db.execute("UPDATE schema_info SET version = 4")
    SQLiteSourceStore(str(database))
    with sqlite3.connect(str(database)) as db:
        assert db.execute("SELECT version FROM schema_info").fetchone()[0] == 8
        tables = {row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
    assert {"citations", "citation_verifications", "evidence_embeddings", "research_syntheses", "synthesis_findings"}.issubset(tables)


def test_source_store_migrates_schema_v5_to_v8(tmp_path):
    database = tmp_path / "version-five.sqlite3"
    SQLiteSourceStore(str(database))
    with sqlite3.connect(str(database)) as db:
        db.execute("UPDATE schema_info SET version = 5")
    SQLiteSourceStore(str(database))
    with sqlite3.connect(str(database)) as db:
        assert db.execute("SELECT version FROM schema_info").fetchone()[0] == 8
        tables = {row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
    assert {"citation_verifications", "evidence_embeddings", "research_syntheses", "synthesis_findings"}.issubset(tables)


def test_source_store_migrates_schema_v6_to_v8(tmp_path):
    database = tmp_path / "version-six.sqlite3"
    SQLiteSourceStore(str(database))
    with sqlite3.connect(str(database)) as db:
        db.execute("UPDATE schema_info SET version = 6")
    SQLiteSourceStore(str(database))
    with sqlite3.connect(str(database)) as db:
        assert db.execute("SELECT version FROM schema_info").fetchone()[0] == 8
        tables = {row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
    assert {"evidence_embeddings", "research_syntheses", "synthesis_findings"}.issubset(tables)


def test_source_store_migrates_schema_v7_to_v8(tmp_path):
    database = tmp_path / "version-seven.sqlite3"
    SQLiteSourceStore(str(database))
    with sqlite3.connect(str(database)) as db:
        db.execute("UPDATE schema_info SET version = 7")
    SQLiteSourceStore(str(database))
    with sqlite3.connect(str(database)) as db:
        assert db.execute("SELECT version FROM schema_info").fetchone()[0] == 8
        tables = {row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
    assert {"research_syntheses", "synthesis_evidence", "synthesis_findings",
            "synthesis_finding_claims", "synthesis_finding_evidence"}.issubset(tables)



def test_remote_dns_resolution_rejects_mixed_public_and_private_addresses(monkeypatch):
    monkeypatch.setattr(ingestion.socket, "getaddrinfo", lambda *args, **kwargs: [
        (ingestion.socket.AF_INET, ingestion.socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80)),
        (ingestion.socket.AF_INET, ingestion.socket.SOCK_STREAM, 6, "", ("127.0.0.1", 80)),
    ])
    with pytest.raises(IngestionError, match="non-public"):
        ingestion._resolve_public_address("example.test", 80)


def test_pinned_http_connection_connects_to_resolved_ip(monkeypatch):
    calls = []
    fake_socket = FakeSocket()
    monkeypatch.setattr(
        ingestion, "_resolve_public_address",
        lambda host, port: "93.184.216.34",
    )
    monkeypatch.setattr(
        ingestion.socket, "create_connection",
        lambda address, timeout, source_address: (
            calls.append((address, timeout, source_address)) or fake_socket
        ),
    )
    connection = ingestion._PinnedHTTPConnection("example.test", timeout=4)
    connection.connect()

    assert calls == [(("93.184.216.34", 80), 4, None)]
    assert connection.sock is fake_socket
    connection.close()


def test_pinned_https_connection_keeps_original_tls_hostname(monkeypatch):
    calls = []
    raw_socket = FakeSocket()
    wrapped_socket = FakeSocket()

    class FakeTLSContext:
        check_hostname = True
        verify_mode = 2

        def wrap_socket(self, sock, *, server_hostname):
            self.server_hostname = server_hostname
            assert sock is raw_socket
            return wrapped_socket

    context = FakeTLSContext()
    monkeypatch.setattr(
        ingestion, "_resolve_public_address",
        lambda host, port: "93.184.216.34",
    )
    monkeypatch.setattr(
        ingestion.socket, "create_connection",
        lambda address, timeout, source_address: (
            calls.append(address) or raw_socket
        ),
    )
    connection = ingestion._PinnedHTTPSConnection(
        "research.example", timeout=5, context=context
    )
    connection.connect()

    assert calls == [("93.184.216.34", 443)]
    assert context.server_hostname == "research.example"
    assert connection.sock is wrapped_socket
    connection.close()


def test_url_ingestion_disables_environment_proxies(monkeypatch):
    response = FakeResponse(b"Plain text evidence.", content_type="text/plain")
    opener = FakeOpener(response)
    handlers = []
    monkeypatch.setattr(ingestion, "_validate_remote_url", lambda value: None)
    monkeypatch.setattr(
        ingestion, "build_opener",
        lambda *items: (handlers.extend(items) or opener),
    )

    ingest_url("https://example.org/paper.txt")

    proxy_handlers = [item for item in handlers if isinstance(item, ingestion.ProxyHandler)]
    assert len(proxy_handlers) == 1
    assert proxy_handlers[0].proxies == {}
    assert any(isinstance(item, ingestion._PinnedHTTPHandler) for item in handlers)
    assert any(isinstance(item, ingestion._PinnedHTTPSHandler) for item in handlers)
