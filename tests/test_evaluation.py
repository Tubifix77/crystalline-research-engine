from pathlib import Path
import hashlib
import json
import sqlite3
from uuid import uuid4

from cre.evaluation import (load_gold_evaluation_dataset, evaluate_human_answer_assessments,
                            validate_gold_source_provenance, evaluate_gold_run_metrics)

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



def _valid_gold_dataset():
    assessment = {
        "run_id": "run-1",
        "correctness": 3,
        "completeness": 2,
        "faithfulness": 3,
        "uncertainty_calibration": 2,
        "citation_entailment": "supports",
        "claim_assessments": [{
            "answer_claim_id": "claim-1",
            "claim_text": "The source reports abc.",
            "cited_evidence_ids": ["gold-e1"],
            "entailment": "supports",
            "rationale": "The citation directly supports the claim."
        }],
        "rationale": "The answer is supported by the frozen source."
    }
    return {
        "schema_version": 1,
        "dataset_id": "test-gold",
        "dataset_version": "1.0.0",
        "status": "frozen",
        "corpus_snapshot": {
            "snapshot_id": "snapshot-1",
            "source_manifest_sha256": "a" * 64,
            "extraction_version": "html-v4"
        },
        "split_policy": {
            "development_case_ids": ["case-1"],
            "test_case_ids": [],
            "frozen_at": "2027-01-02T00:00:00Z",
            "leakage_review": "Reviewed"
        },
        "cases": [{
            "case_id": "case-1",
            "question": "What does the source report?",
            "task_type": "single_source",
            "answerability": "answerable",
            "source_documents": [{
                "source_uri": "https://example.test/source",
                "document_id": "doc-1",
                "source_sha256": "b" * 64,
                "extracted_text_sha256": "c" * 64,
                "extraction_version": "test-v1",
                "extraction_method": "test"
            }],
            "gold_evidence": [{
                "evidence_id": "gold-e1",
                "source_uri": "https://example.test/source",
                "document_id": "doc-1",
                "passage_id": "passage-1",
                "char_start": 0,
                "char_end": 3,
                "exact_quote": "abc",
                "relevance_grade": 3,
                "proposition": "The source reports abc.",
                "relationship": "supports"
            }],
            "required_answer_facets": ["Report the source finding."],
            "material_qualifications": [],
            "known_contradictions": [],
            "known_gaps": [],
            "system_runs": [{
                "run_id": "run-1",
                "commit": "abc123",
                "model_provider": "test",
                "model": "test-model",
                "model_version": "1",
                "prompt_version": "1",
                "embedding_model": "test-embed",
                "retrieval_config": {},
                "answer": "The source reports abc.",
                "cited_evidence_ids": ["gold-e1"],
                "retrieved_passage_ids": ["passage-1"],
                "cited_passage_ids": ["passage-1"]
            }],
            "annotations": [
                {
                    "annotator_id": "annotator-a",
                    "evidence_labels": [{
                        "evidence_id": "gold-e1",
                        "relevance_grade": 3,
                        "relationship": "supports",
                        "rationale": "Direct statement."
                    }],
                    "answer_assessments": [assessment]
                },
                {
                    "annotator_id": "annotator-b",
                    "evidence_labels": [{
                        "evidence_id": "gold-e1",
                        "relevance_grade": 3,
                        "relationship": "supports",
                        "rationale": "Direct statement."
                    }],
                    "answer_assessments": [{
                        **assessment,
                        "correctness": 1,
                        "citation_entailment": "mixed",
                        "claim_assessments": [{
                            "answer_claim_id": "claim-1",
                            "claim_text": "The source reports abc.",
                            "cited_evidence_ids": ["gold-e1"],
                            "entailment": "mixed",
                            "rationale": "The cited evidence is incomplete."
                        }]
                    }]
                }
            ],
            "adjudication": {
                "status": "resolved",
                "adjudicator_id": "reviewer",
                "decisions": [],
                "rationale": "No material disagreement.",
                "adjudicated_at": "2027-01-02T00:00:00Z"
            }
        }]
    }


def test_human_gold_set_loader_and_aggregator(tmp_path):
    path = tmp_path / "gold.json"
    path.write_text(json.dumps(_valid_gold_dataset()), encoding="utf-8")

    dataset = load_gold_evaluation_dataset(path)
    report = evaluate_human_answer_assessments(dataset)

    assert report["case_count"] == 1
    assert report["answer_assessment_count"] == 2
    assert report["independently_annotated_case_count"] == 1
    assert report["mean_human_scores"]["correctness"] == 2.0
    assert report["mean_human_scores"]["faithfulness"] == 3.0
    assert report["citation_entailment_counts"]["supports"] == 1
    assert report["citation_entailment_counts"]["mixed"] == 1
    assert report["claim_assessment_count"] == 2
    assert report["claim_citation_entailment_counts"]["supports"] == 1
    assert report["claim_citation_entailment_counts"]["mixed"] == 1


