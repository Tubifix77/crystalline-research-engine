"""Build and export the canonical research lattice for the 3D visualizer."""

import argparse
import json

import numpy as np

from cre.core_storage import KnowledgeNode, PhaseChangeLattice
from cre.embedding import embed_sentences


# Keep the generator's source data aligned with the checked-in sample lattice.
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


def build_lattice(documents):
    """Build a lattice from document tuples (id, topic, abstract)."""
    lattice = PhaseChangeLattice()
    for doc_id, topic, abstract in documents:
        embedding = embed_sentences([abstract])[0]
        node = KnowledgeNode(id=doc_id, embedding=np.asarray(embedding, dtype=float))
        node.metadata.update({"topic": topic, "abstract": abstract})
        lattice.add_node(node)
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

    state = {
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
        "--output",
        default="lattice_state.json",
        help="Path for the generated JSON state (default: lattice_state.json).",
    )
    args = parser.parse_args(argv)

    print("Building PhaseChangeLattice with the available embedding backend...")
    lattice = build_lattice(DOCUMENTS)
    save_lattice_state(lattice, args.output)


if __name__ == "__main__":
    main()
