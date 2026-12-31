import json

from cre import ResearchAssistant
from cre.research_cli import main


class StaticClient:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def chat(self, **kwargs):
        self.calls.append(kwargs)
        return {"message": {"content": json.dumps(self.payload)}}


class TinyEmbedder:
    def __call__(self, texts, *, return_metadata=False):
        import numpy as np
        vectors = []
        for text in texts:
            lowered = text.lower()
            vectors.append([
                lowered.count("cancer"),
                lowered.count("therapy"),
                lowered.count("mortality"),
                lowered.count("tumor"),
            ])
        provenance = {"backend": "test", "model": "tiny-v1", "semantic": True}
        matrix = np.asarray(vectors, dtype=np.float32)
        return (matrix, provenance) if return_metadata else matrix


def _claim_payload(passage):
    quote = passage
    return {
        "claims": [{
            "text": "Cancer therapy reduced tumor growth.",
            "claim_type": "empirical",
            "evidence": [{
                "quote": quote,
                "start": 0,
                "end": len(passage),
                "stance": "supports",
                "confidence": 0.9,
                "rationale": "The passage states the result.",
                "evidence_type": "result",
            }],
            "methods": [],
        }]
    }


def _source(tmp_path):
    path = tmp_path / "cancer-study.txt"
    path.write_text("Cancer therapy reduced tumor growth.", encoding="utf-8")
    return path


def test_assistant_ingests_multiple_sources_and_reports_failures(tmp_path):
    assistant = ResearchAssistant(str(tmp_path / "workspace.sqlite3"))
    good_path = _source(tmp_path)
    result = assistant.ingest_sources([
        str(good_path), str(tmp_path / "missing.txt")
    ])

    assert len(result["documents"]) == 1
    assert len(result["failures"]) == 1
    document = assistant.store.get_document(result["documents"][0]["document_id"])
    assert document["extracted_text"] == "Cancer therapy reduced tumor growth."
    assert document["original_content"] == good_path.read_bytes()


def test_assistant_extracts_claims_and_generates_citations(tmp_path):
    passage = "Cancer therapy reduced tumor growth."
    assistant = ResearchAssistant(
        str(tmp_path / "extract.sqlite3"),
        claim_client=StaticClient(_claim_payload(passage)),
    )
    document = assistant.ingest_sources([str(_source(tmp_path))])["documents"][0]

    result = assistant.extract_document(
        document["document_id"], "test-extractor-model"
    )

    assert result["extraction"]["claims_saved"] == 1
    assert len(result["claims"]) == 1
    assert result["claims"][0]["text"] == "Cancer therapy reduced tumor growth."
    assert result["citation_summaries"][0]["citations_created"] == 1
    citations = assistant.store.list_citations_for_claim(result["claims"][0]["claim_id"])
    assert citations[0]["integrity_status"] == "stored_source_match"


def test_assistant_verifies_document_claims_and_inspects_evidence(tmp_path):
    passage = "Cancer therapy reduced tumor growth."
    claim_client = StaticClient(_claim_payload(passage))
    assistant = ResearchAssistant(
        str(tmp_path / "verify.sqlite3"),
        claim_client=claim_client,
    )
    document = assistant.ingest_sources([str(_source(tmp_path))])["documents"][0]
    extraction = assistant.extract_document(document["document_id"], "extract-model")
    claim_id = extraction["claims"][0]["claim_id"]
    evidence_id = assistant.store.list_evidence_for_claim(claim_id)[0]["evidence_id"]
    verifier_payload = {
        "assessments": [{
            "evidence_id": evidence_id,
            "verdict": "supports",
            "confidence": 0.92,
            "rationale": "The excerpt states the claimed outcome.",
        }]
    }
    assistant.verifier_client = StaticClient(verifier_payload)

    summaries = assistant.verify_document(document["document_id"], "verify-model")
    inspected = assistant.inspect_evidence(evidence_id)

    assert summaries[0]["supported_count"] == 1
    assert inspected["evidence"]["evidence_id"] == evidence_id
    assert inspected["claims"][0]["claim_id"] == claim_id
    assert inspected["citations"][0]["verification_status"] == "supported"
    assert inspected["source_locations"][0]["source_uri"].startswith("file://")


def test_assistant_builds_index_and_asks_with_persisted_evidence(tmp_path):
    passage = "Cancer therapy reduced tumor growth."
    synthesis_client = StaticClient({
        "answer": "The stored source reports reduced tumor growth [E1].",
        "answer_evidence_refs": ["E1"],
        "findings": [],
        "limitations": ["Only one source is currently indexed."],
        "uncertainties": ["The corpus does not establish generalizability."],
        "unanswered_questions": ["Does the result replicate in other populations?"],
    })
    assistant = ResearchAssistant(
        str(tmp_path / "ask.sqlite3"),
        claim_client=StaticClient(_claim_payload(passage)),
        embedder=TinyEmbedder(),
        synthesis_client=synthesis_client,
    )
    document = assistant.ingest_sources([str(_source(tmp_path))])["documents"][0]
    assistant.extract_document(document["document_id"], "extract-model")
    index = assistant.build_index()
    synthesis = assistant.ask("What happened to tumor growth?", "synthesis-model")

    assert index["evidence_indexed"] == 1
    assert synthesis["status"] == "completed"
    assert "[E1]" in synthesis["answer"]
    assert synthesis["evidence"][0]["source_locations"][0]["source_uri"].startswith("file://")
    assert assistant.inspect_synthesis(synthesis["synthesis_id"])["status"] == "completed"


def test_one_command_workflow_runs_ingestion_through_synthesis(tmp_path):
    passage = "Cancer therapy reduced tumor growth."
    assistant = ResearchAssistant(
        str(tmp_path / "workflow.sqlite3"),
        embedder=TinyEmbedder(),
        claim_client=StaticClient(_claim_payload(passage)),
        synthesis_client=StaticClient({
            "answer": "The source reports reduced tumor growth [E1].",
            "answer_evidence_refs": ["E1"],
            "findings": [],
            "limitations": [],
            "uncertainties": [],
            "unanswered_questions": [],
        }),
    )

    result = assistant.run_workflow(
        [str(_source(tmp_path))],
        "What happened to tumor growth?",
        extraction_model="extract-model",
        synthesis_model="synthesis-model",
    )

    assert result["status"] == "completed"
    assert result["index"]["evidence_indexed"] == 1
    assert result["synthesis"]["status"] == "completed"


def test_cli_lists_workspace_syntheses_and_reports_missing_ids(tmp_path, capsys):
    database = str(tmp_path / "cli.sqlite3")

    assert main(["--db", database, "list"]) == 0
    assert json.loads(capsys.readouterr().out) == []

    assert main(["--db", database, "show", "missing-synthesis"]) == 1
    error = json.loads(capsys.readouterr().err)
    assert error["error"] == "ValueError"



def test_cli_supports_workspace_integrity_check_and_backup(tmp_path, capsys):
    database = str(tmp_path / "workspace.sqlite3")
    backup = str(tmp_path / "backup" / "workspace.sqlite3")

    assert main(["--db", database, "check"]) == 0
    check = json.loads(capsys.readouterr().out)
    assert check["integrity_ok"] is True
    assert check["foreign_key_violations"] == []

    assert main(["--db", database, "backup", "--output", backup]) == 0
    backup_result = json.loads(capsys.readouterr().out)
    assert backup_result["backup_path"] == backup
    assert (tmp_path / "backup" / "workspace.sqlite3").is_file()