def test_human_gold_set_rejects_draft_template(tmp_path):
    path = tmp_path / "draft.json"
    dataset = _valid_gold_dataset()
    dataset["status"] = "annotation_template_not_benchmark"
    path.write_text(json.dumps(dataset), encoding="utf-8")

    import pytest
    with pytest.raises(EvaluationDatasetError, match="status 'frozen'"):
        load_gold_evaluation_dataset(path)


def test_human_gold_set_rejects_overlapping_splits(tmp_path):
    path = tmp_path / "overlap.json"
    dataset = _valid_gold_dataset()
    dataset["split_policy"]["test_case_ids"] = ["case-1"]
    path.write_text(json.dumps(dataset), encoding="utf-8")

    import pytest
    with pytest.raises(EvaluationDatasetError, match="must not overlap"):
        load_gold_evaluation_dataset(path)



def _gold_workspace(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    database = tmp_path / "gold-workspace.sqlite3"
    store = SQLiteSourceStore(str(database))
    document = ingest_bytes(
        b"abc", "https://example.test/source", filename="source.txt"
    )
    store.save(document)
    with sqlite3.connect(database) as db:
        extraction = db.execute("""
            SELECT extraction_id, extracted_text, extractor_version, extraction_method
            FROM document_extractions WHERE document_id = ?
        """, (document.document_id,)).fetchone()
    text_hash = hashlib.sha256(extraction[1].encode("utf-8")).hexdigest()
    source_document = {
        "source_uri": "https://example.test/source",
        "document_id": document.document_id,
        "source_sha256": document.content_sha256,
        "extracted_text_sha256": text_hash,
        "extraction_version": extraction[2],
        "extraction_method": extraction[3],
    }
    dataset = _valid_gold_dataset()
    case = dataset["cases"][0]
    case["source_documents"] = [source_document]
    evidence = case["gold_evidence"][0]
    evidence.update({
        "source_uri": source_document["source_uri"],
        "document_id": document.document_id,
        "passage_id": document.spans[0].span_id,
        "char_start": 0,
        "char_end": 3,
        "exact_quote": "abc",
    })
    dataset["corpus_snapshot"]["extraction_version"] = extraction[2]
    manifest = [{
        "document_id": document.document_id,
        "source_uri": source_document["source_uri"],
        "source_sha256": source_document["source_sha256"],
        "extracted_text_sha256": text_hash,
        "extraction_version": extraction[2],
        "extraction_method": extraction[3],
    }]
    manifest_bytes = json.dumps(
        manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    dataset["corpus_snapshot"]["source_manifest_sha256"] = hashlib.sha256(
        manifest_bytes
    ).hexdigest()
    return database, dataset


def test_gold_provenance_validation_checks_workspace_hashes_quotes_and_offsets(tmp_path):
    database, dataset = _gold_workspace(tmp_path)
    path = tmp_path / "gold.json"
    path.write_text(json.dumps(dataset), encoding="utf-8")

    loaded = load_gold_evaluation_dataset(path)
    report = validate_gold_source_provenance(loaded, str(database))

    assert report["status"] == "PASS"
    assert report["source_document_count"] == 1
    assert report["evidence_span_count"] == 1


def test_gold_provenance_validation_rejects_tampered_quote_and_source_hash(tmp_path):
    import pytest
    from cre.evaluation import EvaluationDatasetError

    database, dataset = _gold_workspace(tmp_path)
    dataset["cases"][0]["gold_evidence"][0]["exact_quote"] = "abd"
    with pytest.raises(EvaluationDatasetError, match="quote/offset mismatch"):
        validate_gold_source_provenance(dataset, str(database))

    database2, dataset2 = _gold_workspace(tmp_path / "second")
    dataset2["cases"][0]["source_documents"][0]["source_sha256"] = "0" * 64
    with pytest.raises(EvaluationDatasetError, match="source-byte hash mismatch"):
        validate_gold_source_provenance(dataset2, str(database2))


def test_human_gold_set_rejects_duplicate_split_ids(tmp_path):
    import pytest
    path = tmp_path / "duplicate-split.json"
    dataset = _valid_gold_dataset()
    dataset["split_policy"]["development_case_ids"] = ["case-1", "case-1"]
    path.write_text(json.dumps(dataset), encoding="utf-8")

    with pytest.raises(EvaluationDatasetError, match="unique non-empty strings"):
        load_gold_evaluation_dataset(path)



def test_gold_run_metrics_measure_retrieval_and_citation_passage_coverage():
    dataset = _valid_gold_dataset()
    run = dataset["cases"][0]["system_runs"][0]
    run["retrieved_passage_ids"] = ["passage-1", "distractor"]
    run["cited_passage_ids"] = ["passage-1", "distractor"]

    report = evaluate_gold_run_metrics(dataset)

    assert report["case_run_count"] == 1
    assert report["macro_retrieval_precision"] == 0.5
    assert report["macro_retrieval_recall"] == 1.0
    assert report["macro_mean_reciprocal_rank"] == 1.0
    assert report["macro_citation_precision"] == 0.5
    assert report["macro_citation_recall"] == 1.0
