# src/cre/__init__.py

"""Crystalline Research Engine (CRE) package.

Provides the three main modules:
* core_storage – the lattice and knowledge node
* ingestion_security – topological gate verification
* interface – acoustic query engine

The public API is intentionally small; see the individual modules for implementation details.
"""

from .core_storage import PhaseChangeLattice, KnowledgeNode
from .assistant import ResearchAssistant
from .evaluation import (
    EvaluationDatasetError, evaluate_citation_integrity, evaluate_retrieval,
    evaluate_synthesis, load_research_evaluation_dataset,
)
from .ingestion_security import TopologicalGate
from .interface import AcousticQueryEngine
from .ingestion import (
    IngestionBatchResult, IngestionError, IngestionFailure, SourceDocument,
    TextSpan, ingest_bytes, ingest_file, ingest_many, ingest_url,
)
from .source_store import SQLiteSourceStore
from .synthesis import FINDING_TYPES, ResearchSynthesisEngine, ResearchSynthesisError
from .retrieval import (
    EmbeddingModelMismatchError, EvidenceIndexSummary, NonSemanticEmbeddingError,
    ResearchIndexNotBuiltError, ResearchIndexStaleError, ResearchRetriever,
    ResearchRetrievalError, RetrievedEvidence,
)
from .claim_extraction import ClaimExtractionError, ExtractionSummary, OllamaClaimEvidenceExtractor
from .citations import (
    CitationGenerationSummary, CitationRecord, CitationVerificationRecord,
    generate_citations_for_claim,
)
from .citation_verification import (
    CitationSupportSummary, CitationVerificationError, OllamaCitationSupportVerifier,
)
from .research_records import (
    ClaimEvidenceLink, ClaimMethodLink, ClaimRecord, EvidenceRecord,
    ExtractionRun, ResearchMethod,
)

__all__ = [
    "ResearchAssistant",
    "EvaluationDatasetError",
    "load_research_evaluation_dataset",
    "evaluate_retrieval",
    "evaluate_citation_integrity",
    "evaluate_synthesis",
    "PhaseChangeLattice",
    "KnowledgeNode",
    "TopologicalGate",
    "AcousticQueryEngine",
    "IngestionError",
    "IngestionFailure",
    "IngestionBatchResult",
    "SourceDocument",
    "TextSpan",
    "ingest_bytes",
    "ingest_file",
    "ingest_many",
    "ingest_url",
    "SQLiteSourceStore",
    "ResearchRetriever",
    "RetrievedEvidence",
    "EvidenceIndexSummary",
    "ResearchRetrievalError",
    "ResearchIndexNotBuiltError",
    "ResearchIndexStaleError",
    "EmbeddingModelMismatchError",
    "NonSemanticEmbeddingError",
    "ResearchSynthesisEngine",
    "ResearchSynthesisError",
    "FINDING_TYPES",
    "ExtractionRun",
    "ClaimRecord",
    "EvidenceRecord",
    "ClaimEvidenceLink",
    "ResearchMethod",
    "ClaimMethodLink",
    "ClaimExtractionError",
    "ExtractionSummary",
    "OllamaClaimEvidenceExtractor",
    "CitationRecord",
    "CitationGenerationSummary",
    "generate_citations_for_claim",
    "CitationVerificationRecord",
    "CitationSupportSummary",
    "CitationVerificationError",
    "OllamaCitationSupportVerifier",
]
