import numpy as np

from cre import demo


def test_demo_uses_embedding_backend_dimension(monkeypatch, capsys):
    calls = []

    def fake_embed_sentences(sentences):
        sentences = list(sentences)
        calls.append(sentences)
        return np.tile(
            np.array([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32),
            (len(sentences), 1),
        ), {"provider": "test", "model": "fixture", "semantic": True, "status": "ok"}

    monkeypatch.setattr(demo, "embed_sentences_with_provenance", fake_embed_sentences)

    demo.main([])

    output = capsys.readouterr().out
    assert "Nodes: 15" in output
    assert "Demo completed." in output
    assert "Semantic embeddings: True" in output
    assert len(calls) == 2
