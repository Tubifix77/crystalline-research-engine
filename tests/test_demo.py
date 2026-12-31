import numpy as np
import pytest

from cre import demo


def _vectors(count):
    return np.tile(
        np.array([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32),
        (count, 1),
    )


def test_demo_uses_embedding_backend_dimension(monkeypatch, capsys):
    calls = []
    provenance = {"backend": "ollama", "model": "nomic-embed-text", "semantic": True}

    def fake_embed_sentences(sentences, *, return_metadata=False):
        sentences = list(sentences)
        calls.append(sentences)
        vectors = _vectors(len(sentences))
        return (vectors, provenance) if return_metadata else vectors

    monkeypatch.setattr(demo, "embed_sentences", fake_embed_sentences)

    demo.main([])

    output = capsys.readouterr().out
    assert "Nodes: 15" in output
    assert "Embedding backend: ollama" in output
    assert "Semantic embeddings: True" in output
    assert "Demo completed." in output
    assert len(calls) == 2


def test_demo_refuses_to_compare_different_embedding_models(monkeypatch):
    calls = 0

    def fake_embed_sentences(sentences, *, return_metadata=False):
        nonlocal calls
        calls += 1
        provenance = {
            "backend": "ollama",
            "model": "nomic-embed-text" if calls == 1 else "all-minilm",
            "semantic": True,
        }
        result = _vectors(len(list(sentences)))
        return (result, provenance) if return_metadata else result

    monkeypatch.setattr(demo, "embed_sentences", fake_embed_sentences)

    with pytest.raises(RuntimeError, match="different backends or models"):
        demo.main([])


def test_demo_rejects_query_embedding_dimension_mismatch(monkeypatch):
    calls = 0
    provenance = {"backend": "ollama", "model": "nomic-embed-text", "semantic": True}

    def fake_embed_sentences(sentences, *, return_metadata=False):
        nonlocal calls
        calls += 1
        vectors = _vectors(len(list(sentences)))
        if calls == 2:
            vectors = np.ones((1, 3), dtype=np.float32)
        return (vectors, provenance) if return_metadata else vectors

    monkeypatch.setattr(demo, "embed_sentences", fake_embed_sentences)

    with pytest.raises(RuntimeError, match="expected \(1, 4\)"):
        demo.main([])
