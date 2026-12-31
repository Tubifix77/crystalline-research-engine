import json

from cre import (
    OllamaClaimEvidenceExtractor,
    SQLiteSourceStore,
    ingest_bytes,
)


class FakeOllamaClient:
    def __init__(self, payloads=None, error=None):
        self.payloads = list(payloads or [])
        self.error = error
        self.calls = []

    def chat(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        payload = self.payloads.pop(0)
        if isinstance(payload, BaseException):
            raise payload
        return {"message": {"content": json.dumps(payload)}}


def _store_document(tmp_path, text):
    document = ingest_bytes(
        text.encode("utf-8"), "file:///study.txt", filename="study.txt"
    )
    store = SQLiteSourceStore(str(tmp_path / "claims.sqlite3"))
    store.save(document)
    return document, store


def test_ollama_extraction_saves_claims_evidence_methods_and_raw_output(tmp_path):
    text = (
        "Results show the treatment reduced mortality by 12% "
        "in a randomized controlled trial."
    )
    document, store = _store_document(tmp_path, text)
    evidence_quote = "the treatment reduced mortality by 12%"
    method_quote = "randomized controlled trial"
    payload = {
        "claims": [{
            "text": "The treatment reduced mortality by 12%.",
            "claim_type": "empirical",
            "evidence": [{
                "quote": evidence_quote,
                "start": 0,
                "end": 5,
                "stance": "supports",
                "confidence": 0.91,
                "rationale": "The passage states the outcome and effect size.",
                "evidence_type": "result",
            }],
            "methods": [{
                "name": "Randomized controlled trial",
                "method_type": "experimental",
                "description": "Participants were assigned to study groups.",
                "quote": method_quote,
                "start": 0,
                "end": 5,
                "relation_type": "evaluated_by",
            }],
        }]
    }
    client = FakeOllamaClient([payload])
    extractor = OllamaClaimEvidenceExtractor(
        "qwen2.5:7b", client=client, model_version="test-build"
    )

    summary = extractor.extract_document(store, document.document_id)

    assert summary.passages_processed == 1
    assert summary.passages_failed == 0
    assert summary.passages_skipped == 0
    assert summary.claims_saved == 1
    assert summary.evidence_saved == 1
    assert summary.methods_saved == 1
    assert len(summary.warnings) == 2
    assert len(client.calls) == 1
    assert client.calls[0]["model"] == "qwen2.5:7b"
    assert client.calls[0]["format"] == "json"
    assert text in client.calls[0]["messages"][1]["content"]

    claims = store.list_claims_for_document(document.document_id)
    assert len(claims) == 1
    claim_id = claims[0]["claim_id"]
    assert claims[0]["text"] == "The treatment reduced mortality by 12%."
    assert claims[0]["origin_span_id"] == document.spans[0].span_id

    evidence = store.list_evidence_for_claim(claim_id)
    assert len(evidence) == 1
    assert evidence[0]["quote_text"] == evidence_quote
    assert document.extracted_text[
        evidence[0]["char_start"]:evidence[0]["char_end"]
    ] == evidence_quote
    assert evidence[0]["stance"] == "supports"
    assert evidence[0]["confidence"] == 0.91

    methods = store.list_methods_for_document(document.document_id)
    assert len(methods) == 1
    assert methods[0]["name"] == "Randomized controlled trial"
    assert store.list_claim_methods(claim_id)[0]["relation_type"] == "evaluated_by"

    run = store.get_extraction_run(summary.run_id)
    assert run["status"] == "completed"
    assert run["provider"] == "ollama"
    assert run["model"] == "qwen2.5:7b"
    assert run["model_version"] == "test-build"
    assert run["prompt_version"] == "claim-evidence-v1"
    assert run["configuration"]["source_extraction_id"]

    run_passages = store.list_extraction_run_passages(summary.run_id)
    assert len(run_passages) == 1
    assert run_passages[0]["status"] == "completed"
    assert json.loads(run_passages[0]["raw_response"]) == payload


def test_ollama_extraction_rejects_non_source_quotes_and_keeps_raw_response(tmp_path):
    text = "The observed outcome improved in the treatment group."
    document, store = _store_document(tmp_path, text)
    payload = {
        "claims": [{
            "text": "The treatment cured every participant.",
            "claim_type": "empirical",
            "evidence": [{
                "quote": "The treatment cured every participant.",
                "start": 0,
                "end": 38,
                "stance": "supports",
            }],
        }]
    }
    extractor = OllamaClaimEvidenceExtractor(
        "qwen2.5:7b", client=FakeOllamaClient([payload])
    )

    summary = extractor.extract_document(store, document.document_id)

    assert summary.claims_saved == 0
    assert summary.evidence_saved == 0
    assert summary.passages_failed == 1
    assert "not an exact substring" in summary.failures[0]
    assert store.list_claims_for_document(document.document_id) == []
    run = store.get_extraction_run(summary.run_id)
    assert run["status"] == "failed"
    passage_run = store.list_extraction_run_passages(summary.run_id)[0]
    assert passage_run["status"] == "failed"
    assert json.loads(passage_run["raw_response"]) == payload


def test_ollama_extraction_accepts_passages_with_no_claims(tmp_path):
    document, store = _store_document(tmp_path, "A heading without a factual claim.")
    extractor = OllamaClaimEvidenceExtractor(
        "qwen2.5:7b", client=FakeOllamaClient([{"claims": []}])
    )

    summary = extractor.extract_document(store, document.document_id)

    assert summary.claims_saved == 0
    assert summary.passages_failed == 0
    assert store.get_extraction_run(summary.run_id)["status"] == "completed"
    assert store.list_extraction_run_passages(summary.run_id)[0]["status"] == "completed"


def test_ollama_extraction_skips_passages_over_configured_limit(tmp_path):
    document, store = _store_document(tmp_path, "This passage is longer than five characters.")
    client = FakeOllamaClient([{"claims": []}])
    extractor = OllamaClaimEvidenceExtractor(
        "qwen2.5:7b", client=client, max_passage_chars=5
    )

    summary = extractor.extract_document(store, document.document_id)

    assert summary.passages_processed == 0
    assert summary.passages_skipped == 1
    assert summary.passages_failed == 0
    assert client.calls == []
    assert store.get_extraction_run(summary.run_id)["status"] == "failed"
    assert store.list_extraction_run_passages(summary.run_id)[0]["status"] == "skipped"


def test_ollama_extraction_records_model_call_failures(tmp_path):
    document, store = _store_document(tmp_path, "A source passage.")
    extractor = OllamaClaimEvidenceExtractor(
        "qwen2.5:7b", client=FakeOllamaClient(error=RuntimeError("model unavailable"))
    )

    summary = extractor.extract_document(store, document.document_id)

    assert summary.passages_failed == 1
    assert "model unavailable" in summary.failures[0]
    assert store.get_extraction_run(summary.run_id)["status"] == "failed"
    assert store.list_extraction_run_passages(summary.run_id)[0]["status"] == "failed"


def test_ollama_extractor_requires_a_model_name():
    import pytest
    with pytest.raises(ValueError, match="model name"):
        OllamaClaimEvidenceExtractor("")


def test_ollama_extraction_emits_passage_progress(tmp_path):
    document, store = _store_document(tmp_path, "A source passage.")
    events = []
    extractor = OllamaClaimEvidenceExtractor(
        "qwen2.5:7b", client=FakeOllamaClient([{"claims": []}]),
        progress_callback=events.append,
    )

    summary = extractor.extract_document(store, document.document_id)

    assert summary.passages_processed == 1
    assert [event["status"] for event in events] == ["started", "completed"]
    assert events[0]["passage_index"] == 1
    assert events[0]["passage_total"] == 1


def test_ollama_extractor_rejects_non_positive_request_timeout():
    import pytest
    with pytest.raises(ValueError, match="request_timeout"):
        OllamaClaimEvidenceExtractor("qwen2.5:7b", request_timeout=0)


def test_ollama_client_receives_configured_request_timeout(monkeypatch):
    import sys
    from types import SimpleNamespace

    captured = {}

    def fake_client(**kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setitem(sys.modules, "ollama", SimpleNamespace(Client=fake_client))
    extractor = OllamaClaimEvidenceExtractor("qwen2.5:7b", request_timeout=42.5)

    extractor._client()

    assert captured == {"timeout": 42.5}



def test_ollama_extraction_resume_skips_completed_and_retries_failed_passages(tmp_path):
    text = "First research finding is established.\n\nSecond research finding is reported."
    document, store = _store_document(tmp_path, text)
    assert len(document.spans) == 2

    initial_client = FakeOllamaClient([
        {"claims": []},
        RuntimeError("temporary model failure"),
    ])
    extractor = OllamaClaimEvidenceExtractor(
        "qwen2.5:7b",
        client=initial_client,
        model_version="test-build",
    )
    initial = extractor.extract_document(store, document.document_id)

    assert initial.passages_processed == 2
    assert initial.passages_failed == 1
    assert store.get_extraction_run(initial.run_id)["status"] == "failed"
    initial_statuses = {
        item["span_id"]: item["status"]
        for item in store.list_extraction_run_passages(initial.run_id)
    }
    assert list(initial_statuses.values()).count("completed") == 1
    assert list(initial_statuses.values()).count("failed") == 1

    resume_client = FakeOllamaClient([{"claims": []}])
    resumer = OllamaClaimEvidenceExtractor(
        "qwen2.5:7b",
        client=resume_client,
        model_version="test-build",
    )
    resumed = resumer.extract_document(
        store,
        document.document_id,
        resume_run_id=initial.run_id,
    )

    assert resumed.run_id == initial.run_id
    assert resumed.passages_processed == 1
    assert resumed.passages_failed == 0
    assert resumed.passages_skipped == 1
    assert len(resume_client.calls) == 1
    final_statuses = store.list_extraction_run_passages(initial.run_id)
    assert len(final_statuses) == 2
    assert all(item["status"] == "completed" for item in final_statuses)
    run = store.get_extraction_run(initial.run_id)
    assert run["status"] == "completed"
    assert run["model"] == "qwen2.5:7b"
    assert run["model_version"] == "test-build"
    assert run["configuration"]["source_extraction_id"] == store.list_passages(document.document_id)[0]["extraction_id"]


def test_ollama_extraction_resume_rejects_changed_model_or_completed_run(tmp_path):
    document, store = _store_document(tmp_path, "A source passage.")
    failed = OllamaClaimEvidenceExtractor(
        "qwen2.5:7b",
        client=FakeOllamaClient(error=RuntimeError("temporary model failure")),
        model_version="test-build",
    ).extract_document(store, document.document_id)

    import pytest
    with pytest.raises(RuntimeError, match="model and model version"):
        OllamaClaimEvidenceExtractor(
            "gemma2:9b",
            client=FakeOllamaClient([]),
            model_version="test-build",
        ).extract_document(
            store, document.document_id, resume_run_id=failed.run_id
        )

    completed = OllamaClaimEvidenceExtractor(
        "qwen2.5:7b",
        client=FakeOllamaClient([{"claims": []}]),
        model_version="test-build",
    ).extract_document(store, document.document_id)
    with pytest.raises(RuntimeError, match="completed extraction runs"):
        OllamaClaimEvidenceExtractor(
            "qwen2.5:7b",
            client=FakeOllamaClient([]),
            model_version="test-build",
        ).extract_document(
            store, document.document_id, resume_run_id=completed.run_id
        )
