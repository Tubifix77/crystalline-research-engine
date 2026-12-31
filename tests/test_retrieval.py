import sqlite3

import numpy as np
import pytest

from cre import (
    ClaimEvidenceLink,
    ClaimRecord,
    EmbeddingModelMismatchError,
    EvidenceRecord,
    ExtractionRun,
    NonSemanticEmbeddingError,
    ResearchIndexNotBuiltError,
    ResearchIndexStaleError,
    ResearchRetriever,
    SQLiteSourceStore,
    ingest_bytes,
)


class TokenEmbedder:
    vocabulary = ("cancer", "therapy", "quantum", "battery", "climate", "mortality")

    def __init__(self, model="test-embedding-v1", semantic=True):
        self.model = model
        self.semantic = semantic

    def __call__(self, sentences, *, return_metadata=False):
        vectors = []
        for sentence in sentences:
            lowered = sentence.lower()
            vectors.append([lowered.count(word) for word in self.vocabulary])
        matrix = np.asarray(vectors, dtype=np.float32)
        provenance = {
            "backend": "test-backend",
            "model": self.model,
            "semantic": self.semantic,
        }
        return (matrix, provenance) if return_metadata else matrix


def _add_evidence(store, text, source_uri):
    document = ingest_bytes(text.encode("utf-8"), source_uri, filename="paper.txt")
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
    return document, claim, evidence


def test_retriever_indexes_and_returns_source_linked_semantic_evidence(tmp_path):
    store = SQLiteSourceStore(str(tmp_path / "retrieval.sqlite3"))
    cancer_doc, cancer_claim, cancer_evidence = _add_evidence(
        store,
        "Cancer therapy reduced tumor growth and mortality.",
        "https://example.org/cancer-study",
    )
    _add_evidence(
        store,
        "Quantum battery storage improved energy capacity.",
        "https://example.org/battery-study",
    )
    retriever = ResearchRetriever(store, embedder=TokenEmbedder())

    index = retriever.build_index()
    results = retriever.search("cancer therapy mortality", top_k=2)

    assert index.evidence_indexed == 2
    assert index.backend == "test-backend"
    assert index.model == "test-embedding-v1"
    assert index.semantic is True
    assert len(results) == 2
    assert results[0].evidence_id == cancer_evidence.evidence_id
    assert results[0].document_id == cancer_doc.document_id
    assert results[0].claims[0]["claim_id"] == cancer_claim.claim_id
    assert results[0].quote_text == "Cancer therapy reduced tumor growth and mortality."
    assert results[0].source_locations[0]["source_uri"] == "https://example.org/cancer-study"
    assert results[0].embedding_provenance == {
        "backend": "test-backend", "model": "test-embedding-v1", "semantic": True
    }
    assert results[0].similarity_score > results[1].similarity_score


def test_retriever_detects_evidence_changes_after_indexing(tmp_path):
    store = SQLiteSourceStore(str(tmp_path / "stale.sqlite3"))
    _, _, evidence = _add_evidence(
        store, "Cancer therapy reduced tumor growth.", "file:///cancer.txt"
    )
    retriever = ResearchRetriever(store, embedder=TokenEmbedder())
    retriever.build_index()
    with sqlite3.connect(store.database_path) as db:
        db.execute(
            "UPDATE evidence_records SET quote_text = ? WHERE evidence_id = ?",
            ("Cancer therapy increased tumor growth.", evidence.evidence_id),
        )

    with pytest.raises(ResearchIndexStaleError, match="text changed"):
        retriever.search("cancer therapy")


def test_retriever_rejects_query_embedding_model_mismatch(tmp_path):
    store = SQLiteSourceStore(str(tmp_path / "model-mismatch.sqlite3"))
    _add_evidence(store, "Cancer therapy reduced tumor growth.", "file:///cancer.txt")
    embedder = TokenEmbedder(model="model-one")
    retriever = ResearchRetriever(store, embedder=embedder)
    retriever.build_index()
    embedder.model = "model-two"

    with pytest.raises(EmbeddingModelMismatchError, match="different embedding"):
        retriever.search("cancer therapy")


def test_retriever_refuses_non_semantic_vectors(tmp_path):
    store = SQLiteSourceStore(str(tmp_path / "non-semantic.sqlite3"))
    _add_evidence(store, "Cancer therapy reduced tumor growth.", "file:///cancer.txt")
    retriever = ResearchRetriever(
        store, embedder=TokenEmbedder(semantic=False)
    )

    with pytest.raises(NonSemanticEmbeddingError, match="semantic embeddings"):
        retriever.build_index()


def test_retriever_requires_an_index_before_searching(tmp_path):
    store = SQLiteSourceStore(str(tmp_path / "empty-index.sqlite3"))
    retriever = ResearchRetriever(store, embedder=TokenEmbedder())

    with pytest.raises(ResearchIndexNotBuiltError, match="build the evidence index"):
        retriever.search("cancer therapy")


def test_retriever_detects_new_evidence_added_after_indexing(tmp_path):
    store = SQLiteSourceStore(str(tmp_path / "new-evidence.sqlite3"))
    _add_evidence(store, "Cancer therapy reduced tumor growth.", "file:///cancer.txt")
    retriever = ResearchRetriever(store, embedder=TokenEmbedder())
    retriever.build_index()
    _add_evidence(store, "Cancer therapy improved survival.", "file:///second.txt")

    with pytest.raises(ResearchIndexStaleError, match="corpus changed"):
        retriever.search("cancer therapy")


def test_retriever_returns_empty_index_summary_for_empty_corpus(tmp_path):
    store = SQLiteSourceStore(str(tmp_path / "empty.sqlite3"))
    summary = ResearchRetriever(store, embedder=TokenEmbedder()).build_index()

    assert summary.evidence_indexed == 0
    assert summary.semantic is False
