"""Sentence embedding helpers with optional local semantic backends."""

from typing import Iterable, Tuple
import warnings

import numpy as np


class EmbeddingBackendUnavailable(RuntimeError):
    """Raised when no semantic embedding backend can produce vectors."""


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
        embeddings, norms, out=np.zeros_like(embeddings), where=norms > 1e-8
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


def embed_sentences_with_provenance(
    sentences: Iterable[str], *, allow_random_fallback: bool = False
) -> Tuple[np.ndarray, dict]:
    """Return normalized vectors and truthful backend provenance.

    Backend priority is Sentence Transformers, then Ollama nomic-embed-text,
    then all-minilm. If none is usable, raise EmbeddingBackendUnavailable.
    Random vectors require explicit opt-in and are never semantic.
    """
    sentence_list = list(sentences)
    if not sentence_list:
        return np.empty((0, 0), dtype=np.float32), {
            "provider": "none", "model": None, "semantic": None, "status": "empty"
        }
    if any(not isinstance(sentence, str) for sentence in sentence_list):
        raise TypeError("all sentences must be strings")

    transformer = _get_sentence_transformer()
    if transformer is not None:
        try:
            values = transformer.encode(
                sentence_list, convert_to_numpy=True, show_progress_bar=False
            )
        except Exception as error:
            warnings.warn(
                f"Sentence Transformers failed; trying Ollama: {error}",
                RuntimeWarning, stacklevel=2,
            )
        else:
            return _normalize_rows(values, len(sentence_list)), {
                "provider": "sentence-transformers",
                "model": "distilbert-base-nli-mean-tokens",
                "semantic": True, "status": "ok"
            }

    try:
        import ollama
    except Exception:
        ollama = None

    if ollama is not None:
        for model in ("nomic-embed-text", "all-minilm"):
            try:
                response = ollama.embed(model=model, input=sentence_list)
            except Exception as error:
                warnings.warn(
                    f"Ollama model {model!r} unavailable; trying next backend: {error}",
                    RuntimeWarning, stacklevel=2,
                )
            else:
                return _normalize_rows(response["embeddings"], len(sentence_list)), {
                    "provider": "ollama", "model": model,
                    "semantic": True, "status": "ok"
                }

    if allow_random_fallback:
        warnings.warn(
            "Using explicitly requested random vectors. These are NOT semantic "
            "embeddings and must not be interpreted as research relationships.",
            RuntimeWarning, stacklevel=2,
        )
        random_vectors = np.random.randn(len(sentence_list), 768).astype(np.float32)
        return _normalize_rows(random_vectors, len(sentence_list)), {
            "provider": "numpy-random", "model": None,
            "semantic": False, "status": "non-semantic-demo"
        }

    raise EmbeddingBackendUnavailable(
        "No semantic embedding backend is available. Install and configure one: "
        'pip install ".[ollama]" and run ollama pull nomic-embed-text, or '
        'pip install ".[sentence-transformers]" (the model downloads on first use). '
        "Random vectors are disabled by default; pass allow_random_fallback=True "
        "only for non-semantic demonstrations."
    )


def embed_sentences(
    sentences: Iterable[str], *, allow_random_fallback: bool = False
) -> np.ndarray:
    """Backward-compatible vector-only API."""
    vectors, _ = embed_sentences_with_provenance(
        sentences, allow_random_fallback=allow_random_fallback
    )
    return vectors


if __name__ == "__main__":  # pragma: no cover
    print("embedding.py loaded successfully")
