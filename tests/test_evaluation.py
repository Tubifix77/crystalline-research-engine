from pathlib import Path
from uuid import uuid4

from cre import (
    ClaimEvidenceLink,
    ClaimRecord,
    CitationVerificationRecord,
    EvidenceRecord,
    ExtractionRun,
    RetrievedEvidence,
    SQLiteSourceStore,
    evaluate_citation_integrity,
    evaluate_retrieval,
    evaluate_synthesis,
    EvaluationDatasetError,
    load_research_evaluation_dataset,
    generate_citations_for_claim,
    ingest_bytes,
)


class StaticRetriever:
    def __init__(self, results_by_query):
        self.results_by_query = results_by_query

    def search(self, query, *, top_k=10, min_score=0.0):
        return tuple(
            item for item in self.results_by_query[query]
            if item.similarity_score >= min_score
        )[:top_k]


def _stored_evidence(tmp_path):
    store = SQLiteSourceStore(str(tmp_path / "evaluation.sqlite3"))
    text = "Photovoltaic coating increased panel efficiency by 8%."
    document = ingest_bytes(text.encode(), "https://example.test/photovoltaic", filename="study.txt")
    store.save(document)
    span = document.spans[0]
    run = ExtractionRun.create("claim_evidence_extraction", "evaluation-test")
    store.save_extraction_run(run)
    claim = ClaimRecord.from_text(
        "Photovoltaic coating increased panel efficiency.",
        span.span_id, run.run_id, claim_type="empirical",
    )
    evidence = EvidenceRecord.from_span(span, run.run_id, evidence_type="result")
    store.save_claim(claim)
    store.save_evidence(evidence)
    store.link_claim_evidence(ClaimEvidenceLink.create(
        claim.claim_id, evidence.evidence_id, run.run_id, stance="supports"
    ))
    generate_citations_for_claim(store, claim.claim_id)
    return store, document, claim, evidence, run


def _retrieved(document, claim, evidence, store, score):
    span = store.get_passage(evidence.span_id)
    return RetrievedEvidence(
        evidence_id=evidence.evidence_id,
        quote_text=evidence.quote_text,
        passage_text=span["text"],
        evidence_type=evidence.evidence_type,
        document_id=document.document_id,
        extraction_id=span["extraction_id"],
        page_number=span["page_number"],
        paragraph_number=span["paragraph_number"],
        section_path=tuple(span["section_path"]),
        char_start=evidence.char_start,
        char_end=evidence.char_end,
        similarity_score=score,
        claims=tuple(store.list_claims_for_evidence(evidence.evidence_id)),
        citations=tuple(store.list_citations_for_evidence(evidence.evidence_id)),
        source_locations=tuple(store.list_sources(document.document_id)),
        embedding_provenance={"backend": "test", "model": "test-v1", "semantic": True},
    )


def test_loads_checked_in_smoke_dataset():
    path = Path(__file__).parents[1] / "evals" / "research_smoke.json"
    dataset = load_research_evaluation_dataset(path)

    assert dataset["schema_version"] == 1
    assert len(dataset["documents"]) == 3
    assert len(dataset["retrieval_cases"]) == 3


def test_retrieval_evaluation_calculates_precision_recall_and_mrr(tmp_path):
    store, document, claim, evidence, _ = _stored_evidence(tmp_path)
    relevant = _retrieved(document, claim, evidence, store, 0.91)
    distractor = RetrievedEvidence(
        evidence_id="distractor",
        quote_text="Battery storage improved capacity.",
        passage_text="Battery storage improved capacity.",
        evidence_type="result",
        document_id="other",
        extraction_id="other",
        page_number=None,
        paragraph_number=1,
        section_path=(),
        char_start=0,
        char_end=35,
        similarity_score=0.8,
        claims=(),
        citations=(),
        source_locations=({"source_uri": "https://example.test/battery", "metadata": {}},),
        embedding_provenance={"backend": "test", "model": "test-v1", "semantic": True},
    )
    retriever = StaticRetriever({
        "photovoltaic efficiency": [distractor, relevant],
    })
    report = evaluate_retrieval(retriever, [{
        "case_id": "photovoltaic",
        "query": "photovoltaic efficiency",
        "expected_evidence": [{
            "source_uri": "https://example.test/photovoltaic",
            "quote_contains": "increased panel efficiency",
        }],
    }], k=2)

    assert report["precision_at_k"] == 0.5
    assert report["recall_at_k"] == 1.0
    assert report["mean_reciprocal_rank"] == 0.5
    assert report["hit_rate"] == 1.0


