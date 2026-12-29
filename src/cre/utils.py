# src/cre/utils.py
"""Utility helpers for the CRE package.

This module is intentionally minimal; most logic lives in the main modules.
"""

from __future__ import annotations

import logging

# Configure a package‑wide logger
logger = logging.getLogger("crystalline_engine")
handler = logging.StreamHandler()
formatter = logging.Formatter(
    "[%(asctime)s] %(levelname)s %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
handler.setFormatter(formatter)
logger.addHandler(handler)
logger.setLevel(logging.INFO)


# Example helper – can be expanded

def normalize_vector(v):
    import numpy as np
    norm = np.linalg.norm(v)
    return v if norm == 0 else v / norm


__all__ = ["logger", "normalize_vector"]
