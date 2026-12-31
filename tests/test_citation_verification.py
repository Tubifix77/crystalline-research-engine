import json
import sqlite3

from cre import (
    ClaimEvidenceLink,
    ClaimRecord,
    EvidenceRecord,
    ExtractionRun,
    OllamaCitationSupportVerifier,
    SQLiteSourceStore,
    generate_citations_for_claim,
    ingest_bytes,
)


HTML = b"""<html><head>
<meta name="citation_title" content="A Research Study">
<meta name="citation_author" content="Ada Lovelace">
<meta name="citation_publication_date" content="2024">
</head><body><h1>Results</h1>
<p>The treatment reduced mortality by 12% in the intervention group.</p>
<p>The treatment was associated with fewer adverse events.</p>
</body></html>"""


class FakeVerifierClient:
    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error
        self.calls = []

    def chat(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return {"message": {"content": json.dumps(self.payload)}}


def _claim_and_citations(tmp_path, *, second_location=False):
    document = ingest_bytes(HTML, "https://example.org/study.html", filename="study.html")
    store = SQLiteSourceStore(str(tmp_path / "verification.sqlite3"))
    store.save(document)
    if second_location:
        store.save(ingest_bytes(
            HTML, "https://publisher.example/study", filename="study.html"
        ))
    spans = document.spans
    result_span = next(span for span in spans if "reduced mortality" in span.text)
    run = ExtractionRun.create("claim_evidence_extraction", "test-extractor")
    store.save_extraction_run(run)
    claim = ClaimRecord.from_text(
        "The treatment reduced mortality by 12%.",
        result_span.span_id,
        run.run_id,
        claim_type="empirical",
    )
    quote = "The treatment reduced mortality by 12%"
    evidence = EvidenceRecord.from_span(
        result_span, run.run_id, quote_text=quote
    )
    store.save_claim(claim)
    store.save_evidence(evidence)
    store.link_claim_evidence(ClaimEvidenceLink.create(
        claim.claim_id, evidence.evidence_id, run.run_id, stance="supports"
    ))
    generate_citations_for_claim(store, claim.claim_id)
    return document, store, claim, evidence


def test_support_verifier_updates_citation_and_retains_model_provenance(tmp_path):
    document, store, claim, evidence = _claim_and_citations(tmp_path)
    payload = {
        "assessments": [{
            "evidence_id": evidence.evidence_id,
            "verdict": "supports",
            "confidence": 0.94,
            "rationale": "The passage states the same outcome and effect size.",
        }]
    }
    client = FakeVerifierClient(payload)
    verifier = OllamaCitationSupportVerifier(
        "your-chat-model", client=client, model_version="test-build"
    )

    summary = verifier.verify_claim_citations(store, claim.claim_id)

    assert summary.citations_checked == 1
    assert summary.supported_count == 1
    assert summary.contradicted_count == 0
    assert summary.weak_evidence_count == 0
    assert summary.failed_count == 0
    assert summary.skipped_count == 0
    assert len(client.calls) == 1
    assert client.calls[0]["model"] == "your-chat-model"
    assert client.calls[0]["format"] == "json"
    assert claim.text in client.calls[0]["messages"][1]["content"]

    citation = store.list_citations_for_claim(claim.claim_id)[0]
    assert citation["verification_status"] == "supported"
    verification = store.list_citation_verifications(citation["citation_id"])[0]
    assert verification["status"] == "completed"
    assert verification["verdict"] == "supports"
    assert verification["confidence"] == 0.94
    assert verification["model"] == "your-chat-model"
    assert verification["model_version"] == "test-build"
    assert verification["prompt_version"] == "citation-support-v1"
    assert "same outcome" in verification["rationale"]

    run = store.get_extraction_run(summary.run_id)
    assert run["status"] == "completed"
    run_passages = store.list_extraction_run_passages(summary.run_id)
    assert len(run_passages) == 1
    assert run_passages[0]["status"] == "completed"
    assert json.loads(run_passages[0]["raw_response"]) == payload


def test_verifier_exposes_contradictory_and_weak_evidence(tmp_path):
    _, store, claim, evidence = _claim_and_citations(tmp_path)
    payload = {
        "assessments": [{
            "evidence_id": evidence.evidence_id,
            "verdict": "qualifies",
            "confidence": 0.55,
            "rationale": "The passage describes an association but not the causal claim.",
        }]
    }
    verifier = OllamaCitationSupportVerifier(
        "your-chat-model", client=FakeVerifierClient(payload)
    )

    summary = verifier.verify_claim_citations(store, claim.claim_id)

    assert summary.qualified_count == 1
    assert summary.weak_evidence_count == 1
    assert any("low-confidence" in warning for warning in summary.warnings)
    citation = store.list_citations_for_claim(claim.claim_id)[0]
    assert citation["verification_status"] == "qualified"


def test_verifier_groups_multiple_excerpts_from_one_passage(tmp_path):
    document = ingest_bytes(
        b"Results: mortality fell by 12%. Adverse events were also lower.",
        "https://example.org/results", filename="results.txt",
    )
    store = SQLiteSourceStore(str(tmp_path / "multiple.sqlite3"))
    store.save(document)
    span = document.spans[0]
    run = ExtractionRun.create("claim_evidence_extraction", "test")
    store.save_extraction_run(run)
    claim = ClaimRecord.from_text("The treatment improved outcomes.", span.span_id, run.run_id)
    quotes = ["mortality fell by 12%", "Adverse events were also lower"]
    evidence_records = [
        EvidenceRecord.from_span(span, run.run_id, quote_text=quote)
        for quote in quotes
    ]
    store.save_claim(claim)
    for evidence in evidence_records:
        store.save_evidence(evidence)
        store.link_claim_evidence(ClaimEvidenceLink.create(
            claim.claim_id, evidence.evidence_id, run.run_id, stance="supports"
        ))
    store.save(ingest_bytes(
        b"Results: mortality fell by 12%. Adverse events were also lower.",
        "https://publisher.example/results", filename="results.txt",
    ))
    generate_citations_for_claim(store, claim.claim_id)
    payload = {"assessments": [
        {
            "evidence_id": evidence_records[0].evidence_id,
            "verdict": "supports", "confidence": 0.9,
            "rationale": "The passage reports lower mortality.",
        },
        {
            "evidence_id": evidence_records[1].evidence_id,
            "verdict": "supports", "confidence": 0.88,
            "rationale": "The passage reports fewer adverse events.",
        },
    ]}
    client = FakeVerifierClient(payload)
    summary = OllamaCitationSupportVerifier(
        "your-chat-model", client=client
    ).verify_claim_citations(store, claim.claim_id)

    assert len(client.calls) == 1
    assert summary.citations_checked == 4
    assert summary.supported_count == 4
    assert summary.failed_count == 0
    assert len(summary.verification_ids) == 4


def test_verifier_skips_citations_when_stored_source_integrity_fails(tmp_path):
    document, store, claim, _ = _claim_and_citations(tmp_path)
    with sqlite3.connect(store.database_path) as db:
        db.execute(
            "UPDATE documents SET original_content = ? WHERE document_id = ?",
            (b"tampered", document.document_id),
        )
    client = FakeVerifierClient({"assessments": []})
    summary = OllamaCitationSupportVerifier(
        "your-chat-model", client=client
    ).verify_claim_citations(store, claim.claim_id)

    assert client.calls == []
    assert summary.skipped_count == 1
    assert summary.citations_checked == 0
    citation = store.list_citations_for_claim(claim.claim_id)[0]
    assert citation["verification_status"] == "unverified"
    verification = store.list_citation_verifications(citation["citation_id"])[0]
    assert verification["status"] == "skipped"
    assert "integrity" in verification["error"]


def test_verifier_records_model_failures_without_claiming_support(tmp_path):
    _, store, claim, _ = _claim_and_citations(tmp_path)
    verifier = OllamaCitationSupportVerifier(
        "your-chat-model",
        client=FakeVerifierClient(error=RuntimeError("model unavailable")),
    )

    summary = verifier.verify_claim_citations(store, claim.claim_id)

    assert summary.failed_count == 1
    assert "model unavailable" in summary.warnings[0]
    citation = store.list_citations_for_claim(claim.claim_id)[0]
    assert citation["verification_status"] == "unverified"
    verification = store.list_citation_verifications(citation["citation_id"])[0]
    assert verification["status"] == "failed"
    assert verification["error"]


def test_verifier_returns_clear_result_when_claim_has_no_citations(tmp_path):
    document = ingest_bytes(b"No claim evidence.", "file:///source.txt", filename="source.txt")
    store = SQLiteSourceStore(str(tmp_path / "empty.sqlite3"))
    store.save(document)
    span = document.spans[0]
    run = ExtractionRun.create("claim_evidence_extraction", "test")
    store.save_extraction_run(run)
    claim = ClaimRecord.from_text("An unsupported claim.", span.span_id, run.run_id)
    store.save_claim(claim)

    summary = OllamaCitationSupportVerifier(
        "your-chat-model", client=FakeVerifierClient({"assessments": []})
    ).verify_claim_citations(store, claim.claim_id)

    assert summary.run_id is None
    assert summary.citations_checked == 0
    assert any("no generated citations" in warning for warning in summary.warnings)


def test_verifier_surfaces_contradictory_evidence(tmp_path):
    _, store, claim, evidence = _claim_and_citations(tmp_path)
    payload = {
        "assessments": [{
            "evidence_id": evidence.evidence_id,
            "verdict": "contradicts",
            "confidence": 0.89,
            "rationale": "The passage reports an increase rather than the claimed reduction.",
        }]
    }
    summary = OllamaCitationSupportVerifier(
        "your-chat-model", client=FakeVerifierClient(payload)
    ).verify_claim_citations(store, claim.claim_id)

    assert summary.contradicted_count == 1
    assert any("contradict" in warning for warning in summary.warnings)
    citation = store.list_citations_for_claim(claim.claim_id)[0]
    assert citation["verification_status"] == "contradicted"
