# src/cre/__init__.py

"""Crystalline Research Engine (CRE) package.

Provides the three main modules:
* core_storage – the lattice and knowledge node
* ingestion_security – topological gate verification
* interface – acoustic query engine

The public API is intentionally small; see the individual modules for implementation details.
"""

from .core_storage import PhaseChangeLattice, KnowledgeNode
from .ingestion_security import TopologicalGate
from .interface import AcousticQueryEngine
from .ingestion import IngestionError, SourceDocument, TextSpan, ingest_bytes, ingest_file, ingest_url
from .source_store import SQLiteSourceStore

__all__ = [
    "PhaseChangeLattice",
    "KnowledgeNode",
    "TopologicalGate",
    "AcousticQueryEngine",
    "IngestionError",
    "SourceDocument",
    "TextSpan",
    "ingest_bytes",
    "ingest_file",
    "ingest_url",
    "SQLiteSourceStore",
]
