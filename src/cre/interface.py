# src/cre/interface.py
"""Acoustic-style semantic query over the spatial lattice."""

from __future__ import annotations

import math
from typing import List

import numpy as np

from .core_storage import KnowledgeNode, PhaseChangeLattice


class AcousticQueryEngine:
    """Rank lattice nodes by semantic resonance within a radial wave band."""

    def __init__(self, lattice: PhaseChangeLattice, wave_speed: float = 2.0):
        if not math.isfinite(float(wave_speed)) or wave_speed <= 0:
            raise ValueError("wave_speed must be finite and positive")
        self.lattice = lattice
        self.c = float(wave_speed)

    def strike_query(
        self, query_embedding: np.ndarray, origin_point: np.ndarray, steps: int = 20
    ) -> List[KnowledgeNode]:
        """Propagate a radial query band and return nodes sorted by amplitude."""
        if isinstance(steps, bool) or not isinstance(steps, int) or steps < 0:
            raise ValueError("steps must be a non-negative integer")

        query_embedding = np.asarray(query_embedding, dtype=float)
        origin_point = np.asarray(origin_point, dtype=float)
        if query_embedding.ndim != 1 or query_embedding.size == 0:
            raise ValueError("query_embedding must be a non-empty 1-D vector")
        if not np.all(np.isfinite(query_embedding)):
            raise ValueError("query_embedding must contain only finite values")
        if origin_point.shape != (3,) or not np.all(np.isfinite(origin_point)):
            raise ValueError("origin_point must be a finite 3-element vector")

        for node in self.lattice.nodes.values():
            if node.embedding.size != query_embedding.size:
                raise ValueError(
                    f"query embedding dimension mismatch: expected {node.embedding.size}, "
                    f"received {query_embedding.size}"
                )
            node.amplitude = 0.0

        for step in range(steps):
            wave_radius = step * self.c * self.lattice.dt
            band_width = 0.5
            for node in self.lattice.nodes.values():
                dist = np.linalg.norm(node.position - origin_point)
                if abs(dist - wave_radius) <= band_width:
                    query_norm = float(np.linalg.norm(query_embedding))
                    node_norm = float(np.linalg.norm(node.embedding))
                    denominator = query_norm * node_norm
                    resonance = (
                        max(0.0, float(np.dot(query_embedding, node.embedding) / denominator))
                        if denominator > 0
                        else 0.0
                    )
                    attenuation = 1.0 / (1.0 + 0.2 * dist)
                    node.amplitude += resonance * attenuation

        return sorted(
            self.lattice.nodes.values(),
            key=lambda node: node.amplitude,
            reverse=True,
        )


if __name__ == "__main__":  # pragma: no cover
    lattice = PhaseChangeLattice()
    for i in range(10):
        lattice.add_node(
            KnowledgeNode(
                id=f"n{i}",
                embedding=np.random.randn(3),
                position=np.random.randn(3),
            )
        )
    engine = AcousticQueryEngine(lattice)
    results = engine.strike_query(np.random.randn(3), np.zeros(3), steps=15)
    for node in results[:5]:
        print(node.id, node.amplitude)
