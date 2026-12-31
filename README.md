# Crystalline Research Engine 🧬

A research exploration environment built around a physics-inspired knowledge lattice. Research concepts are represented as nodes positioned in 3D space; semantic relationships become connections, while interactive ripples provide an intuitive way to explore the structure. The current sample spans quantum computing, CRISPR and genetics, battery technology, and contradictions.

## Features

- **3D Knowledge Lattice** - Explore positions and relationships exported by the Python engine.
- **Semantic Spatial Projection** - Node positions are derived from embedding vectors using PCA.
- **Concept Search and Domain Navigation** - Find nodes by identifier, title, or actual topic metadata.
- **Node Inspection** - Inspect identifiers, domains, embedding dimensions, and connection counts.
- **Graph-Propagating Ripples** - Click a node to pulse through connected concepts; clicking empty space creates a local ripple.
- **Visual Controls** - Toggle connections, labels, and ambient motion; reset the camera.
- **Interactive Visualization** - Three.js is loaded from a CDN; an internet connection is required.

## Installation

### Prerequisites
- Python 3.8+
- Node.js (optional, for development)

Clone the repository and install the base package:

    git clone <your-repo-url>
    cd crystalline-research-engine
    pip install .

## Semantic embedding setup

The default installation does not install an embedding model. A semantic backend is required to generate a meaningful research lattice:

- **Local Ollama:** install with pip install ".[ollama]", start Ollama, then run ollama pull nomic-embed-text.
- **Sentence Transformers:** install with pip install ".[sentence-transformers]"; the model downloads the first time embeddings are requested.

The embedding helper tries Sentence Transformers first, then Ollama's nomic-embed-text and all-minilm models. If no semantic backend works, it raises EmbeddingBackendUnavailable with setup instructions. It no longer silently substitutes random vectors, because that would create meaningless similarities, graph edges, and PCA positions.

For a deliberately non-semantic toy demonstration only, callers may explicitly use embed_sentences(texts, allow_random_fallback=True). This emits a runtime warning. Do not use this option for research, comparisons, or exported semantic lattices.

## Usage

Generate lattice state and serve the visualizer:

    python visualize.py --output lattice_state.json
    python -m http.server 8000

Open http://localhost:8000/visualizer.html. Use an HTTP server rather than opening the HTML with file://. Three.js is loaded from jsDelivr, so the browser also needs internet access.

Run the terminal demo:

    python demo.py

## API

    from visualize import DOCUMENTS, build_lattice, save_lattice_state

    lattice = build_lattice(DOCUMENTS)
    save_lattice_state(lattice, "lattice_state.json")

## Module architecture

- **core_storage.py** - Lattice data structures and persistence.
- **embedding.py** - Concept embedding and similarity calculations.
- **interface.py** - Radial semantic-query scoring over lattice nodes.
- **ingestion_security.py** - Structural validation of citation digest lists (not source authentication).
- **utils.py** - Helper functions for geometry and math operations.

## Testing

    pip install -e ".[dev]"
    python -m playwright install chromium
    python -m pytest -q
    python test_visualizer.py

Tests cover Three.js and canvas initialization, lattice data, visual controls, node inspection, and graph-hop ripple propagation.

## Project structure

    crystalline-research-engine/
    ├── src/cre/                 # Python modules
    ├── visualizer.html          # Three.js 3D visualizer
    ├── visualize.py             # Lattice builder and JSON exporter
    ├── demo.py                  # Quick demo script
    ├── test_visualizer.py       # Maintained Playwright browser test
    ├── README.md
    ├── requirements.txt
    └── pyproject.toml

## Visual components

- **Knowledge field** - Research nodes are placed using exported 3D coordinates.
- **Domain rail** - Topic metadata drives domain filters and color coding.
- **Inspector** - Selecting a node reveals its ID, topic, embedding dimensionality, and degree.
- **Connections** - Only relationships present in lattice_state.json are drawn.
- **Ripples** - Clicking a node pulses along actual graph edges, one hop at a time. Empty-space clicks create a local ring without graph propagation.

The visualizer is an exploratory rendering of the exported state; it does not infer or invent citations, evidence, or relationships.

## Development

Run pytest tests/ for the Python suite and python test_visualizer.py for the Playwright browser test. Install build and run python -m build to create a distributable package.

## License

This project is provided as-is for research and educational purposes.
