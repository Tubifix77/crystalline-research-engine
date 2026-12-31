"""Build and export the canonical research lattice for the 3D visualizer."""

import argparse
import json

import numpy as np

from cre.core_storage import KnowledgeNode, PhaseChangeLattice
from cre.embedding import embed_sentences


# Keep the generator's source data aligned with the checked-in sample lattice.
DEFAULT_EDGE_BASELINE = 0.6


DOCUMENTS = [
    ("qc_1", "Quantum", "Topological qubits use Majorana zero modes to protect quantum information against local environmental decoherence."),
    ("qc_2", "Quantum", "Surface code quantum error correction scales fault-tolerant logical qubits across 2D superconducting processor lattices."),
    ("qc_3", "Quantum", "Cryogenic dilution refrigerators maintain superconducting transmon qubits below 15 millikelvin to suppress thermal noise."),
    ("qc_4", "Quantum", "Photonic quantum computing achieves room-temperature entanglement routing via integrated silicon nitride waveguides."),
    ("qc_contra", "Quantum (Contradiction)", "Experimental evidence demonstrates that Majorana zero modes cannot sustain topological protection and suffer rapid decoherence."),
    ("bio_1", "CRISPR", "Clustered regularly interspaced short palindromic repeats guide Cas9 endonuclease to site-specific DNA cleavage in mammalian cells."),
    ("bio_2", "CRISPR", "Base-editing systems convert C-to-T transitions using engineered cytosine deaminases without double-strand breaks."),
    ("bio_3", "CRISPR", "Prime editing enables insertion, deletion and base substitution via reverse transcriptase fused to Cas9 nickase."),
    ("bio_contra", "CRISPR (Contradiction)", "In vivo off-target effects exceed acceptable limits even with high-fidelity Cas9 variants."),
    ("energy_1", "Batteries", "Solid-state batteries replace liquid electrolytes with ceramic or polymer materials to improve safety and energy density."),
    ("energy_2", "Batteries", "Lithium-sulfur batteries achieve high specific capacity by converting sulfur cathodes and lithium metal anodes."),
    ("energy_contra", "Batteries (Contradiction)", "Sodium-ion batteries outperform lithium-ion in cold climates due to lower plating risk on sodium anodes."),
    ("contra_1", "Direct Contradiction", "Quantum entanglement cannot exist simultaneously with local hidden variables under relativistic causality constraints."),
    ("contra_2", "Direct Contradiction", "CRISPR editing efficiency increases with target GC-content, while off-targets decrease with increased PAM stringency thresholds."),
]


def project_embeddings_to_3d(embeddings):
    """Project an NxD embedding matrix into centered 3-D PCA coordinates."""
    matrix = np.asarray(embeddings, dtype=float)
    if matrix.ndim != 2 or matrix.shape[0] == 0 or matrix.shape[1] == 0:
        raise ValueError("embeddings must be a non-empty 2-D matrix")
    if not np.all(np.isfinite(matrix)):
        raise ValueError("embeddings must contain only finite values")

    centered = matrix - matrix.mean(axis=0, keepdims=True)
    _, _, components = np.linalg.svd(centered, full_matrices=False)
    component_count = min(3, components.shape[0])
    positions = np.zeros((matrix.shape[0], 3), dtype=float)
    if component_count:
        positions[:, :component_count] = centered @ components[:component_count].T
    return positions


def build_lattice(documents, *, allow_random_fallback=False):
    """Build a lattice and place nodes using PCA of their semantic embeddings."""
    documents = list(documents)
    if not documents:
        raise ValueError("at least one document is required")

    try:
        doc_ids, topics, abstracts = zip(*documents)
    except ValueError:
        raise ValueError("each document must be an (id, topic, abstract) tuple") from None

    embedding_options = {"allow_random_fallback": True} if allow_random_fallback else {}
    embeddings, embedding_provenance = embed_sentences(
        list(abstracts), return_metadata=True, **embedding_options
    )
    embeddings = np.asarray(embeddings, dtype=float)
    if embeddings.ndim != 2 or embeddings.shape[0] != len(documents):
        raise ValueError(
            f"embedding backend returned {embeddings.shape}; "
            f"expected {len(documents)} embedding rows"
        )
    positions = project_embeddings_to_3d(embeddings)

    # A 0.6 cosine cutoff gives the sample a useful semantic graph while
    # retaining a similarity-based definition of edges (no forced neighbours).
    lattice = PhaseChangeLattice(baseline=DEFAULT_EDGE_BASELINE)
    for doc_id, topic, abstract, embedding, position in zip(
        doc_ids, topics, abstracts, embeddings, positions
    ):
        node = KnowledgeNode(
            id=doc_id,
            embedding=embedding,
            position=position,
        )
        node.metadata.update({"topic": topic, "abstract": abstract})
        lattice.add_node(node)
    lattice.embedding_provenance = dict(embedding_provenance)
    return lattice


def save_lattice_state(lattice, path="lattice_state.json"):
    """Save lattice state without mutating the in-memory nodes."""
    nodes_data = []
    edges_data = {}

    for node_id, node in lattice.nodes.items():
        nodes_data.append({
            "id": node.id,
            "embedding": node.embedding.tolist(),
            "position": node.position.tolist(),
            "velocity": node.velocity.tolist(),
            "mass": node.mass,
            "amplitude": node.amplitude,
            "metadata": dict(node.metadata),
        })

    for (src, dst), stiffness in lattice.edges.items():
        edges_data[f"{src}→{dst}"] = float(stiffness)

    provenance = getattr(
        lattice,
        "embedding_provenance",
        {"backend": None, "model": None, "semantic": None},
    )
    state = {
        "schema_version": 2,
        "embedding_provenance": dict(provenance),
        "nodes": nodes_data,
        "edges": edges_data,
        "baseline": lattice.baseline,
        "num_nodes": len(lattice.nodes),
        "num_edges": len(lattice.edges),
    }

    with open(path, "w", encoding="utf-8") as output:
        json.dump(state, output, indent=2)

    print(f"Saved lattice state to {path}")
    return path


def main(argv=None):
    """Build and export the sample lattice without starting a web server."""
    parser = argparse.ArgumentParser(
        description="Generate a Crystalline Research Engine lattice export."
    )
    parser.add_argument(
        "--allow-random-fallback",
        action="store_true",
        help="Use explicitly non-semantic random vectors (demo/testing only).",
    )
    parser.add_argument(
        "--output",
        default="lattice_state.json",
        help="Path for the generated JSON state (default: lattice_state.json).",
    )
    args = parser.parse_args(argv)

    print("Building PhaseChangeLattice with the available embedding backend...")
    lattice = build_lattice(
        DOCUMENTS, allow_random_fallback=args.allow_random_fallback
    )
    print(f"Embedding provenance: {lattice.embedding_provenance}")
    save_lattice_state(lattice, args.output)


if __name__ == "__main__":
    main()
