"""Terminal demo for the Crystalline Research Engine."""

import argparse

import numpy as np

from cre.core_storage import KnowledgeNode, PhaseChangeLattice
from cre.embedding import embed_sentences
from cre.interface import AcousticQueryEngine


ABSTRACTS = {
    "Quantum": [
        "Quantum computing utilizes qubits to solve problems intractable for classical computers.",
        "Superconducting qubits maintain coherence longer through error correction techniques.",
        "Topological qubits offer inherent fault tolerance via braiding anyons.",
        "Variational quantum eigensolvers optimize molecular energy calculations on NISQ devices.",
        "Quantum supremacy has been demonstrated in random circuit sampling tasks.",
    ],
    "CRISPR": [
        "CRISPR-Cas9 enables precise gene editing through bacterial adaptive immunity mechanisms.",
        "Base editors modify single DNA bases without creating double-strand breaks.",
        "Prime editors insert deletions and all 12 types of base substitutions in targeted genes.",
        "CRISPR screening identifies genetic determinants of cellular phenotypes at scale.",
        "Epigenetic editing uses CRISPR to activate or repress gene expression reversibly.",
    ],
    "Batteries": [
        "Solid-state batteries use ceramic or polymer electrolytes instead of liquid separators.",
        "Sulfur cathodes offer 1675 mAh/g capacity but suffer from polysulfide shuttle effects.",
        "Silicon anodes provide 4200 mAh/g capacity with significant volume expansion challenges.",
        "Lithium-metal batteries enable high energy density but face dendrite growth issues.",
        "Garnet electrolytes combine high conductivity with mechanical strength for safety.",
    ],
}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the Crystalline Research Engine demo.")
    parser.add_argument(
        "--allow-random-fallback",
        action="store_true",
        help="Use explicitly non-semantic random vectors (demo/testing only).",
    )
    args = parser.parse_args(argv)

    def embed(texts):
        options = {"allow_random_fallback": True} if args.allow_random_fallback else {}
        return embed_sentences(texts, return_metadata=True, **options)

    print("=" * 70)
    print("Crystalline Research Engine — Research Lattice Demo")
    print("=" * 70)

    documents = [
        (topic, abstract)
        for topic, abstracts in ABSTRACTS.items()
        for abstract in abstracts
    ]
    texts = [abstract for _, abstract in documents]

    print(f"\nEmbedding {len(texts)} research abstracts...")
    embeddings, provenance = embed(texts)
    print(f"  Embedding backend: {provenance['backend']}")
    print(f"  Embedding model: {provenance['model'] or 'not recorded'}")
    print(f"  Semantic embeddings: {provenance['semantic']}")
    if embeddings.ndim != 2 or embeddings.shape[0] != len(documents):
        raise RuntimeError(
            f"Embedding backend returned {embeddings.shape}; "
            f"expected {len(documents)} rows."
        )

    lattice = PhaseChangeLattice(baseline=0.4)
    for index, ((topic, abstract), embedding) in enumerate(zip(documents, embeddings)):
        node = KnowledgeNode(
            id=f"node_{index:03d}",
            embedding=embedding,
        )
        node.metadata.update({"topic": topic, "abstract": abstract})
        lattice.add_node(node)

    print("\nLattice statistics:")
    print(f"  Nodes: {len(lattice.nodes)}")
    print(f"  Edges: {len(lattice.edges)}")
    if lattice.edges:
        weights = list(lattice.edges.values())
        print(f"  Edge stiffness range: [{min(weights):.3f}, {max(weights):.3f}]")

    print("\nRelaxing lattice (3 steps)...")
    for _ in range(3):
        lattice.relax_step()

    query_text = "quantum computing and error correction"
    print(f"\nQuerying: {query_text!r}")
    query_embeddings, query_provenance = embed([query_text])
    if query_provenance != provenance:
        raise RuntimeError(
            "Query and lattice embeddings came from different backends or models; "
            "refusing to compare vectors from different embedding spaces."
        )
    if query_embeddings.ndim != 2 or query_embeddings.shape != (1, embeddings.shape[1]):
        raise RuntimeError(
            f"Query embedding backend returned {query_embeddings.shape}; "
            f"expected (1, {embeddings.shape[1]})."
        )
    query_embedding = query_embeddings[0]
    results = AcousticQueryEngine(lattice).strike_query(
        query_embedding,
        np.zeros(3),
        steps=20,
    )

    print(f"\nTop {min(3, len(results))} matching nodes:")
    for rank, node in enumerate(results[:3], start=1):
        print(f"  {rank}. {node.id} [{node.metadata['topic']}] — amplitude {node.amplitude:.4f}")

    print("\nDemo completed.")
    print("=" * 70)


if __name__ == "__main__":
    main()
