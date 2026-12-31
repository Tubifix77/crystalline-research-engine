import json

from cre import (
    ClaimEvidenceLink,
    ClaimRecord,
    EvidenceRecord,
    ExtractionRun,
    ResearchSynthesisEngine,
    RetrievedEvidence,
    SQLiteSourceStore,
    generate_citations_for_claim,
    ingest_bytes,
)


class StaticRetriever:
    def __init__(self, store, results):
        self.store = store
        self.results = tuple(results)

    def search(self, query, *, top_k=10, min_score=0.0):
        return tuple(
            result for result in self.results
            if result.similarity_score >= min_score
        )[:top_k]


class FakeSynthesisClient:
    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error
        self.calls = []

    def chat(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return {"message": {"content": json.dumps(self.payload)}}


def _retrieval_fixture(tmp_path):
    store = SQLiteSourceStore(str(tmp_path / "synthesis.sqlite3"))
    results = []
    claims = []
    for index, (percent, url) in enumerate((
        (12, "https://example.org/study-a"),
        (10, "https://example.org/study-b"),
    )):
        text = (
            "The intervention reduced mortality by %d%% in older adults."
            % percent
        )
        document = ingest_bytes(text.encode(), url, filename="study-%d.txt" % index)
        store.save(document)
        span = document.spans[0]
        run = ExtractionRun.create("claim_evidence_extraction", "test-extractor")
        store.save_extraction_run(run)
        claim = ClaimRecord.from_text(
            text, span.span_id, run.run_id, claim_type="empirical"
        )
        evidence = EvidenceRecord.from_span(span, run.run_id)
        store.save_claim(claim)
        store.save_evidence(evidence)
        store.link_claim_evidence(ClaimEvidenceLink.create(
            claim.claim_id, evidence.evidence_id, run.run_id, stance="supports"
        ))
        generate_citations_for_claim(store, claim.claim_id)
        passage_record = store.get_passage(span.span_id)
        claims.append(claim)
        results.append(RetrievedEvidence(
            evidence_id=evidence.evidence_id,
            quote_text=evidence.quote_text,
            passage_text=span.text,
            evidence_type=evidence.evidence_type,
            document_id=document.document_id,
            extraction_id=passage_record["extraction_id"],
            page_number=span.page_number,
            paragraph_number=span.paragraph_number,
            section_path=span.section_path,
            char_start=evidence.char_start,
            char_end=evidence.char_end,
            similarity_score=0.93 - index * 0.08,
            claims=tuple(store.list_claims_for_evidence(evidence.evidence_id)),
            citations=tuple(store.list_citations_for_evidence(evidence.evidence_id)),
            source_locations=tuple(store.list_sources(document.document_id)),
            embedding_provenance={
                "backend": "test-backend", "model": "test-embedder", "semantic": True
            },
        ))
    return store, StaticRetriever(store, results), claims, results


def _valid_payload(claims, evidence_results):
    return {
        "answer": (
            "Both retrieved studies report reduced mortality in older adults, "
            "with effect estimates of 10–12% [E1] [E2]."
        ),
        "answer_evidence_refs": ["E1", "E2"],
        "findings": [
            {
                "type": "agreement",
                "summary": "Both studies report a reduction in mortality.",
                "claim_ids": [claims[0].claim_id, claims[1].claim_id],
                "evidence_refs": ["E1", "E2"],
                "confidence": 0.84,
                "rationale": "Each linked source passage reports a mortality reduction.",
            },
            {
                "type": "research_gap",
                "summary": "The retrieved records do not establish long-term durability.",
                "claim_ids": [],
                "evidence_refs": ["E1", "E2"],
                "confidence": 0.71,
                "rationale": "Neither supplied passage reports long-term follow-up.",
            },
        ],
        "limitations": ["The two studies report different effect estimates."],
        "uncertainties": ["Population differences may explain some variation."],
        "unanswered_questions": ["Do the effects persist beyond the reported follow-up?"],
    }


def test_synthesis_persists_answer_findings_and_evidence_links(tmp_path):
    store, retriever, claims, evidence_results = _retrieval_fixture(tmp_path)
    payload = _valid_payload(claims, evidence_results)
    client = FakeSynthesisClient(payload)
    engine = ResearchSynthesisEngine(
        retriever, "your-local-chat-model", client=client, model_version="test-build"
    )

    synthesis = engine.synthesize("What does the corpus say about mortality?")

    assert synthesis["status"] == "completed"
    assert "[E1]" in synthesis["answer"] and "[E2]" in synthesis["answer"]
    assert synthesis["answer_evidence_refs"] == ["E1", "E2"]
    assert synthesis["evidence_aliases"] == {
        "E1": evidence_results[0].evidence_id,
        "E2": evidence_results[1].evidence_id,
    }
    assert synthesis["embedding_backend"] == "test-backend"
    assert synthesis["embedding_model"] == "test-embedder"
    assert synthesis["model"] == "your-local-chat-model"
    assert synthesis["model_version"] == "test-build"
    assert synthesis["prompt_version"] == "evidence-synthesis-v1"
    assert synthesis["limitations"] == payload["limitations"]
    assert synthesis["uncertainties"] == payload["uncertainties"]
    assert synthesis["unanswered_questions"] == payload["unanswered_questions"]
    assert len(synthesis["evidence"]) == 2
    assert [row["rank"] for row in synthesis["evidence"]] == [1, 2]
    assert [row["alias"] for row in synthesis["evidence"]] == ["E1", "E2"]
    assert synthesis["evidence"][0]["source_locations"][0]["source_uri"] == "https://example.org/study-a"
    assert synthesis["evidence"][0]["citations"][0]["verification_status"] == "unverified"
    assert synthesis["evidence"][0]["claims"][0]["claim_id"] == claims[0].claim_id
    assert [item["finding_type"] for item in synthesis["findings"]] == [
        "agreement", "research_gap"
    ]
    assert synthesis["findings"][0]["claim_ids"] == [
        claims[0].claim_id, claims[1].claim_id
    ]
    assert set(synthesis["findings"][0]["evidence_ids"]) == {
        evidence_results[0].evidence_id, evidence_results[1].evidence_id
    }
    assert synthesis["findings"][0]["ordinal"] == 1
    assert len(client.calls) == 1
    assert "RETRIEVED_EVIDENCE" in client.calls[0]["messages"][1]["content"]


def test_synthesis_rejects_unknown_evidence_aliases_and_persists_failure(tmp_path):
    store, retriever, _, _ = _retrieval_fixture(tmp_path)
    payload = {
        "answer": "The result is clear [E99].",
        "answer_evidence_refs": ["E99"],
        "findings": [],
        "limitations": [],
        "uncertainties": [],
        "unanswered_questions": [],
    }
    engine = ResearchSynthesisEngine(
        retriever, "your-local-chat-model", client=FakeSynthesisClient(payload)
    )

    synthesis = engine.synthesize("What does the corpus say?")

    assert synthesis["status"] == "failed"
    assert "unknown evidence aliases" in synthesis["error"]
    assert synthesis["findings"] == []
    assert len(synthesis["evidence"]) == 2
    assert synthesis["answer_evidence_refs"] == []


def test_synthesis_rejects_findings_not_linked_to_their_claims(tmp_path):
    store, retriever, claims, _ = _retrieval_fixture(tmp_path)
    payload = _valid_payload(claims, [])
    payload["findings"][0]["evidence_refs"] = ["E1"]
    engine = ResearchSynthesisEngine(
        retriever, "your-local-chat-model", client=FakeSynthesisClient(payload)
    )

    synthesis = engine.synthesize("Compare the study claims.")

    assert synthesis["status"] == "failed"
    assert "does not link to claim" in synthesis["error"]


def test_synthesis_without_retrieved_evidence_does_not_call_model(tmp_path):
    store = SQLiteSourceStore(str(tmp_path / "no-evidence.sqlite3"))
    retriever = StaticRetriever(store, [])
    client = FakeSynthesisClient({"answer": "should not run"})
    engine = ResearchSynthesisEngine(
        retriever, "your-local-chat-model", client=client
    )

    synthesis = engine.synthesize("What does the corpus say?")

    assert synthesis["status"] == "insufficient_evidence"
    assert "No relevant source-grounded evidence" in synthesis["answer"]
    assert synthesis["answer_evidence_refs"] == []
    assert client.calls == []


def test_synthesis_context_limit_is_reported_without_truncating_sources(tmp_path):
    store, retriever, _, _ = _retrieval_fixture(tmp_path)
    client = FakeSynthesisClient({"answer": "unused"})
    engine = ResearchSynthesisEngine(
        retriever, "your-local-chat-model", client=client, max_context_chars=20
    )

    synthesis = engine.synthesize("What does the corpus say?")

    assert synthesis["status"] == "failed"
    assert "exceeds max_context_chars" in synthesis["error"]
    assert client.calls == []


def test_synthesis_model_failure_is_retained_as_failed_run(tmp_path):
    store, retriever, _, _ = _retrieval_fixture(tmp_path)
    client = FakeSynthesisClient(error=RuntimeError("chat model unavailable"))
    engine = ResearchSynthesisEngine(
        retriever, "your-local-chat-model", client=client
    )

    synthesis = engine.synthesize("What does the corpus say?")

    assert synthesis["status"] == "failed"
    assert "chat model unavailable" in synthesis["error"]
    assert len(synthesis["evidence"]) == 2
