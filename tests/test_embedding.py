import numpy as np
import pytest

# Mock ollama module for tests
import types
import sys

# Create a mock ollama with embed method
class MockOllama:
    def embed(self, model: str, input: list):
        # Return deterministic embeddings: each sentence gets a vector [len, len*2, len*3]
        embeddings = []
        for s in input:
            l = len(s)
            embeddings.append([float(l), float(l * 2), float(l * 3)])
        return {"embeddings": embeddings}

# Inject mock into sys.modules
mock = MockOllama()
sys.modules["ollama"] = types.SimpleNamespace(embed=mock.embed)

# Now import the function
from cre.embedding import embed_sentences


def test_embed_returns_l2_normalized_array():
    arr = embed_sentences(["a", "bb", "ccc"])
    assert isinstance(arr, np.ndarray)
    assert arr.shape == (3, 3)
    # Check L2 normalization
    norms = np.linalg.norm(arr, axis=1)
    assert np.allclose(norms, 1.0, atol=1e-6)

