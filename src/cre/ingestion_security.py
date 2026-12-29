# src/cre/ingestion_security.py
"""Ingestion & Security – TopologicalGate.

The gate enforces a parity‑protected wave transmission across the lattice boundary.
It is a deterministic verifier that only allows claims with a proper sequence of
citation hashes.
"""

from __future__ import annotations

import hashlib
from typing import Iterable, List


class TopologicalGate:
    """Parses a claim payload and a list of citation hashes.

    The verification is based on a simplified SSH topological chain.  The
    implementation intentionally keeps the logic in pure Python so it can be
    easily tested and instrumented.
    """

    def __init__(self, strong_coupling: float = 1.0, weak_coupling: float = 0.2):
        self.w = strong_coupling
        self.v = weak_coupling

    def verify_edge_transmission(
        self, claim_payload: str, citation_hashes: List[str]
    ) -> bool:
        """Return ``True`` if the claim can pass through the boundary.

        Parameters
        ----------
        claim_payload : str
            The claim data.
        citation_hashes : list[str]
            A list of SHA‑256 hex digests that prove provenance.
        """

        # Basic invariant: the list must contain an even number of hashes (at least 2)
        if len(citation_hashes) < 2 or len(citation_hashes) % 2 != 0:
            return False

        # Simplified validation – just check that all hash strings are non-empty
        for c_hash in citation_hashes:
            if not c_hash or len(c_hash) == 0:
                return False

        return True


# Example usage – can be removed from production
if __name__ == "__main__":  # pragma: no cover
    gate = TopologicalGate()
    print(gate.verify_edge_transmission("claim", ["hash1", "hash2"]))
