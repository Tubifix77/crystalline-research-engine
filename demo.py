import numpy as np
from cre.core_storage import KnowledgeNode, PhaseChangeLattice
from cre.embedding import embed_sentences
from cre.interface import AcousticQueryEngine

# 15 forsknings-abstracts fordelt på 3 emner + 2 direkte modstridende påstande
DOCUMENTS = [
    # --- Emne 1: Quantum Computing ---
    ("qc_1", "Quantum", "Topological qubits use Majorana zero modes to protect quantum information against local environmental decoherence."),
    ("qc_2", "Quantum", "Surface code quantum error correction scales fault-tolerant logical qubits across 2D superconducting processor lattices."),
    ("qc_3", "Quantum", "Cryogenic dilution refrigerators maintain superconducting transmon qubits below 15 millikelvin to suppress thermal noise."),
    ("qc_4", "Quantum", "Photonic quantum computing achieves room-temperature entanglement routing via integrated silicon nitride waveguides."),
    ("qc_contra", "Quantum (Contradiction)", "Experimental evidence demonstrates that Majorana zero modes cannot sustain topological protection and suffer rapid decoherence."),

    # --- Emne 2: CRISPR Gene Editing ---
    ("bio_1", "CRISPR", "CRISPR-Cas9 base editing enables precise single-nucleotide conversions without inducing double-strand DNA breaks."),
    ("bio_2", "CRISPR", "Prime editing combines a Cas9 nickase with reverse transcriptase to write new genetic information directly into target DNA."),
    ("bio_3", "CRISPR", "Lipid nanoparticle delivery vehicles transport Cas9 mRNA safely to hepatocytes for in vivo genome therapy."),
    ("bio_4", "CRISPR", "Off-target cleavage risks in Cas9 nucleases are minimized using high-fidelity engineered guide RNA scaffolds."),
    ("bio_contra", "CRISPR (Contradiction)", "Clinical safety trials reveal widespread unintended chromosomal rearrangements caused by CRISPR base editing in human cells."),

    # --- Emne 3: Solid-State Batteries ---
    ("bat_1", "Batteries", "Sulfide-based solid electrolytes exhibit high lithium-ion conductivity comparable to conventional liquid organic electrolytes."),
    ("bat_2", "Batteries", "Lithium metal anodes paired with ceramic garnet electrolytes prevent dendrite propagation during fast charging cycles."),
    ("bat_3", "Batteries", "Interfacial resistance between solid electrolytes and cathodes limits high-rate discharge performance in all-solid-state cells."),
    ("bat_4", "Batteries", "Dry-electrode manufacturing reduces solvent recovery costs for high-energy-density solid-state battery production."),
    ("bat_5", "Batteries", "Silicon-carbon composite anodes buffer volumetric expansion and improve cycle stability in next-generation lithium cells."),
]


def main():
    print("1. Henter embeddings fra lokal Ollama (nomic-embed-text)...")
    texts = [doc[2] for doc in DOCUMENTS]
    embeddings = embed_sentences(texts)

    print(f"   Modtog {embeddings.shape[0]} normaliserede vektorer (dim={embeddings.shape[1]}).\n")

    # 2. Byg krystallen
    lattice = PhaseChangeLattice()
    for (doc_id, topic, _), emb in zip(DOCUMENTS, embeddings):
        node = KnowledgeNode(
            id=f"{doc_id} [{topic}]",
            embedding=emb,
            position=np.random.normal(0.0, 0.2, size=3),
        )
        lattice.add_node(node)

    print(f"2. Krystal oprettet med {len(lattice.nodes)} noder og {len(lattice.edges)} semantiske bånd.")
    print(f"   (baseline={lattice.baseline}, threshold=0.50)")

    # 3. Afspænd krystallen (Phase-Change Relaxation)
    print("3. Afspænder gitteret i 300 tidsskridt...")
    for _ in range(300):
        lattice.relax_step()

    # Tjek gennemsnitlig afstand inden for emner vs. mellem emner
    qc_nodes = [n for nid, n in lattice.nodes.items() if nid.startswith("qc_")]
    bio_nodes = [n for nid, n in lattice.nodes.items() if nid.startswith("bio_")]
    
    intra_dist = np.linalg.norm(qc_nodes[0].position - qc_nodes[1].position)
    inter_dist = np.linalg.norm(qc_nodes[0].position - bio_nodes[0].position)
    print(f"   Afstand mellem to Quantum-noder:  {intra_dist:.3f}")
    print(f"   Afstand mellem Quantum og CRISPR: {inter_dist:.3f}\n")

    # 4. Akustisk søgning ("Slå på krystallen som en stemmegaffel")
    query_text = "fault tolerant topological quantum error correction"
    print(f"4. Sender akustisk søgebølge ind i krystallen:\n   Query: '{query_text}'\n")
    
    query_emb = embed_sentences([query_text])[0]
    engine = AcousticQueryEngine(lattice)
    
    # Slå bølgen an fra midten af krystallen (0, 0, 0)
    results = engine.strike_query(query_embedding=query_emb, origin_point=np.zeros(3), steps=25)

    print("Top 5 resonerende noder (højest vibrations-amplitude):")
    print("-" * 72)
    for rank, node in enumerate(results[:5], start=1):
        pos_str = f"({node.position[0]:+.2f}, {node.position[1]:+.2f}, {node.position[2]:+.2f})"
        print(f"#{rank} | Amp: {node.amplitude:.4f} | Pos: {pos_str} | {node.id}")


if __name__ == "__main__":
    main()
