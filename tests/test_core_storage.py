# tests/test_core_storage.py
"""Unit tests for the PhaseChangeLattice and KnowledgeNode."""

import numpy as np
import pytest

from cre.core_storage import KnowledgeNode, PhaseChangeLattice


def test_node_initialization():
    node = KnowledgeNode(
        id="test",
        embedding=np.array([1.0, 0.0, 0.0]),
        position=np.array([0.0, 0.0, 0.0]),
    )
    assert node.id == "test"
    assert node.velocity.tolist() == [0.0, 0.0, 0.0]
    assert node.mass == 1.0
    assert node.amplitude == 0.0


def test_add_node_and_edge():
    lattice = PhaseChangeLattice()
    a = KnowledgeNode(
        id="a",
        embedding=np.array([1.0, 0.0, 0.0]),
        position=np.array([0.0, 0.0, 0.0]),
    )
    b = KnowledgeNode(
        id="b",
        embedding=np.array([0.9, 0.0, 0.0]),
        position=np.array([1.0, 0.0, 0.0]),
    )
    lattice.add_node(a)
    lattice.add_node(b)
    assert ("a", "b") in lattice.edges
    # The edge weight is cosine similarity (1.0), minus the 0.72 cutoff.
    assert lattice.edges[("a", "b")] == pytest.approx(1.0 - 0.72)


def test_edge_similarity_is_invariant_to_embedding_magnitude():
    lattice = PhaseChangeLattice(baseline=0.8)
    lattice.add_node(KnowledgeNode(id="unit", embedding=np.array([1.0, 0.0])))
    lattice.add_node(KnowledgeNode(id="scaled", embedding=np.array([25.0, 0.0])))

    assert lattice.edges[("scaled", "unit")] == pytest.approx(0.2)


def test_zero_embedding_does_not_create_semantic_edges():
    lattice = PhaseChangeLattice(baseline=-0.5)
    lattice.add_node(KnowledgeNode(id="zero-a", embedding=np.zeros(2)))
    lattice.add_node(KnowledgeNode(id="zero-b", embedding=np.zeros(2)))

    assert lattice.edges == {}


def test_relax_step_energy_decreases():
    lattice = PhaseChangeLattice()
    for i in range(5):
        lattice.add_node(
            KnowledgeNode(
                id=f"n{i}",
                embedding=np.random.randn(3),
                position=np.random.randn(3),
            )
        )
    energy_before = lattice.total_energy()
    for _ in range(10):
        lattice.relax_step()
    energy_after = lattice.total_energy()
    assert energy_after <= energy_before + 1e-5


# Smoke test the snapshot method

def test_snapshot_contains_all_nodes():
    lattice = PhaseChangeLattice()
    for i in range(3):
        lattice.add_node(
            KnowledgeNode(
                id=f"n{i}",
                embedding=np.random.randn(3),
                position=np.random.randn(3),
            )
        )
    snap = lattice.snapshot()
    assert set(snap.keys()) == {"n0", "n1", "n2"}
    for nid, data in snap.items():
        assert "position" in data and len(data["position"]) == 3
        assert "amplitude" in data


@pytest.mark.parametrize(
    "kwargs",
    [
        {"mass": 0},
        {"mass": float("nan")},
        {"embedding": np.array([1.0, np.nan])},
        {"position": np.array([0.0, np.inf, 0.0])},
        {"velocity": np.array([0.0, 0.0])},
    ],
)
def test_node_rejects_invalid_state(kwargs):
    values = {
        "id": "invalid",
        "embedding": np.array([1.0, 0.0, 0.0]),
        "position": np.zeros(3),
        "velocity": np.zeros(3),
    }
    values.update(kwargs)
    with pytest.raises(ValueError):
        KnowledgeNode(**values)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"dt": 0},
        {"dt": -0.1},
        {"dt": float("nan")},
        {"damping": -0.1},
        {"damping": 1.1},
        {"baseline": 1.1},
    ],
)
def test_lattice_rejects_invalid_parameters(kwargs):
    with pytest.raises(ValueError):
        PhaseChangeLattice(**kwargs)


def test_lattice_rejects_mismatched_embedding_dimensions():
    lattice = PhaseChangeLattice()
    lattice.add_node(
        KnowledgeNode(id="first", embedding=np.array([1.0, 0.0, 0.0]))
    )
    with pytest.raises(ValueError, match="embedding dimension mismatch"):
        lattice.add_node(
            KnowledgeNode(id="second", embedding=np.array([1.0, 0.0]))
        )
    assert set(lattice.nodes) == {"first"}
