import hashlib
import json

import pytest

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
from cre.lattice_export import export_lattice


class QueueVerifierClient:
    def __init__(self, payloads):
        self.payloads = list(payloads)

    def chat(self, **kwargs):
        return {"message": {"content": json.dumps(self.payloads.pop(0))}}


def _research_store(tmp_path):
    document = ingest_bytes(
        b"Results: the treatment reduced mortality by 12%. "
        b"The treatment increased adverse events.",
        "https://example.org/study",
        filename="study.txt",
    )
    store = SQLiteSourceStore(str(tmp_path / "research.sqlite3"))
    store.save(document)
    span = document.spans[0]
    run = ExtractionRun.create("claim_evidence_extraction", "fixture-extraction", provider="test-extractor")
    store.save_extraction_run(run)

    support_claim = ClaimRecord.from_text(
        "The treatment reduced mortality.",
        span.span_id,
        run.run_id,
        claim_type="empirical",
    )
    support_evidence = EvidenceRecord.from_span(
        span, run.run_id, quote_text="the treatment reduced mortality by 12%"
    )
    contradiction_claim = ClaimRecord.from_text(
        "The treatment reduced adverse events.",
        span.span_id,
        run.run_id,
        claim_type="empirical",
    )
    contradiction_evidence = EvidenceRecord.from_span(
        span, run.run_id, quote_text="The treatment increased adverse events."
    )

    for claim, evidence, stance in (
        (support_claim, support_evidence, "supports"),
        (contradiction_claim, contradiction_evidence, "contradicts"),
    ):
        store.save_claim(claim)
        store.save_evidence(evidence)
        store.link_claim_evidence(ClaimEvidenceLink.create(
            claim.claim_id, evidence.evidence_id, run.run_id, stance=stance,
            confidence=0.91, rationale="Explicit fixture relation.",
        ))
        generate_citations_for_claim(store, claim.claim_id)

    verifier = OllamaCitationSupportVerifier(
        "fixture-model",
        client=QueueVerifierClient([
            {"assessments": [{
                "evidence_id": support_evidence.evidence_id,
                "verdict": "supports",
                "confidence": 0.96,
                "rationale": "The exact passage supports the claim.",
            }]},
            {"assessments": [{
                "evidence_id": contradiction_evidence.evidence_id,
                "verdict": "contradicts",
                "confidence": 0.93,
                "rationale": "The passage reports the opposite outcome.",
            }]},
        ]),
        model_version="fixture-v1",
    )
    verifier.verify_claim_citations(store, support_claim.claim_id)
    verifier.verify_claim_citations(store, contradiction_claim.claim_id)
    return store, document, support_claim, contradiction_claim


def test_export_contains_typed_nodes_provenance_and_assessed_edges(tmp_path):
    store, document, support_claim, contradiction_claim = _research_store(tmp_path)
    output = tmp_path / "graph.json"

    summary = export_lattice(store.database_path, str(output))
    graph = json.loads(output.read_text(encoding="utf-8"))

    assert graph["schema_version"] == 1
    assert graph["graph_type"] == "research_evidence"
    assert summary["node_count"] == 5
    assert summary["edge_count"] == 4
    assert {node["type"] for node in graph["nodes"]} == {"claim", "evidence", "source"}

    nodes = {node["id"]: node for node in graph["nodes"]}
    support_node = nodes["claim:" + support_claim.claim_id]
    assert support_node["metadata"]["document_id"] == document.document_id
    evidence_nodes = [node for node in graph["nodes"] if node["type"] == "evidence"]
    assert all(node["metadata"]["char_end"] > node["metadata"]["char_start"] for node in evidence_nodes)
    assert any(node["metadata"]["quote_text"] == "The treatment increased adverse events." for node in evidence_nodes)

    relation_edges = [edge for edge in graph["edges"] if edge["type"] in {"supports", "contradicts"}]
    support_edge = next(edge for edge in relation_edges if edge["source"] == "claim:" + support_claim.claim_id)
    contradiction_edge = next(edge for edge in relation_edges if edge["source"] == "claim:" + contradiction_claim.claim_id)
    assert support_edge["assessment_state"] == "source_checked_model_assessed_support"
    assert support_edge["polarity"] == "attract"
    assert support_edge["metadata"]["extraction"]["method"] == "fixture-extraction"
    assert support_edge["metadata"]["extraction"]["provider"] == "test-extractor"
    assert support_edge["metadata"]["citations"][0]["effective_verdict"] == "supports"
    assert contradiction_edge["assessment_state"] == "source_checked_model_assessed_contradiction"
    assert contradiction_edge["polarity"] == "repel"
    assert contradiction_edge["metadata"]["citations"][0]["effective_verdict"] == "contradicts"

    provenance_edges = [edge for edge in graph["edges"] if edge["type"] == "provenance"]
    assert len(provenance_edges) == 2
    assert all(edge["polarity"] == "attract" for edge in provenance_edges)
    assert all(edge["metadata"]["integrity_status"] == "stored_source_match" for edge in provenance_edges)
    assert all(edge["metadata"]["verification_history"][0]["model"] == "fixture-model" for edge in provenance_edges)


