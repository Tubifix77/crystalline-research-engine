import sqlite3

from cre import (
    ClaimEvidenceLink,
    ClaimRecord,
    EvidenceRecord,
    ExtractionRun,
    SQLiteSourceStore,
    generate_citations_for_claim,
    ingest_bytes,
)


HTML = b"""<html><head>
<meta name="citation_title" content="A Research Study">
<meta name="citation_author" content="Ada Lovelace">
<meta name="citation_author" content="Grace Hopper">
<meta name="citation_doi" content="10.1234/abc.2024.01">
<meta name="citation_journal_title" content="Journal of Tests">
<meta name="citation_publication_date" content="2024-01-02">
</head><body><h1>Results</h1>
<p>The treatment reduced mortality by 12%.</p></body></html>"""


def _stored_claim(tmp_path, source_uri="https://example.org/study.html"):
    document = ingest_bytes(HTML, source_uri, filename="study.html")
    store = SQLiteSourceStore(str(tmp_path / "citations.sqlite3"))
    store.save(document)
    span = next(span for span in document.spans if span.section_path == ("Results",))
    run = ExtractionRun.create("claim_evidence_extraction", "test-extractor")
    store.save_extraction_run(run)
    claim = ClaimRecord.from_text(
        "The treatment reduced mortality by 12%.",
        span.span_id,
        run.run_id,
        claim_type="empirical",
    )
    quote = "The treatment reduced mortality by 12%."
    evidence = EvidenceRecord.from_span(
        span, run.run_id, quote_text=quote
    )
    store.save_claim(claim)
    store.save_evidence(evidence)
    store.link_claim_evidence(ClaimEvidenceLink.create(
        claim.claim_id, evidence.evidence_id, run.run_id, stance="supports"
    ))
    return document, store, claim


def test_citations_are_built_from_stored_metadata_and_exact_source_locations(tmp_path):
    document, store, claim = _stored_claim(tmp_path)

    summary = generate_citations_for_claim(store, claim.claim_id)

    assert summary.citations_created == 1
    assert summary.citations_integrity_passed == 1
    assert summary.citations_with_integrity_errors == 0
    citation = store.list_citations_for_claim(claim.claim_id)[0]
    assert citation["integrity_status"] == "stored_source_match"
    assert citation["verification_status"] == "unverified"
    assert citation["source_uri"] == document.source_uri
    assert "Ada Lovelace & Grace Hopper (2024)" in citation["reference_entry"]
    assert "*A Research Study*" in citation["reference_entry"]
    assert "*Journal of Tests*" in citation["reference_entry"]
    assert "https://doi.org/10.1234/abc.2024.01" in citation["reference_entry"]
    assert citation["in_text_citation"] == (
        "(Ada Lovelace & Grace Hopper, 2024, sec. Results)"
    )
    assert citation["quote_text"] == "The treatment reduced mortality by 12%."
    assert citation["locator"]["section_path"] == ["Results"]
    assert citation["locator"]["span_id"] == document.spans[0].span_id


def test_each_known_source_location_gets_a_distinct_citation(tmp_path):
    document, store, claim = _stored_claim(tmp_path)
    second_location = ingest_bytes(
        HTML, "https://publisher.example/articles/study", filename="study.html"
    )
    assert second_location.document_id == document.document_id
    store.save(second_location)

    summary = generate_citations_for_claim(store, claim.claim_id)
    citations = store.list_citations_for_claim(claim.claim_id)

    assert summary.citations_created == 2
    assert len({item["source_location_id"] for item in citations}) == 2
    assert len({item["citation_id"] for item in citations}) == 2


def test_citation_generation_detects_modified_original_source_bytes(tmp_path):
    document, store, claim = _stored_claim(tmp_path)
    with sqlite3.connect(store.database_path) as db:
        db.execute(
            "UPDATE documents SET original_content = ? WHERE document_id = ?",
            (b"tampered source bytes", document.document_id),
        )

    summary = generate_citations_for_claim(store, claim.claim_id)
    citation = store.list_citations_for_claim(claim.claim_id)[0]

    assert summary.citations_integrity_passed == 0
    assert summary.citations_with_integrity_errors == 1
    assert citation["integrity_status"] == "source_hash_mismatch"

    with sqlite3.connect(store.database_path) as db:
        db.execute(
            "UPDATE documents SET original_content = ? WHERE document_id = ?",
            (document.original_content, document.document_id),
        )
    repaired = generate_citations_for_claim(store, claim.claim_id)
    refreshed = store.list_citations_for_claim(claim.claim_id)[0]
    assert repaired.citations_integrity_passed == 1
    assert refreshed["integrity_status"] == "stored_source_match"
    assert refreshed["verification_status"] == "unverified"


def test_citation_generation_detects_modified_extracted_passage(tmp_path):
    document, store, claim = _stored_claim(tmp_path)
    extraction_id = store.list_extractions(document.document_id)[0]["extraction_id"]
    with sqlite3.connect(store.database_path) as db:
        db.execute(
            "UPDATE document_extractions SET extracted_text = "
            "REPLACE(extracted_text, 'reduced', 'increased') WHERE extraction_id = ?",
            (extraction_id,),
        )

    summary = generate_citations_for_claim(store, claim.claim_id)
    citation = store.list_citations_for_claim(claim.claim_id)[0]

    assert summary.citations_integrity_passed == 0
    assert citation["integrity_status"] == "quote_mismatch"


def test_claim_without_linked_evidence_does_not_get_an_invented_citation(tmp_path):
    document = ingest_bytes(HTML, "file:///study.html", filename="study.html")
    store = SQLiteSourceStore(str(tmp_path / "no-evidence.sqlite3"))
    store.save(document)
    span = document.spans[0]
    run = ExtractionRun.create("claim_evidence_extraction", "test")
    store.save_extraction_run(run)
    claim = ClaimRecord.from_text("A claim without evidence.", span.span_id, run.run_id)
    store.save_claim(claim)

    summary = generate_citations_for_claim(store, claim.claim_id)

    assert summary.citations_created == 0
    assert summary.citation_ids == ()
    assert any("no linked evidence" in warning for warning in summary.warnings)


def test_local_source_citation_uses_stored_filename_when_no_public_url_exists(tmp_path):
    document = ingest_bytes(
        b"The study reported a measurable effect.",
        "file:///research/notes.txt", filename="notes.txt",
    )
    store = SQLiteSourceStore(str(tmp_path / "local-citation.sqlite3"))
    store.save(document)
    span = document.spans[0]
    run = ExtractionRun.create("claim_evidence_extraction", "test")
    store.save_extraction_run(run)
    claim = ClaimRecord.from_text("The study reported an effect.", span.span_id, run.run_id)
    evidence = EvidenceRecord.from_span(span, run.run_id)
    store.save_claim(claim)
    store.save_evidence(evidence)
    store.link_claim_evidence(ClaimEvidenceLink.create(
        claim.claim_id, evidence.evidence_id, run.run_id, stance="supports"
    ))

    generate_citations_for_claim(store, claim.claim_id)
    citation = store.list_citations_for_claim(claim.claim_id)[0]

    assert "[Local source: notes.txt]" in citation["reference_entry"]
    assert citation["source_uri"] == "file:///research/notes.txt"
