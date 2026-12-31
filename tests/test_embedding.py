import sys
import types

import numpy as np
import pytest

import cre.embedding as embedding_module
from cre.embedding import EmbeddingBackendUnavailable, embed_sentences


class MockOllama:
    def embed(self, model: str, input: list):
        embeddings = []
        for sentence in input:
            length = len(sentence)
            embeddings.append([float(length), float(length * 2), float(length * 3)])
        return {"embeddings": embeddings}


@pytest.fixture(autouse=True)
def reset_transformer(monkeypatch):
    monkeypatch.setattr(embedding_module, "_sentence_transformer", None)
    monkeypatch.setattr(embedding_module, "_sentence_transformer_checked", True)


def test_embed_returns_l2_normalized_array(monkeypatch):
    monkeypatch.setattr(embedding_module, "_get_sentence_transformer", lambda: None)
    monkeypatch.setitem(sys.modules, "ollama", types.SimpleNamespace(embed=MockOllama().embed))
    arr = embed_sentences(["a", "bb", "ccc"])
    assert isinstance(arr, np.ndarray)
    assert arr.shape == (3, 3)
    np.testing.assert_allclose(np.linalg.norm(arr, axis=1), 1.0, atol=1e-6)


def test_embed_accepts_one_shot_iterables(monkeypatch):
    monkeypatch.setattr(embedding_module, "_get_sentence_transformer", lambda: None)
    monkeypatch.setitem(sys.modules, "ollama", types.SimpleNamespace(embed=MockOllama().embed))
    arr = embed_sentences(sentence for sentence in ["alpha", "beta"])
    assert arr.shape == (2, 3)
    np.testing.assert_allclose(np.linalg.norm(arr, axis=1), 1.0, atol=1e-6)


def test_empty_input_returns_empty_matrix():
    assert embed_sentences([]).shape == (0, 0)


def test_missing_backends_raise_instead_of_returning_random_vectors(monkeypatch):
    monkeypatch.setattr(embedding_module, "_get_sentence_transformer", lambda: None)
    monkeypatch.setitem(sys.modules, "ollama", None)
    with pytest.raises(EmbeddingBackendUnavailable, match="No semantic embedding backend"):
        embed_sentences(["a research sentence"])


def test_random_fallback_requires_explicit_opt_in(monkeypatch):
    monkeypatch.setattr(embedding_module, "_get_sentence_transformer", lambda: None)
    monkeypatch.setitem(sys.modules, "ollama", None)
    monkeypatch.setattr(
        embedding_module.np.random, "randn",
        lambda rows, dimensions: np.ones((rows, dimensions)),
    )
    with pytest.warns(RuntimeWarning, match="NOT semantic"):
        vectors = embed_sentences(["demo only"], allow_random_fallback=True)
    assert vectors.shape == (1, 768)
    np.testing.assert_allclose(np.linalg.norm(vectors, axis=1), 1.0, atol=1e-6)


def test_invalid_backend_shape_is_not_hidden_by_random_fallback(monkeypatch):
    class BrokenTransformer:
        def encode(self, *args, **kwargs):
            return np.ones((2, 3))

    monkeypatch.setattr(
        embedding_module, "_get_sentence_transformer", lambda: BrokenTransformer()
    )
    monkeypatch.setitem(sys.modules, "ollama", None)
    with pytest.raises(ValueError, match="expected 1 rows"):
        embed_sentences(["one sentence"])


def test_invalid_ollama_shape_is_not_hidden_by_retry(monkeypatch):
    def malformed_embed(model, input):
        return {"embeddings": [[1.0, 2.0], [3.0, 4.0]]}

    monkeypatch.setattr(embedding_module, "_get_sentence_transformer", lambda: None)
    monkeypatch.setitem(
        sys.modules, "ollama", types.SimpleNamespace(embed=malformed_embed)
    )
    with pytest.raises(ValueError, match="expected 1 rows"):
        embed_sentences(["one sentence"])


def test_embedding_provenance_identifies_ollama_model(monkeypatch):
    monkeypatch.setattr(embedding_module, "_get_sentence_transformer", lambda: None)
    monkeypatch.setitem(sys.modules, "ollama", types.SimpleNamespace(embed=MockOllama().embed))
    vectors, provenance = embedding_module.embed_sentences_with_provenance(["meaningful text"])
    assert vectors.shape == (1, 3)
    assert provenance == {
        "provider": "ollama", "model": "nomic-embed-text",
        "semantic": True, "status": "ok"
    }


def test_random_fallback_provenance_is_explicitly_nonsemantic(monkeypatch):
    monkeypatch.setattr(embedding_module, "_get_sentence_transformer", lambda: None)
    monkeypatch.setitem(sys.modules, "ollama", None)
    monkeypatch.setattr(embedding_module.np.random, "randn", lambda rows, dims: np.ones((rows, dims)))
    with pytest.warns(RuntimeWarning, match="NOT semantic"):
        _, provenance = embedding_module.embed_sentences_with_provenance(
            ["toy"], allow_random_fallback=True
        )
    assert provenance["provider"] == "numpy-random"
    assert provenance["semantic"] is False
    assert provenance["status"] == "non-semantic-demo"
