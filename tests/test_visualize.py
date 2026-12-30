import json

import numpy as np

import visualize


def test_default_documents_build_the_expected_lattice(monkeypatch):
    monkeypatch.setattr(
        visualize,
        "embed_sentences",
        lambda texts: np.ones((len(texts), 4), dtype=float),
    )

    lattice = visualize.build_lattice(visualize.DOCUMENTS)

    assert len(lattice.nodes) == 14
    assert {node.metadata["topic"] for node in lattice.nodes.values()} == {
        "Quantum",
        "Quantum (Contradiction)",
        "CRISPR",
        "CRISPR (Contradiction)",
        "Batteries",
        "Batteries (Contradiction)",
        "Direct Contradiction",
    }


def test_save_lattice_state_does_not_mutate_nodes(tmp_path):
    monkeypatch_embedding = np.array([1.0, 0.0, 0.0])
    from cre.core_storage import KnowledgeNode, PhaseChangeLattice

    lattice = PhaseChangeLattice()
    node = KnowledgeNode(
        id="sample",
        embedding=monkeypatch_embedding.copy(),
        position=np.array([1.0, 2.0, 3.0]),
        velocity=np.array([0.1, 0.2, 0.3]),
        metadata={"topic": "Test"},
    )
    lattice.add_node(node)
    original_embedding = node.embedding.copy()
    original_position = node.position.copy()
    original_velocity = node.velocity.copy()

    output_path = tmp_path / "lattice.json"
    visualize.save_lattice_state(lattice, output_path)

    assert isinstance(node.embedding, np.ndarray)
    assert isinstance(node.position, np.ndarray)
    assert isinstance(node.velocity, np.ndarray)
    np.testing.assert_array_equal(node.embedding, original_embedding)
    np.testing.assert_array_equal(node.position, original_position)
    np.testing.assert_array_equal(node.velocity, original_velocity)

    saved = json.loads(output_path.read_text(encoding="utf-8"))
    assert saved["num_nodes"] == 1
    assert saved["nodes"][0]["metadata"]["topic"] == "Test"


def test_main_generates_the_default_dataset(tmp_path, monkeypatch):
    monkeypatch.setattr(
        visualize,
        "embed_sentences",
        lambda texts: np.ones((len(texts), 4), dtype=float),
    )
    output_path = tmp_path / "generated.json"

    visualize.main(["--output", str(output_path)])

    saved = json.loads(output_path.read_text(encoding="utf-8"))
    assert saved["num_nodes"] == 14
    assert len(saved["nodes"]) == 14
