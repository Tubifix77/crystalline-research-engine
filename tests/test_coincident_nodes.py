import numpy as np
import pytest

from cre.core_storage import KnowledgeNode, PhaseChangeLattice


def test_coincident_nodes_separate_and_cm_preserved():
    lattice = PhaseChangeLattice()
    # Two nodes with same position
    pos = np.array([0.0, 0.0, 0.0])
    a = KnowledgeNode(id="a", embedding=np.array([1.0, 0.0, 0.0]), position=pos.copy(), velocity=np.array([0.0, 0.0, 0.0]))
    b = KnowledgeNode(id="b", embedding=np.array([0.9, 0.0, 0.0]), position=pos.copy(), velocity=np.array([0.0, 0.0, 0.0]))
    lattice.add_node(a)
    lattice.add_node(b)
    # Center of mass before
    cm_before = (a.position + b.position) / 2
    lattice.relax_step()
    # Nodes should no longer be coincident
    assert not np.allclose(a.position, b.position)
    # Center of mass should be unchanged
    cm_after = (a.position + b.position) / 2
    assert np.allclose(cm_before, cm_after, atol=1e-6)
    # Positions and velocities must be finite
    assert np.all(np.isfinite(a.position))
    assert np.all(np.isfinite(b.position))
    assert np.all(np.isfinite(a.velocity))
    assert np.all(np.isfinite(b.velocity))


def test_coincident_nodes_deterministic_direction():
    # Run twice with same initial state and ensure same positions after one step
    lattice1 = PhaseChangeLattice()
    lattice2 = PhaseChangeLattice()
    pos = np.array([1.0, 2.0, 3.0])
    a1 = KnowledgeNode(id="a", embedding=np.array([1.0, 0.0, 0.0]), position=pos.copy(), velocity=np.array([0.0, 0.0, 0.0]))
    b1 = KnowledgeNode(id="b", embedding=np.array([0.9, 0.0, 0.0]), position=pos.copy(), velocity=np.array([0.0, 0.0, 0.0]))
    a2 = KnowledgeNode(id="a", embedding=np.array([1.0, 0.0, 0.0]), position=pos.copy(), velocity=np.array([0.0, 0.0, 0.0]))
    b2 = KnowledgeNode(id="b", embedding=np.array([0.9, 0.0, 0.0]), position=pos.copy(), velocity=np.array([0.0, 0.0, 0.0]))
    lattice1.add_node(a1)
    lattice1.add_node(b1)
    lattice2.add_node(a2)
    lattice2.add_node(b2)
    lattice1.relax_step()
    lattice2.relax_step()
    assert np.allclose(a1.position, a2.position)
    assert np.allclose(b1.position, b2.position)

