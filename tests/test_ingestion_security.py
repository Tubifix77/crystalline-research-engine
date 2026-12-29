# tests/test_ingestion_security.py
"""Unit tests for TopologicalGate."""

from cre.ingestion_security import TopologicalGate


def test_gate_accepts_even_hashes():
    gate = TopologicalGate()
    # Simple even list – should pass
    assert gate.verify_edge_transmission("claim", ["h1", "h2"])


def test_gate_rejects_odd_hashes():
    gate = TopologicalGate()
    assert not gate.verify_edge_transmission("claim", ["h1"])


def test_gate_rejects_insufficient_hashes():
    gate = TopologicalGate()
    assert not gate.verify_edge_transmission("claim", [])
