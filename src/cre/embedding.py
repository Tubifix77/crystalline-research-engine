"""Sentence embedding helpers with optional local backends."""

from typing import Iterable

import numpy as np


_sentence_transformer = None
_sentence_transformer_checked = False


def _normalize_rows(values, expected_rows):
    """Validate an embedding matrix and return finite L2-normalized rows."""
    embeddings = np.asarray(values, dtype=np.float32)
    if embeddings.ndim != 2 or embeddings.shape[0] != expected_rows:
        raise ValueError(
            f"embedding backend returned shape {embeddings.shape}; "
            f"expected {expected_rows} rows"
        )
    if not np.all(np.isfinite(embeddings)):
        raise ValueError("embedding backend returned non-finite values")
    norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
    return np.divide(
        embeddings,
        norms,
        out=np.zeros_like(embeddings),
        where=norms > 1e-8,
    )


def _get_sentence_transformer():
    """Load the optional transformer model only when embeddings are requested."""
    global _sentence_transformer, _sentence_transformer_checked
    if not _sentence_transformer_checked:
        _sentence_transformer_checked = True
        try:
            from sentence_transformers import SentenceTransformer

            _sentence_transformer = SentenceTransformer(
                "distilbert-base-nli-mean-tokens"
            )
        except Exception:
            _sentence_transformer = None
    return _sentence_transformer


def embed_sentences(sentences: Iterable[str]) -> np.ndarray:
    """Return an NxD array of L2-normalized embeddings.

    Backend priority is sentence-transformers, then local Ollama
    ``nomic-embed-text``, then ``all-minilm``. If no backend is available,
    random normalized vectors are returned as an explicitly warned demo fallback.
    """
    sentence_list = list(sentences)
    if not sentence_list:
        return np.empty((0, 0), dtype=np.float32)
    if any(not isinstance(sentence, str) for sentence in sentence_list):
        raise TypeError("all sentences must be strings")

    transformer = _get_sentence_transformer()
    if transformer is not None:
        try:
            values = transformer.encode(
                sentence_list,
                convert_to_numpy=True,
                show_progress_bar=False,
            )
            return _normalize_rows(values, len(sentence_list))
        except Exception as error:
            print(f"Warning: sentence-transformers failed: {error}")

    try:
        import ollama
    except Exception:
        ollama = None

    if ollama is not None:
        for model in ("nomic-embed-text", "all-minilm"):
            try:
                response = ollama.embed(model=model, input=sentence_list)
                return _normalize_rows(response["embeddings"], len(sentence_list))
            except Exception as error:
                print(f"Warning: Ollama model {model!r} unavailable: {error}")

    print(
        "Warning: No embedding backend is available. "
        "Using random vectors; these are not semantic embeddings."
    )
    random_vectors = np.random.randn(len(sentence_list), 768).astype(np.float32)
    return _normalize_rows(random_vectors, len(sentence_list))


if __name__ == "__main__":  # pragma: no cover
    print("embedding.py loaded successfully")