def test_export_is_read_only_and_positions_are_stable(tmp_path):
    store, _, _, _ = _research_store(tmp_path)
    before = hashlib.sha256(open(store.database_path, "rb").read()).hexdigest()
    first_path = tmp_path / "first.json"
    second_path = tmp_path / "second.json"

    export_lattice(store.database_path, str(first_path))
    export_lattice(store.database_path, str(second_path))

    after = hashlib.sha256(open(store.database_path, "rb").read()).hexdigest()
    first = json.loads(first_path.read_text(encoding="utf-8"))
    second = json.loads(second_path.read_text(encoding="utf-8"))
    assert before == after
    assert [(n["id"], n["position"]) for n in first["nodes"]] == [
        (n["id"], n["position"]) for n in second["nodes"]
    ]
    assert [(e["id"], e["polarity"]) for e in first["edges"]] == [
        (e["id"], e["polarity"]) for e in second["edges"]
    ]


def test_export_document_filter_keeps_claim_evidence_closure(tmp_path):
    store, document, support_claim, contradiction_claim = _research_store(tmp_path)
    output = tmp_path / "filtered.json"

    export_lattice(
        store.database_path, str(output), document_ids=[document.document_id]
    )
    graph = json.loads(output.read_text(encoding="utf-8"))
    claim_ids = {node["metadata"]["claim_id"] for node in graph["nodes"] if node["type"] == "claim"}

    assert claim_ids == {support_claim.claim_id, contradiction_claim.claim_id}
    assert len([node for node in graph["nodes"] if node["type"] == "evidence"]) == 2
    assert len(graph["edges"]) == 4


def test_export_rejects_missing_database_without_creating_it(tmp_path):
    missing = tmp_path / "missing.sqlite3"
    with pytest.raises(FileNotFoundError, match="does not exist"):
        export_lattice(str(missing), str(tmp_path / "out.json"))
    assert not missing.exists()


def test_export_rejects_unknown_document_filter(tmp_path):
    store, _, _, _ = _research_store(tmp_path)
    with pytest.raises(ValueError, match="unknown document IDs"):
        export_lattice(
            store.database_path, str(tmp_path / "out.json"), document_ids=["missing"]
        )


def test_cli_export_lattice_uses_existing_database_without_initializing_it(tmp_path, capsys):
    from cre.research_cli import main

    store, _, _, _ = _research_store(tmp_path)
    output = tmp_path / "cli-lattice.json"
    code = main([
        "--db", store.database_path,
        "export-lattice",
        "--output", str(output),
    ])

    captured = capsys.readouterr()
    assert code == 0
    assert json.loads(captured.out)["schema_version"] == 1
    assert json.loads(output.read_text(encoding="utf-8"))["graph_type"] == "research_evidence"


def test_cli_export_lattice_does_not_create_a_missing_database(tmp_path, capsys):
    from cre.research_cli import main

    database = tmp_path / "missing.sqlite3"
    code = main([
        "--db", str(database),
        "export-lattice",
        "--output", str(tmp_path / "missing-export.json"),
    ])

    captured = capsys.readouterr()
    assert code == 1
    assert "does not exist" in captured.err
    assert not database.exists()


