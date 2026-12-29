"""Export PhaseChangeLattice state and serve 3D visualizer on localhost:8000."""

import json
import os
from pathlib import Path

from http.server import HTTPServer, SimpleHTTPRequestHandler

from cre.core_storage import PhaseChangeLattice
from cre.embedding import embed_sentences


def build_lattice(documents):
    """Build a lattice from document tuples (id, topic, abstract)."""
    from cre.core_storage import KnowledgeNode
    lattice = PhaseChangeLattice()
    
    for doc_id, topic, abstract in documents:
        embedding = embed_sentences([abstract])[0]  # Will use Ollama or fallback
        node = KnowledgeNode(id=doc_id, embedding=embedding)
        lattice.add_node(node)
        lattice.nodes[doc_id].metadata["topic"] = topic
        lattice.nodes[doc_id].metadata["abstract"] = abstract
    
    return lattice


def save_lattice_state(lattice, path="lattice_state.json"):
    """Save lattice state as JSON for visualization."""
    nodes_data = []
    edges_data = {}
    
    # Convert nodes to dataclass dict representation (no numpy arrays)
    for node_id, node in lattice.nodes.items():
        node_dict = vars(node)
        # Convert numpy arrays to lists and store embedding
        node_dict["embedding"] = node.embedding.tolist()
        node_dict["position"] = node.position.tolist()
        node_dict["velocity"] = node.velocity.tolist()
        nodes_data.append(node_dict)
    
    # Convert edges to dict {"src→dst": stiffness}
    for (src, dst), stiffness in lattice.edges.items():
        key = f"{src}→{dst}"
        edges_data[key] = stiffness
    
    state = {
        "nodes": nodes_data,
        "edges": edges_data,
        "baseline": lattice.baseline,
        "num_nodes": len(lattice.nodes),
        "num_edges": len(lattice.edges)
    }
    
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    
    print(f"Saved lattice state to {path}")
    return path


def main():
    """Main entry point."""
    # Build lattice from demo documents
    DOCUMENTS = [
        # --- Quantum Computing ---
        ("qc_1", "Quantum", "Topological qubits use Majorana zero modes to protect quantum information against local environmental decoherence."),
        ("qc_2", "Quantum", "Surface code quantum error correction scales fault-tolerant logical qubits across 2D superconducting processor lattices."),
        ("qc_3", "Quantum", "Cryogenic dilution refrigerators maintain superconducting transmon qubits below 15 millikelvin to suppress thermal noise."),
        ("qc_4", "Quantum", "Photonic quantum computing achieves room-temperature entanglement routing via integrated silicon nitride waveguides."),
        ("qc_contra", "Quantum (Contradiction)", "Experimental evidence demonstrates that Majorana zero modes cannot sustain topological protection and suffer rapid decoherence."),

        # --- CRISPR Gene Editing ---
        ("bio_1", "CRISPR", "Clustered regularly interspaced short palindromic repeats guide Cas9 endonuclease to site-specific DNA cleavage in mammalian cells."),
        ("bio_2", "CRISPR", "Base-editing systems convert C-to-T transitions using engineered cytosine deaminases without double-strand breaks."),
        ("bio_3", "CRISPR", "Prime editing enables insertion, deletion and base substitution via reverse transcriptase fused to Cas9 nickase."),
        ("bio_contra", "CRISPR (Contradiction)", "In vivo off-target effects exceed acceptable limits even with high-fidelity Cas9 variants."),

        # --- Batteries/Energy ---
        ("energy_1", "Batteries", "Solid-state batteries replace liquid electrolytes with ceramic or polymer materials to improve safety and energy density."),
        ("energy_2", "Batteries", "Lithium-sulfur batteries achieve high specific capacity by converting sulfur cathodes and lithium metal anodes."),
        ("energy_contra", "Batteries (Contradiction)", "Sodium-ion batteries outperform lithium-ion in cold climates due to lower plating risk on sodium anodes."),

        # --- Contradictions ---
        ("contra_1", "Direct Contradiction", "Quantum entanglement cannot exist simultaneously with local hidden variables under relativistic causality constraints."),
        ("contra_2", "Direct Contradiction", "CRISPR editing efficiency increases with target GC-content, while off-targets decrease with increased PAM stringency thresholds."),
    ]

    print("Building PhaseChangeLattice with Ollama embeddings...")
    lattice = build_lattice(DOCUMENTS)
    
    # Save to JSON for Three.js loading
    save_lattice_state(lattice, "lattice_state.json")
    
    # Serve visualizer from project root
    os.chdir(os.path.dirname(__file__))
    server = HTTPServer(("", 8000), SimpleHTTPRequestHandler)
    
    print("\n🚀 Visualizer running at http://localhost:8000")
    print("   Press Ctrl+C to stop\n")
    
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        server.shutdown()


if __name__ == "__main__":
    main()
