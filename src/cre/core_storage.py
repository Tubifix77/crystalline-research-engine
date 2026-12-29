# src/cre/core_storage.py
"""Core storage module – Phase‑Change Lattice.

The lattice is a physics simulation where each node holds an embedding, a 3‑D coordinate,
and optional dynamic attributes.  The lattice relaxes with a simple Velocity‑Verlet
integrator.  For production use, the simulation can be accelerated via GPU or FMM.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Tuple

import numpy as np


@dataclass
class KnowledgeNode:
    """Represents a knowledge element in the lattice.
    
    Attributes
    ----------
    id : str
        Unique identifier.
    embedding : np.ndarray
        Semantic vector (unit‑norm by convention).
    position : np.ndarray
        Current 3‑D coordinate in the lattice.  Defaults to a small Gaussian jitter to avoid singularities.
    velocity : np.ndarray
        Momentum vector; defaults to zero.
    mass : float
        Citation weight or empirical confidence; >0.
    amplitude : float
        Current vibrational energy used by the query engine.
    metadata : dict
        Additional node attributes (e.g., topic, title).
    """
    
    id: str
    embedding: np.ndarray
    position: np.ndarray = field(default_factory=lambda: np.random.normal(0.0, 0.1, size=3))
    velocity: np.ndarray = field(default_factory=lambda: np.zeros(3))
    mass: float = 1.0
    amplitude: float = 0.0
    metadata: dict = field(default_factory=dict)
    
    def __post_init__(self) -> None:
        if self.embedding.ndim != 1:
            raise ValueError("embedding must be a 1‑D array")
        if self.position.ndim != 1 or self.position.size != 3:
            raise ValueError("position must be a 3‑element vector")
        if self.mass <= 0:
            raise ValueError("mass must be positive")


class PhaseChangeLattice:
    """Physics‑driven lattice of knowledge nodes.

    Parameters
    ----------
    damping : float
        Global damping coefficient (0–1).  A value of 1 means no energy loss.
    dt : float
        Integration time step.
    """

    def __init__(self, damping: float = 0.85, dt: float = 0.05, baseline: float = 0.72):
        self.nodes: Dict[str, KnowledgeNode] = {}
        # Edges are stored as a dict of stiffness values.  Positive = attraction, negative = repulsion.
        self.edges: Dict[Tuple[str, str], float] = {}
        self.damping = damping
        self.dt = dt
        self.baseline = baseline

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def add_node(self, node: KnowledgeNode) -> None:
        """Insert a node and automatically create edges to existing nodes.
        
        Edge stiffness is the cosine similarity minus a neutral baseline.  Pairs with
        similarity above the baseline attract, below repel.  Weak edges are filtered out.
        """
        if node.id in self.nodes:
            raise KeyError(f"Node id {node.id!r} already exists")
        self.nodes[node.id] = node
        for other_id, other_node in self.nodes.items():
            if other_id == node.id:
                continue
            similarity = float(np.dot(node.embedding, other_node.embedding))
            if similarity > self.baseline:
                key = (node.id, other_id) if node.id < other_id else (other_id, node.id)
                self.edges[key] = similarity - self.baseline

    def relax_step(self) -> None:
        """Advance the lattice by one time step using Velocity‑Verlet with energy decay.

        The simulation is intentionally simple for clarity.  Production
        deployments should replace this with a GPU kernel or a hierarchical
        force‑calculation algorithm.
        """
        forces: Dict[str, np.ndarray] = {nid: np.zeros(3) for nid in self.nodes}

        # Compute spring forces
        for (id_a, id_b), stiffness in self.edges.items():
            node_a = self.nodes[id_a]
            node_b = self.nodes[id_b]
            delta = node_b.position - node_a.position
            dist = np.linalg.norm(delta) + 1e-6
            direction = delta / dist

            # Rest length based on bond stiffness
            rest_length = 1.0 / (abs(stiffness) + 0.1)
            displacement = dist - rest_length
            force_magnitude = stiffness * displacement
            force_vec = direction * force_magnitude

            forces[id_a] += force_vec
            forces[id_b] -= force_vec

        # Integrate positions and velocities (Velocity-Verlet style with damping force)
        for nid, node in self.nodes.items():
            accel = forces[nid] / node.mass
            
            # Add explicit damping force opposite to velocity
            damping_force = -node.velocity * node.mass * (1 - self.damping) / self.dt
            total_accel = accel + damping_force / node.mass
            
            node.velocity = node.velocity + total_accel * self.dt
            node.position += node.velocity * self.dt



    def total_energy(self) -> float:
        """Return the total mechanical energy (kinetic + potential)."""
        kinetic = sum(0.5 * n.mass * np.dot(n.velocity, n.velocity) for n in self.nodes.values())
        potential = 0.0
        for (id_a, id_b), stiffness in self.edges.items():
            node_a = self.nodes[id_a]
            node_b = self.nodes[id_b]
            delta = node_b.position - node_a.position
            dist = np.linalg.norm(delta)
            rest_length = 1.0 / (abs(stiffness) + 0.1)
            potential += 0.5 * abs(stiffness) * (dist - rest_length) ** 2
        return kinetic + potential

    # ------------------------------------------------------------------
    # Utility methods for tests and debugging
    # ------------------------------------------------------------------

    def snapshot(self) -> Dict[str, Dict[str, float]]:
        """Return a serialisable snapshot of node positions and amplitudes."""
        return {
            nid: {
                "position": node.position.tolist(),
                "amplitude": node.amplitude,
            }
            for nid, node in self.nodes.items()
        }


# ----------------------------------------------------------------------
# Example usage (can be removed from the production package)
# ----------------------------------------------------------------------
if __name__ == "__main__":  # pragma: no cover
    lattice = PhaseChangeLattice()
    import numpy as np

    for i in range(5):
        lattice.add_node(
            KnowledgeNode(
                id=f"n{i}",
                embedding=np.random.randn(3),
                position=np.random.randn(3),
            )
        )
    for _ in range(20):
        lattice.relax_step()
    print("Energy:", lattice.total_energy())
    print("Snapshot:", lattice.snapshot())
