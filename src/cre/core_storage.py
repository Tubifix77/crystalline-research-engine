# src/cre/core_storage.py
"""Core storage module – Phase-Change Lattice.

The lattice stores semantic vectors and 3-D node state, then relaxes connected
nodes with a damped spring-style integrator.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Dict, Tuple

import numpy as np


@dataclass
class KnowledgeNode:
    """A knowledge element with an embedding and dynamic 3-D state."""

    id: str
    embedding: np.ndarray
    position: np.ndarray = field(default_factory=lambda: np.random.normal(0.0, 0.1, size=3))
    velocity: np.ndarray = field(default_factory=lambda: np.zeros(3))
    mass: float = 1.0
    amplitude: float = 0.0
    metadata: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("id must be a non-empty string")

        self.embedding = np.asarray(self.embedding, dtype=float)
        self.position = np.asarray(self.position, dtype=float)
        self.velocity = np.asarray(self.velocity, dtype=float)

        if self.embedding.ndim != 1 or self.embedding.size == 0:
            raise ValueError("embedding must be a non-empty 1-D array")
        if not np.all(np.isfinite(self.embedding)):
            raise ValueError("embedding must contain only finite values")
        if self.position.shape != (3,) or not np.all(np.isfinite(self.position)):
            raise ValueError("position must be a finite 3-element vector")
        if self.velocity.shape != (3,) or not np.all(np.isfinite(self.velocity)):
            raise ValueError("velocity must be a finite 3-element vector")
        try:
            self.mass = float(self.mass)
            self.amplitude = float(self.amplitude)
        except (TypeError, ValueError):
            raise ValueError("mass and amplitude must be numeric") from None
        if not math.isfinite(self.mass) or self.mass <= 0:
            raise ValueError("mass must be finite and positive")
        if not math.isfinite(self.amplitude):
            raise ValueError("amplitude must be finite")
        if not isinstance(self.metadata, dict):
            raise ValueError("metadata must be a dictionary")


class PhaseChangeLattice:
    """Physics-inspired lattice of knowledge nodes.

    Parameters
    ----------
    damping : float
        Global damping coefficient in the inclusive range 0–1.
    dt : float
        Positive integration time step.
    baseline : float
        Cosine-similarity threshold in the inclusive range -1–1.
    """

    def __init__(self, damping: float = 0.85, dt: float = 0.05, baseline: float = 0.72):
        if not math.isfinite(float(damping)) or not 0 <= damping <= 1:
            raise ValueError("damping must be between 0 and 1")
        if not math.isfinite(float(dt)) or dt <= 0:
            raise ValueError("dt must be finite and positive")
        if not math.isfinite(float(baseline)) or not -1 <= baseline <= 1:
            raise ValueError("baseline must be between -1 and 1")

        self.nodes: Dict[str, KnowledgeNode] = {}
        # Positive stiffness represents attraction.
        self.edges: Dict[Tuple[str, str], float] = {}
        self.damping = float(damping)
        self.dt = float(dt)
        self.baseline = float(baseline)

    def add_node(self, node: KnowledgeNode) -> None:
        """Insert a node and connect it to existing sufficiently similar nodes."""
        if not isinstance(node, KnowledgeNode):
            raise TypeError("node must be a KnowledgeNode")
        if node.id in self.nodes:
            raise KeyError(f"Node id {node.id!r} already exists")
        if self.nodes:
            expected_dimensions = next(iter(self.nodes.values())).embedding.size
            if node.embedding.size != expected_dimensions:
                raise ValueError(
                    f"embedding dimension mismatch: expected {expected_dimensions}, "
                    f"received {node.embedding.size}"
                )

        node_norm = float(np.linalg.norm(node.embedding))
        for other_id, other_node in self.nodes.items():
            other_norm = float(np.linalg.norm(other_node.embedding))
            denominator = node_norm * other_norm
            # Cosine similarity is scale-invariant. A zero vector has no
            # direction, so it cannot establish a semantic relationship.
            similarity = (
                float(np.dot(node.embedding, other_node.embedding) / denominator)
                if denominator > 0
                else 0.0
            )
            similarity = float(np.clip(similarity, -1.0, 1.0))
            if denominator > 0 and similarity > self.baseline:
                key = (node.id, other_id) if node.id < other_id else (other_id, node.id)
                self.edges[key] = similarity - self.baseline
        self.nodes[node.id] = node

    def relax_step(self) -> None:
        """Advance the lattice by one damped spring-style integration step."""
        forces: Dict[str, np.ndarray] = {nid: np.zeros(3) for nid in self.nodes}

        for (id_a, id_b), stiffness in self.edges.items():
            node_a = self.nodes[id_a]
            node_b = self.nodes[id_b]
            delta = node_b.position - node_a.position
            dist = np.linalg.norm(delta) + 1e-6
            if np.linalg.norm(delta) < 1e-8:
                # Deterministic fallback unit direction based on node IDs
                pair_key = f"{min(id_a, id_b)}|{max(id_a, id_b)}"
                seed = 0
                for i, ch in enumerate(pair_key):
                    seed = (seed * 31 + ord(ch)) & 0xFFFFFFFF
                angle1 = (seed % 360) * math.pi / 180.0
                angle2 = ((seed // 360) % 360) * math.pi / 180.0
                base_dir = np.array([
                    math.cos(angle1),
                    math.sin(angle1) * math.cos(angle2),
                    math.sin(angle1) * math.sin(angle2),
                ])
                direction = base_dir if id_a < id_b else -base_dir
            else:
                direction = delta / dist
            rest_length = 1.0 / (abs(stiffness) + 0.1)
            displacement = dist - rest_length
            force_vec = direction * stiffness * displacement
            forces[id_a] += force_vec
            forces[id_b] -= force_vec

        for nid, node in self.nodes.items():
            accel = forces[nid] / node.mass
            damping_force = -node.velocity * (1 - self.damping) / self.dt
            total_accel = accel + damping_force
            node.velocity = node.velocity + total_accel * self.dt
            node.position += node.velocity * self.dt

    def total_energy(self) -> float:
        """Return the total mechanical energy (kinetic + potential)."""
        kinetic = sum(
            0.5 * n.mass * np.dot(n.velocity, n.velocity)
            for n in self.nodes.values()
        )
        potential = 0.0
        for (id_a, id_b), stiffness in self.edges.items():
            node_a = self.nodes[id_a]
            node_b = self.nodes[id_b]
            dist = np.linalg.norm(node_b.position - node_a.position)
            rest_length = 1.0 / (abs(stiffness) + 0.1)
            potential += 0.5 * abs(stiffness) * (dist - rest_length) ** 2
        return float(kinetic + potential)

    def snapshot(self) -> Dict[str, Dict[str, float]]:
        """Return a serialisable snapshot of node positions and amplitudes."""
        return {
            nid: {
                "position": node.position.tolist(),
                "amplitude": node.amplitude,
            }
            for nid, node in self.nodes.items()
        }


if __name__ == "__main__":  # pragma: no cover
    lattice = PhaseChangeLattice()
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
