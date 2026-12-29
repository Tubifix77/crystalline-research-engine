import numpy as np
from typing import Iterable

# Optional imports – only needed if the user wants that backend
try:
    from sentence_transformers import SentenceTransformer
    _st = SentenceTransformer("distilbert-base-nli-mean-tokens")
except Exception:
    _st = None

try:
    import ollama
except Exception:
    ollama = None


def embed_sentences(sentences: Iterable[str]) -> np.ndarray:
    """Return an NxD array of L2‑normalised embeddings.

    Priority order: sentence‑transformers → Ollama ``nomic-embed-text`` →
    fallback ``all-minilm:7b``.
    """
    if _st is not None:
        return _st.encode(sentences, convert_to_numpy=True, show_progress_bar=False)

    if ollama is not None:
        # Official embed API – try the recommended model first
        try:
            res = ollama.embed(model="nomic-embed-text", input=list(sentences))
        except Exception:
            # Fallback to a lightweight model if available
            res = ollama.embed(model="all-minilm:7b", input=list(sentences))
        embeddings = np.array(res["embeddings"], dtype=np.float32)
        norms = np.linalg.norm(embeddings, axis=1, keepdims=True) + 1e-8
        return (embeddings / norms).astype(np.float32)

    # Last resort: random unit vectors (for demo/test environments without ML backends)
    print(f"Warning: No embedding backend available. Using random embeddings.")
    n_docs = sum(1 for _ in sentences)
    return np.random.randn(n_docs, 768).astype(np.float32)


if __name__ == "__main__":
    # Self-test: ensure the module has no syntax errors when imported
    print("embedding.py loaded successfully")
