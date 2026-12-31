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


def test_query_resonance_is_invariant_to_embedding_magnitude():
    lattice = PhaseChangeLattice()
    lattice.add_node(
        KnowledgeNode(id="unit", embedding=np.array([1.0, 0.0]), position=np.zeros(3))
    )
    lattice.add_node(
        KnowledgeNode(id="scaled", embedding=np.array([20.0, 0.0]), position=np.zeros(3))
    )

    results = AcousticQueryEngine(lattice).strike_query(
        np.array([5.0, 0.0]), np.zeros(3), steps=1
    )

    assert results[0].amplitude == pytest.approx(results[1].amplitude)
    assert results[0].amplitude == pytest.approx(1.0)


def test_zero_query_embedding_has_zero_resonance():
    lattice = PhaseChangeLattice()
    node = KnowledgeNode(
        id="node", embedding=np.array([1.0, 0.0]), position=np.zeros(3)
    )
    lattice.add_node(node)

    AcousticQueryEngine(lattice).strike_query(
        np.zeros(2), np.zeros(3), steps=1
    )

    assert node.amplitude == 0.0


def test_query_rejects_invalid_steps_and_dimensions():
    lattice = PhaseChangeLattice()
    lattice.add_node(
        KnowledgeNode(id="node", embedding=np.array([1.0, 0.0, 0.0]))
    )
    engine = AcousticQueryEngine(lattice)

    with pytest.raises(ValueError, match="non-negative integer"):
        engine.strike_query(np.ones(3), np.zeros(3), steps=-1)
    with pytest.raises(ValueError, match="dimension mismatch"):
        engine.strike_query(np.ones(2), np.zeros(3))


def test_query_rejects_invalid_origin_and_wave_speed():
    lattice = PhaseChangeLattice()
    with pytest.raises(ValueError, match="wave_speed"):
        AcousticQueryEngine(lattice, wave_speed=0)

    engine = AcousticQueryEngine(lattice)
    with pytest.raises(ValueError, match="origin_point"):
        engine.strike_query(np.ones(3), np.array([0.0, np.nan, 0.0]))
