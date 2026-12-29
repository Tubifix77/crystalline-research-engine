# src/cre/__init__.py

"""Crystalline Research Engine (CRE) package.

Provides the three main modules:
* core_storage – the lattice and knowledge node
* ingestion_security – topological gate verification
* interface – acoustic query engine

The package follows the layout described in the prompt and is fully type‑checked.
"""

from .core_storage import PhaseChangeLattice, KnowledgeNode
from .ingestion_security import TopologicalGate
from .interface import AcousticQueryEngine

__all__ = [
    "PhaseChangeLattice",
    "KnowledgeNode",
    "TopologicalGate",
    "AcousticQueryEngine",
]
