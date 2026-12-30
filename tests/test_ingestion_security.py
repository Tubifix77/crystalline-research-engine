# tests/test_ingestion_security.py
"""Unit tests for structural citation digest validation."""

import hashlib

from cre.ingestion_security import TopologicalGate


def valid_hashes():
    return [
        hashlib.sha256(b"source one").hexdigest(),
        hashlib.sha256(b"source two").hexdigest(),
    ]


def test_gate_accepts_even_sha256_digests():
    gate = TopologicalGate()
    assert gate.verify_edge_transmission("claim", valid_hashes())


def test_gate_rejects_odd_hashes():
    gate = TopologicalGate()
    assert not gate.verify_edge_transmission("claim", valid_hashes()[:1])


def test_gate_rejects_insufficient_hashes():
    gate = TopologicalGate()
    assert not gate.verify_edge_transmission("claim", [])


def test_gate_rejects_malformed_digest_strings():
    gate = TopologicalGate()
    assert not gate.verify_edge_transmission("claim", ["h1", "h2"])
    assert not gate.verify_edge_transmission("claim", ["z" * 64, "0" * 64])
    assert not gate.verify_edge_transmission("claim", ["0" * 63, "1" * 64])


def test_gate_rejects_empty_claim_or_non_list_hashes():
    gate = TopologicalGate()
    assert not gate.verify_edge_transmission(" ", valid_hashes())
    assert not gate.verify_edge_transmission("claim", "not-a-list")