def test_citation_evaluation_measures_integrity_and_verification_coverage(tmp_path):
    store, _, claim, evidence, run = _stored_evidence(tmp_path)
    initial = evaluate_citation_integrity(store, [claim.claim_id])
    assert initial["integrity_pass_rate"] == 1.0
    assert initial["support_verification_coverage"] == 0.0

    citation = store.list_citations_for_claim(claim.claim_id)[0]
    record = CitationVerificationRecord.create(
        citation_id=citation["citation_id"],
        run_id=run.run_id,
        method="test",
        provider="test",
        model="test-model",
        model_version="test-build",
        prompt_version="test-v1",
        status="completed",
        verdict="supports",
        confidence=0.9,
        rationale="The source passage states the result.",
    )
    store.save_citation_verification(record)
    report = evaluate_citation_integrity(store, [claim.claim_id])

    assert report["integrity_pass_rate"] == 1.0
    assert report["support_verification_coverage"] == 1.0
    assert report["verification_status_counts"]["supported"] == 1


def test_synthesis_evaluation_measures_gold_references_and_source_support(tmp_path):
    store, document, claim, evidence, run = _stored_evidence(tmp_path)
    citation = store.list_citations_for_claim(claim.claim_id)[0]
    record = CitationVerificationRecord.create(
        citation_id=citation["citation_id"],
        run_id=run.run_id,
        method="test",
        provider="test",
        model="test-model",
        model_version="test-build",
        prompt_version="test-v1",
        status="completed",
        verdict="supports",
        confidence=0.93,
        rationale="The passage supports the extracted claim.",
    )
    store.save_citation_verification(record)

    synthesis_id = uuid4().hex
    store.save_research_synthesis({
        "synthesis_id": synthesis_id,
        "query": "What happened to panel efficiency?",
        "status": "completed",
        "answer": "Efficiency increased [E1].",
        "answer_evidence_refs": ["E1"],
        "evidence_aliases": {"E1": evidence.evidence_id},
        "provider": "test",
        "model": "test-model",
        "model_version": "test-build",
        "prompt_version": "test-v1",
        "embedding_backend": "test",
        "embedding_model": "test-v1",
        "retrieval_top_k": 5,
        "retrieval_min_score": 0.0,
        "limitations": [],
        "uncertainties": [],
        "unanswered_questions": [],
        "raw_response": "{}",
        "error": None,
        "created_at": "2026-01-01T00:00:00+00:00",
    }, [{
        "evidence_id": evidence.evidence_id,
        "alias": "E1",
        "rank": 1,
        "similarity_score": 0.91,
    }], [{
        "finding_id": uuid4().hex,
        "ordinal": 1,
        "finding_type": "agreement",
        "summary": "The evidence reports increased panel efficiency.",
        "confidence": 0.9,
        "rationale": "The linked source passage states the increase.",
        "claim_ids": [claim.claim_id],
        "evidence_ids": [evidence.evidence_id],
    }])

    report = evaluate_synthesis(
        store,
        synthesis_id,
        expected_answer_evidence=[{
            "source_uri": "https://example.test/photovoltaic",
            "quote_contains": "increased panel efficiency",
        }],
        expected_finding_types=["agreement"],
    )

    assert report["answer_reference_validity"] == 1.0
    assert report["answer_source_support_rate"] == 1.0
    assert report["finding_link_validity"] == 1.0
    assert report["answer_evidence_precision"] == 1.0
    assert report["answer_evidence_recall"] == 1.0
    assert report["finding_type_precision"] == 1.0
    assert report["finding_type_recall"] == 1.0
    assert "not an independent judgment" in report["faithfulness_note"]



def test_evaluation_dataset_rejects_missing_gold_selectors(tmp_path):
    dataset_path = tmp_path / "invalid.json"
    dataset_path.write_text(
        '{"schema_version": 1, "retrieval_cases": [{"query": "topic", "expected_evidence": []}]}',
        encoding="utf-8",
    )

    import pytest
    with pytest.raises(EvaluationDatasetError, match="expected_evidence selectors"):
        load_research_evaluation_dataset(dataset_path)
