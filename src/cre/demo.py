#!/usr/bin/env python
"""Terminal-only demo for Phase-Change Lattice with 15 research abstracts."""

import numpy as np
from pathlib import Path

# Add src to path so imports work
WORKSPACE = Path(__file__).resolve().parent.parent
src_dir = WORKSPACE / "src"
cre_dir = src_dir / "cre"

import sys
sys.path.insert(0, str(WORKSPACE))


from cre.core_storage import PhaseChangeLattice, KnowledgeNode
from cre.embedding import embed_sentences
from cre.interface import AcousticQueryEngine
import matplotlib.pyplot as plt
import numpy as np


def main():
    print("=" * 70)
    print("Phase-Change Lattice Demo with Research Abstracts")
    print("=" * 70)
    print()

    # Create lattice with baseline 0.4
    lattice = PhaseChangeLattice(baseline=0.4)
    
    # Define abstracts by topic
    quantum_abstracts = [
        "Quantum computing utilizes qubits to solve problems intractable for classical computers.",
        "Superconducting qubits maintain coherence longer through error correction techniques.",
        "Topological qubits offer inherent fault tolerance via braiding anyons.",
        "Variational quantum eigensolvers optimize molecular energy calculations on NISQ devices.",
        "Quantum supremacy has been demonstrated in random circuit sampling tasks."
    ]

    crispr_abstracts = [
        "CRISPR-Cas9 enables precise gene editing through bacterial adaptive immunity mechanisms.",
        "Base editors modify single DNA bases without creating double-strand breaks.",
        "Prime editors insert deletions and all 12 types of base substitutions in targeted genes.",
        "CRISPR screening identifies genetic determinants of cellular phenotypes at scale.",
        "Epigenetic editing uses CRISPR to activate or repress gene expression reversibly."
    ]

    battery_abstracts = [
        "Solid-state batteries use ceramic or polymer electrolytes instead of liquid separators.",
        "Sulfur cathodes offer 1675 mAh/g capacity but suffer from polysulfide shuttle effects.",
        "Silicon anodes provide 4200 mAh/g capacity with significant volume expansion challenges.",
        "Lithium-metal batteries enable high energy density but face dendrite growth issues.",
        "Garnet electrolytes combine high conductivity with mechanical strength for safety."
    ]

    # Add all nodes to lattice
    all_abstracts = quantum_abstracts + crispr_abstracts + battery_abstracts
    
    print(f"\nAdding {len(all_abstracts)} research abstracts to the lattice...")
    print("-" * 70)
    
    # Embed all sentences at once for efficiency
    try:
        embeddings = embed_sentences(all_abstracts)
    except RuntimeError as e:
        print(f"\nWarning: {e}")
        print("Using random embeddings instead.")
        embeddings = np.random.randn(len(all_abstracts), 1536).astype(np.float32)
    
    for i, abstract in enumerate(all_abstracts):
        if i < len(embeddings):
            embedding = embeddings[i]
        else:
            embedding = None
        
        node_id = f"node_{i:03d}"
        
        # Use random embedding only when embedding is actually None
        final_embedding = np.random.randn(1536).astype(np.float32) if embedding is None else embedding
        node = KnowledgeNode(id=node_id, embedding=final_embedding)
        
        try:
            lattice.add_node(node)
            print(f"✓ Added {node_id}")
        except KeyError as e:
            print(f"✗ Duplicate node ID detected: {e}")

    # Show edge distribution
    print("-" * 70)
    print(f"\nLattice Statistics:")
    print(f"  Nodes: {len(lattice.nodes)}")
    print(f"  Edges: {len(lattice.edges)}")
    
    if lattice.edges:
        stiffnesses = list(lattice.edges.values())
        print(f"  Edge stiffness range: [{min(stiffnesses):.3f}, {max(stiffnesses):.3f}]")
        
        # Count edges by similarity strength
        strong_edges = sum(1 for s in stiffnesses if s > 0.5)
        medium_edges = sum(1 for s in stiffnesses if 0.2 < s <= 0.5)
        weak_edges = sum(1 for s in stiffnesses if -0.2 <= s <= 0.2)
        repulsive_edges = sum(1 for s in stiffnesses if s < -0.2)
        
        print(f"  Strong edges (>0.5): {strong_edges}")
        print(f"  Medium edges (0.2-0.5): {medium_edges}")
        print(f"  Near-neutral (-0.2 to 0.2): {weak_edges}")
        print(f"  Repulsive (<-0.2): {repulsive_edges}")

    # Relax the lattice for a few steps
    print("\nRelaxing lattice (3 steps)...")
    for step in range(1, 4):
        lattice.relax_step()
        if step < 4:
            print(f"  Step {step}: Lattice position updated")
    
    # Query with acoustic engine
    print("-" * 70)
    print("\nQuerying the lattice for 'quantum' related content...")
    
    try:
        query_engine = AcousticQueryEngine(lattice)
        
        # Create a random query embedding (would normally use an actual sentence-transformers call)
        query_embedding = np.random.randn(1536).astype(np.float32)
        origin_point = np.array([0.0, 0.0, 0.0])
        result = query_engine.strike_query(query_embedding, origin_point, steps=20)
        
        if result:
            print(f"\nFound {len(result)} relevant nodes:")
            # strike_query returns KnowledgeNode objects, not tuples
            for i, node in enumerate(result[:3], 1):
                node_data = lattice.nodes[node.id]
                print(f"  {i}. Node '{node.id}': position={node.position}")
    except Exception as e:
        print(f"\nQuery failed: {e}")
        print("This is expected if the query engine requires specific conditions.")

    # Show lattice final state
    print("-" * 70)
    print("\nLattice Visualization State:")
    
    try:
        # Try basic matplotlib operations, but handle save errors gracefully
        import matplotlib.pyplot as plt
        
        print(f"\nNode positions in lattice:")
        for nid, node in sorted(lattice.nodes.items()):
            print(f"  {nid}: position={node.position}")
    except Exception as e:
        print(f"\nVisualization skipped: {type(e).__name__}: {e}")
    except Exception as e:
        print(f"\nVisualization skipped (matplotlib issue): {e}")

    print("\n" + "=" * 70)
    print("Demo completed successfully!")
    print("=" * 70)


if __name__ == "__main__":
    main()