def test_unassessed_or_disagreeing_edges_never_receive_signed_forces(tmp_path):
    import sqlite3

    store, _, support_claim, contradiction_claim = _research_store(tmp_path)
    with sqlite3.connect(store.database_path) as db:
        support_citation = db.execute(
            "SELECT citation_id FROM citations WHERE claim_id = ?",
            (support_claim.claim_id,),
        ).fetchone()[0]
        db.execute(
            "DELETE FROM citation_verifications WHERE citation_id = ?",
            (support_citation,),
        )
        db.execute(
            "UPDATE citations SET verification_status = 'unverified' WHERE citation_id = ?",
            (support_citation,),
        )
        contradiction_citation = db.execute(
            "SELECT citation_id FROM citations WHERE claim_id = ?",
            (contradiction_claim.claim_id,),
        ).fetchone()[0]
        db.execute(
            "UPDATE citation_verifications SET verdict = 'supports' WHERE citation_id = ?",
            (contradiction_citation,),
        )
        db.execute(
            "UPDATE citations SET verification_status = 'supported' WHERE citation_id = ?",
            (contradiction_citation,),
        )

    output = tmp_path / "uncertain.json"
    export_lattice(store.database_path, str(output))
    graph = json.loads(output.read_text(encoding="utf-8"))
    relation_edges = [edge for edge in graph["edges"] if edge["type"] in {"supports", "contradicts"}]

    assert {edge["assessment_state"] for edge in relation_edges} == {
        "unassessed", "extraction_verification_disagreement"
    }
    assert all(edge["polarity"] == "neutral" for edge in relation_edges)


def test_export_rejects_output_path_that_would_overwrite_database(tmp_path):
    store, _, _, _ = _research_store(tmp_path)
    with pytest.raises(ValueError, match="must not overwrite"):
        export_lattice(store.database_path, store.database_path)



def test_integrity_failed_citation_never_creates_a_signed_support_edge(tmp_path):
    import sqlite3

    store, _, support_claim, _ = _research_store(tmp_path)
    with sqlite3.connect(store.database_path) as db:
        db.execute(
            "UPDATE citations SET integrity_status = 'source_hash_mismatch' WHERE claim_id = ?",
            (support_claim.claim_id,),
        )
    output = tmp_path / "integrity-failed.json"
    export_lattice(store.database_path, str(output))
    graph = json.loads(output.read_text(encoding="utf-8"))
    support_edge = next(
        edge for edge in graph["edges"]
        if edge["type"] == "supports" and edge["source"] == "claim:" + support_claim.claim_id
    )
    assert support_edge["assessment_state"] == "source_integrity_incomplete"
    assert support_edge["polarity"] == "neutral"


def test_export_rejects_unsupported_database_schema(tmp_path):
    import sqlite3

    store = SQLiteSourceStore(str(tmp_path / "unsupported-schema.sqlite3"))
    with sqlite3.connect(store.database_path) as db:
        db.execute("UPDATE schema_info SET version = 999")
    with pytest.raises(ValueError, match="unsupported research database schema version"):
        export_lattice(store.database_path, str(tmp_path / "out.json"))


def test_export_rejects_malformed_stored_json(tmp_path):
    import sqlite3

    store, _, support_claim, _ = _research_store(tmp_path)
    with sqlite3.connect(store.database_path) as db:
        db.execute(
            "UPDATE claims SET attributes_json = '{broken' WHERE claim_id = ?",
            (support_claim.claim_id,),
        )
    with pytest.raises(ValueError, match="invalid JSON stored in claims.attributes_json"):
        export_lattice(store.database_path, str(tmp_path / "out.json"))


def test_export_supports_an_empty_research_database(tmp_path):
    store = SQLiteSourceStore(str(tmp_path / "empty.sqlite3"))
    output = tmp_path / "empty.json"

    summary = export_lattice(store.database_path, str(output))
    graph = json.loads(output.read_text(encoding="utf-8"))

    assert summary["document_count"] == 0
    assert summary["node_count"] == 0
    assert summary["edge_count"] == 0
    assert graph["nodes"] == []
    assert graph["edges"] == []
