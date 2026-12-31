"""Semantic retrieval over provenance-linked research evidence."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from typing import Dict, Optional, Tuple

import numpy as np

from .embedding import embed_sentences


class ResearchRetrievalError(RuntimeError):
    """Base error for research evidence retrieval."""


class ResearchIndexNotBuiltError(ResearchRetrievalError):
    """Raised when the evidence corpus has not been indexed."""


class ResearchIndexStaleError(ResearchRetrievalError):
    """Raised when the stored evidence index no longer matches source records."""


class EmbeddingModelMismatchError(ResearchRetrievalError):
    """Raised when query and indexed evidence embeddings use different models."""


class NonSemanticEmbeddingError(ResearchRetrievalError):
    """Raised when a non-semantic vector backend is selected."""


@dataclass(frozen=True)
class EvidenceIndexSummary:
    evidence_indexed: int
    backend: Optional[str]
    model: Optional[str]
    dimension: int
    semantic: bool


@dataclass(frozen=True)
class RetrievedEvidence:
    evidence_id: str
    quote_text: str
    passage_text: str
    evidence_type: str
    document_id: str
    extraction_id: str
    page_number: Optional[int]
    paragraph_number: Optional[int]
    section_path: Tuple[str, ...]
    char_start: int
    char_end: int
    similarity_score: float
    claims: Tuple[dict, ...]
    citations: Tuple[dict, ...]
    source_locations: Tuple[dict, ...]
    embedding_provenance: Dict[str, object]


def _embedding_text(evidence: dict) -> str:
    return "Evidence excerpt:\n%s\n\nSource passage:\n%s" % (
        evidence["quote_text"], evidence["passage_text"]
    )


def _normalize_matrix(values, expected_rows: int) -> np.ndarray:
    matrix = np.asarray(values, dtype=np.float32)
    if matrix.ndim != 2 or matrix.shape[0] != expected_rows or matrix.shape[1] == 0:
        raise ValueError(
            "embedding backend returned shape %s; expected (%d, dimension)"
            % (matrix.shape, expected_rows)
        )
    if not np.all(np.isfinite(matrix)):
        raise ValueError("embedding backend returned non-finite values")
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    if np.any(norms <= 1e-8):
        raise ValueError("semantic retrieval cannot index zero-length vectors")
    return matrix / norms


class ResearchRetriever:
    """Build and query a semantic index of exact, source-linked evidence excerpts.

    Embeddings include both the excerpt and its source passage. Index entries
    retain backend/model provenance and a hash of the exact text embedded.
    """

    def __init__(self, store, *, embedder=None) -> None:
        self.store = store
        self.embedder = embedder or embed_sentences

    def _embed(self, texts):
        vectors, provenance = self.embedder(texts, return_metadata=True)
        if not isinstance(provenance, dict):
            raise ResearchRetrievalError("embedding backend did not return provenance")
        if not provenance.get("semantic"):
            raise NonSemanticEmbeddingError(
                "research retrieval requires semantic embeddings; random fallback is not accepted"
            )
        if not provenance.get("backend") or not provenance.get("model"):
            raise ResearchRetrievalError("semantic embedding provenance is incomplete")
        return _normalize_matrix(vectors, len(texts)), provenance

    def build_index(self) -> EvidenceIndexSummary:
        evidence_rows = self.store.list_all_evidence()
        if not evidence_rows:
            return EvidenceIndexSummary(0, None, None, 0, False)

        texts = [_embedding_text(row) for row in evidence_rows]
        vectors, provenance = self._embed(texts)
        now = datetime.now(timezone.utc).isoformat()
        backend = str(provenance["backend"])
        model = str(provenance["model"])
        dimension = int(vectors.shape[1])

        for evidence, text, vector in zip(evidence_rows, texts, vectors):
            self.store.save_evidence_embedding(
                evidence["evidence_id"],
                backend,
                model,
                True,
                dimension,
                vector.astype("<f4", copy=False).tobytes(),
                sha256(text.encode("utf-8")).hexdigest(),
                now,
            )

        return EvidenceIndexSummary(
            evidence_indexed=len(evidence_rows),
            backend=backend,
            model=model,
            dimension=dimension,
            semantic=True,
        )

    def search(
        self,
        query: str,
        *,
        top_k: int = 10,
        min_score: float = 0.0,
    ) -> Tuple[RetrievedEvidence, ...]:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("research query must be non-empty")
        if type(top_k) is not int or top_k <= 0:
            raise ValueError("top_k must be a positive integer")
        if not isinstance(min_score, (int, float)) or not -1.0 <= min_score <= 1.0:
            raise ValueError("min_score must be between -1 and 1")

        query_vectors, provenance = self._embed([query.strip()])
        backend, model = str(provenance["backend"]), str(provenance["model"])
        index_rows = self.store.list_evidence_embeddings(backend=backend, model=model)
        if not index_rows:
            existing = self.store.list_evidence_embeddings()
            if existing:
                raise EmbeddingModelMismatchError(
                    "stored evidence index uses a different embedding backend/model; rebuild it"
                )
            raise ResearchIndexNotBuiltError("build the evidence index before searching")

        if any(not row["semantic"] for row in index_rows):
            raise NonSemanticEmbeddingError("stored index contains non-semantic vectors")
        dimensions = {row["dimension"] for row in index_rows}
        if dimensions != {query_vectors.shape[1]}:
            raise EmbeddingModelMismatchError(
                "query embedding dimension does not match the stored evidence index"
            )

        evidence_rows = self.store.list_all_evidence()
        evidence_by_id = {row["evidence_id"]: row for row in evidence_rows}
        indexed_ids = {row["evidence_id"] for row in index_rows}
        current_ids = set(evidence_by_id)
        if indexed_ids != current_ids:
            raise ResearchIndexStaleError(
                "evidence corpus changed since indexing; rebuild the evidence index"
            )

        matrix = []
        for index_row in index_rows:
            evidence = evidence_by_id[index_row["evidence_id"]]
            text_hash = sha256(_embedding_text(evidence).encode("utf-8")).hexdigest()
            if text_hash != index_row["text_sha256"]:
                raise ResearchIndexStaleError(
                    "evidence text changed since indexing; rebuild the evidence index"
                )
            vector = np.frombuffer(index_row["vector"], dtype="<f4")
            if vector.size != index_row["dimension"] or not np.all(np.isfinite(vector)):
                raise ResearchIndexStaleError("stored evidence vector is malformed")
            matrix.append(vector)

        evidence_matrix = np.vstack(matrix)
        scores = evidence_matrix.dot(query_vectors[0])
        ranked = sorted(
            (
                (float(score), evidence_id)
                for score, evidence_id in zip(scores, [row["evidence_id"] for row in index_rows])
                if float(score) >= min_score
            ),
            reverse=True,
        )

        results = []
        for score, evidence_id in ranked[:top_k]:
            evidence = evidence_by_id[evidence_id]
            results.append(RetrievedEvidence(
                evidence_id=evidence_id,
                quote_text=evidence["quote_text"],
                passage_text=evidence["passage_text"],
                evidence_type=evidence["evidence_type"],
                document_id=evidence["document_id"],
                extraction_id=evidence["extraction_id"],
                page_number=evidence["page_number"],
                paragraph_number=evidence["paragraph_number"],
                section_path=tuple(evidence["section_path"]),
                char_start=evidence["char_start"],
                char_end=evidence["char_end"],
                similarity_score=score,
                claims=tuple(self.store.list_claims_for_evidence(evidence_id)),
                citations=tuple(self.store.list_citations_for_evidence(evidence_id)),
                source_locations=tuple(self.store.list_sources(evidence["document_id"])),
                embedding_provenance={
                    "backend": backend, "model": model, "semantic": True,
                },
            ))
        return tuple(results)
