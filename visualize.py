"""Export PhaseChangeLattice state and serve 3D visualizer on localhost:8000."""

import json
import argparse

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


def main(argv=None):
    """Build and export the demo lattice without starting a web server."""
    parser = argparse.ArgumentParser(description="Generate a Crystalline Research Engine lattice export.")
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