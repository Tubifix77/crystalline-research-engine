import json

import numpy as np
import pytest

import visualize


def test_default_documents_build_the_expected_lattice(monkeypatch):
    monkeypatch.setattr(
        visualize,
        "embed_sentences_with_provenance",
        lambda texts: (np.ones((len(texts), 4), dtype=float), {"provider": "test", "model": "fixture", "semantic": True, "status": "ok"}),
    )

    lattice = visualize.build_lattice(visualize.DOCUMENTS)

    assert len(lattice.nodes) == 14
    assert lattice.baseline == visualize.DEFAULT_EDGE_BASELINE == 0.6
    assert len(lattice.edges) == 91  # every identical vector pair exceeds the cutoff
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
    assert saved["embedding_provenance"]["provider"] == "unknown"
    assert saved["nodes"][0]["metadata"]["topic"] == "Test"


def test_main_generates_the_default_dataset(tmp_path, monkeypatch):
    monkeypatch.setattr(
        visualize,
        "embed_sentences_with_provenance",
        lambda texts: (np.ones((len(texts), 4), dtype=float), {"provider": "test", "model": "fixture", "semantic": True, "status": "ok"}),
    )
    output_path = tmp_path / "generated.json"

    visualize.main(["--output", str(output_path)])

    saved = json.loads(output_path.read_text(encoding="utf-8"))
    assert saved["num_nodes"] == 14
    assert saved["embedding_provenance"]["provider"] == "test"
    assert saved["embedding_provenance"]["semantic"] is True
    assert len(saved["nodes"]) == 14


def test_build_lattice_batches_embeddings_and_uses_pca_positions(monkeypatch):
    documents = [
        ("a", "A", "first"),
        ("b", "B", "second"),
        ("c", "C", "third"),
        ("d", "D", "fourth"),
    ]
    vectors = np.array(
        [
            [1.0, 0.0, 0.0],
            [0.0, 1.0, 0.0],
            [0.0, 0.0, 1.0],
            [-1.0, -1.0, -1.0],
        ]
    )
    calls = []

    def fake_embed(texts):
        calls.append(list(texts))
        return vectors, {"provider": "test", "model": "fixture", "semantic": True, "status": "ok"}

    monkeypatch.setattr(visualize, "embed_sentences_with_provenance", fake_embed)
    lattice = visualize.build_lattice(documents)

    assert calls == [["first", "second", "third", "fourth"]]
    positions = np.array([node.position for node in lattice.nodes.values()])
    assert positions.shape == (4, 3)
    np.testing.assert_allclose(positions.mean(axis=0), np.zeros(3), atol=1e-10)
    assert np.linalg.matrix_rank(positions) == 3


def test_pca_rejects_empty_or_non_finite_embeddings():
    with pytest.raises(ValueError, match="non-empty 2-D"):
        visualize.project_embeddings_to_3d(np.empty((0, 3)))
    with pytest.raises(ValueError, match="finite"):
        visualize.project_embeddings_to_3d(np.array([[1.0, np.nan]]))


def test_random_fallback_flag_is_forwarded_to_embedding_backend(monkeypatch):
    calls = []

    def fake_embed(texts, **kwargs):
        calls.append(kwargs)
        return np.ones((len(texts), 4)), {
            "provider": "numpy-random", "model": None,
            "semantic": False, "status": "non-semantic-demo"
        }

    monkeypatch.setattr(visualize, "embed_sentences_with_provenance", fake_embed)
    lattice = visualize.build_lattice(visualize.DOCUMENTS, allow_random_fallback=True)
    assert calls == [{"allow_random_fallback": True}]
    assert lattice.embedding_provenance["semantic"] is False
