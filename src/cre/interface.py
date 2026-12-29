# src/cre/interface.py
"""Acoustic Query Engine – propagates semantic waves through the lattice.

The query engine is intentionally lightweight so it can run on a CPU in a
production environment.  For GPU‑accelerated rendering, the amplitude field of
each node can be sent to a WebGL/WebGPU renderer in a front‑end.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List

import numpy as np

from .core_storage import KnowledgeNode, PhaseChangeLattice


class AcousticQueryEngine:
    """Implements a wave‑based query mechanism.

    Parameters
    ----------
    lattice : PhaseChangeLattice
        The lattice instance to query.
    wave_speed : float
        Speed of the semantic wave in lattice units per second.
    """

    def __init__(self, lattice: PhaseChangeLattice, wave_speed: float = 2.0):
        self.lattice = lattice
        self.c = wave_speed

    def strike_query(
        self, query_embedding: np.ndarray, origin_point: np.ndarray, steps: int = 20
    ) -> List[KnowledgeNode]:
        """Propagate a wave and return nodes sorted by amplitude.

        Parameters
        ----------
        query_embedding : np.ndarray
            Semantic vector tuned to the user query.
        origin_point : np.ndarray
            3‑D coordinate where the wave originates.
        steps : int
            Number of discrete propagation steps.
        """

        # Reset amplitudes
        for node in self.lattice.nodes.values():
            node.amplitude = 0.0

        for step in range(steps):
            wave_radius = step * self.c * self.lattice.dt
            band_width = 0.5
            for node in self.lattice.nodes.values():
                dist = np.linalg.norm(node.position - origin_point)
                if abs(dist - wave_radius) <= band_width:
                    resonance = max(0.0, float(np.dot(query_embedding, node.embedding)))
                    attenuation = 1.0 / (1.0 + 0.2 * dist)
                    node.amplitude += resonance * attenuation

        # Return nodes sorted by amplitude (descending)
        return sorted(self.lattice.nodes.values(), key=lambda n: n.amplitude, reverse=True)


# Demo entrypoint – remove for production
if __name__ == "__main__":  # pragma: no cover
    import numpy as np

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
    for n in results[:5]:
        print(n.id, n.amplitude)
