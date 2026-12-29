# tests/test_interface.py
"""Unit tests for AcousticQueryEngine."""

import numpy as np
import pytest

from cre.core_storage import KnowledgeNode, PhaseChangeLattice
from cre.interface import AcousticQueryEngine


def test_query_returns_sorted_nodes():
    lattice = PhaseChangeLattice()
    for i in range(5):
        lattice.add_node(
            KnowledgeNode(
                id=f"n{i}",
                embedding=np.random.randn(3),
                position=np.random.randn(3),
            )
        )
    engine = AcousticQueryEngine(lattice)
    results = engine.strike_query(np.random.randn(3), np.zeros(3), steps=10)
    # amplitudes should be non‑negative
    assert all(n.amplitude >= 0 for n in results)
    # order should be descending
    amps = [n.amplitude for n in results]
    assert amps == sorted(amps, reverse=True)
