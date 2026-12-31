# Crystalline Research Engine 🧬

A research exploration environment built around a physics-inspired knowledge lattice. Research concepts are represented as nodes positioned in 3D space; semantic relationships become connections, while interactive ripples provide an intuitive way to explore the structure. The current sample spans quantum computing, CRISPR and genetics, battery technology, and contradictions.

## 🚀 Features

- **3D Knowledge Lattice** - Explore the positions and relationships exported by the Python engine
- **Semantic Spatial Projection** - Node positions are derived from embedding vectors using principal component analysis (PCA)
- **Concept Search** - Find nodes by identifier, title, or research domain
- **Domain Navigation** - Filter the lattice by its actual topic metadata
- **Node Inspection** - Select a concept to inspect its identifier, domain, embedding dimensions, and connection count
- **Embedding Provenance** - A persistent status indicator distinguishes recorded semantic embeddings, explicitly non-semantic demo vectors, and legacy exports with unknown provenance
- **Source Ingestion Foundation** - Local PDF, HTML, Markdown, and text files, as well as supported public web URLs, can be normalized into stable, source-addressable passages and persisted with their original bytes
- **Graph-Propagating Ripples** - Click a node to send a visible pulse through its connected concepts; clicking empty space creates a local positional ripple
- **Visual Controls** - Toggle connections, labels, and ambient motion; reset the camera
- **Topic Color Coding** - Visual differentiation by research domain:
  - 🟦 **Cyan** = Quantum Computing concepts
  - 🟩 **Green** = CRISPR/Gene editing themes  
  - 🟧 **Orange** = Battery/energy topics
  - 🔴 **Red** = Paradoxes/contradictions
- **Interactive Visualization** - Three.js is loaded from a CDN; an internet connection is required
- **Local Development** - Run with Python's lightweight HTTP server

## 📦 Installation

### Prerequisites
- Python 3.8+
- Node.js (optional, for development)

### Setup

1. **Clone the repository:**
   ```bash
   git clone <your-repo-url>
   cd crystalline-research-engine
   ```

2. **Install dependencies:**
   ```bash
   pip install .
   ```

3. **Generate lattice state (optional):**
   ```bash
   python visualize.py --output lattice_state.json
   ```

## 🎮 Usage

The default installation does not install an embedding model. For meaningful semantic vectors, install one optional backend:

- **Local Ollama:** `pip install ".[ollama]"`, then make sure Ollama is running and `nomic-embed-text` is available (`ollama pull nomic-embed-text`).
- **Sentence Transformers:** `pip install ".[sentence-transformers]"`; the model is downloaded the first time embeddings are requested.

The embedding helper tries Sentence Transformers first, then Ollama's nomic-embed-text and all-minilm models. If no semantic backend works, it raises EmbeddingBackendUnavailable with setup instructions. It no longer silently substitutes random vectors, because that would create meaningless similarities, graph edges, and PCA positions.

For a deliberately non-semantic toy demonstration only, callers may explicitly use embed_sentences(texts, allow_random_fallback=True). The command-line tools expose the same opt-in as --allow-random-fallback. This emits a runtime warning. Do not use this option for research, comparisons, or exported semantic lattices.

### Option 1: Lightweight HTTP Server

```bash
python visualize.py --output lattice_state.json
python -m http.server 8000
# Open http://localhost:8000/visualizer.html
```

Every newly generated `lattice_state.json` includes an `embedding_provenance` object recording the backend, model and whether the vectors are semantic, plus `schema_version: 2`. Exports created before this field existed have unknown provenance; do not assume they were produced by a semantic backend.

The visualizer displays the export's embedding provenance in its header. Semantic provenance is identified by backend and model; explicitly non-semantic demo vectors receive a warning; legacy exports without metadata are labelled unknown rather than being presented as semantic. This is provenance supplied by the exporter, not independent validation of embedding quality.

The visualizer fetches `lattice_state.json`, so use an HTTP server rather than opening the HTML with `file://`. Three.js is loaded from jsDelivr, so the browser also needs internet access.

### Research source ingestion API

The ingestion layer is separate from embeddings and the visualization lattice. It accepts local PDF, HTML, Markdown, and plain-text files, plus public HTTP/HTTPS URLs serving those formats. `ingest_many` handles mixed path/URL batches, keeps successes in input order, and reports per-source failures without discarding successful imports. URL fetching validates destinations and redirects, rejects non-public IP ranges and non-standard ports, applies a timeout, and caps response size. PDF extraction uses pypdf and preserves page numbers. Scanned PDFs can optionally be OCR-processed with `pip install ".[ocr]"` plus a system Tesseract installation; pass `ocr=True` to `ingest_file`, `ingest_url`, or `ingest_many`. OCR is opt-in and only runs on pages where text extraction returns no text. Per-page diagnostics record whether text came from native extraction, OCR, or remained unavailable. The default source-size limit is 20 MiB and the default PDF page limit is 1,000; callers can override `max_bytes` and `max_pages`. The URL checks are defense in depth, not a substitute for host/container outbound-network restrictions. Markdown passages retain heading paths. Every document is identified by its raw-content SHA-256, and every passage has a stable ID plus zero-based, end-exclusive character offsets into the stored extracted text.

```python
from cre import SQLiteSourceStore, ingest_file, ingest_many, ingest_url

source_path = "papers/example.pdf"
document = ingest_file(source_path)
store = SQLiteSourceStore("research.sqlite3")
store.save(document)

# URLs are fetched with redirect validation and a bounded response size.
remote = ingest_url("https://example.org/research-paper.pdf")
store.save(remote)

# Batch import continues when an individual source fails.
batch = ingest_many(["papers/another-study.pdf", "https://example.org/study.html"])
for item in batch.documents:
    store.save(item)
for failure in batch.failures:
    print(failure.source, failure.error_type, failure.message)

for passage in store.list_passages(document.document_id):
    print(passage["span_id"], passage["page_number"], passage["text"])
```

Available bibliographic fields include title, authors, DOI, venue, publication date, abstract, keywords, and extracted reference entries. HTML citation metadata and PDF document information are preferred; text-based DOI/reference extraction is heuristic. Extracted reference entries retain source offsets and passage IDs when available. This metadata is source-derived and is not independently verified.

The SQLite store keeps original bytes separate from versioned extraction outputs and passage records. `SourceDocument` carries the original bytes into `store.save(document)`, so URL ingestion does not require fetching the source a second time. Identical content found at multiple locations is represented once with multiple source-location records. A future extractor version can add a new extraction and passage set without overwriting the old one. Empty or partially extractable sources carry explicit warnings. These records are intended to become the stable source layer for later claims, evidence, citations, and analysis; they are not themselves claims or verified evidence.

### Option 2: Full Demo

```bash
python demo.py
```

## 🎯 API

The Python module provides an interface for generating lattice states and managing research knowledge embeddings.

### Core Functions

```python
from visualize import DOCUMENTS, build_lattice, save_lattice_state

# Build the sample research lattice using the configured embedding backend
lattice = build_lattice(DOCUMENTS)

# Export the state consumed by visualizer.html
save_lattice_state(lattice, "lattice_state.json")
```

### Module Architecture

- **`ingestion.py`** - Source document normalization and stable passage extraction
- **`bibliography.py`** - Conservative bibliographic field and reference extraction
- **`source_store.py`** - SQLite persistence for sources, passages, extraction runs, claims, evidence, and methods
- **`research_records.py`** - Typed, provenance-aware claim/evidence/method records
- **`claim_extraction.py`** - Source-passage-grounded claim, evidence, and method extraction
- **`citations.py` / `citation_verification.py`** - Stored-source citations and passage-support verification
- **`retrieval.py`** - Provenance-aware semantic evidence index and retrieval
- **`synthesis.py`** - Evidence-linked research synthesis and structured findings
- **`assistant.py` / `research_cli.py`** - End-to-end workflow API and local CLI
- **`evaluation.py`** - Retrieval, citation-integrity, and synthesis-traceability metrics
- **`core_storage.py`** - Lattice data structures and persistence
- **`embedding.py`** - Concept embedding and similarity calculations
- **`interface.py`** - Radial semantic-query scoring over lattice nodes
- **`ingestion_security.py`** - Structural validation of citation digest lists (not source authentication)
- **`utils.py`** - Helper functions for geometry and math operations

## 🧪 Testing

Run the Playwright test suite:

```bash
pip install -e ".[dev]"
python -m playwright install chromium

python -m pytest -q
python test_visualizer.py
```

Tests verify:
- Three.js and canvas initialization
- Node and edge counts from lattice_state.json
- Controls and edge visibility toggling
- Clicking a rendered node opens its inspector; Escape clears the selection
- A node-origin ripple reaches connected nodes and edges in graph-hop order; background clicks create local ripples

## 📁 Project Structure

```
crystalline-research-engine/
├── src/cre/                 # Python modules
│   ├── __init__.py
│   ├── ingestion.py         # Source and passage extraction
│   ├── bibliography.py      # Bibliographic metadata and reference extraction
│   ├── source_store.py      # Source, claim, evidence, citation, and synthesis persistence
│   ├── research_records.py  # Typed claim/evidence/method records
│   ├── claim_extraction.py  # Source-grounded extraction
│   ├── citations.py         # Citation generation and integrity
│   ├── citation_verification.py
│   ├── retrieval.py         # Semantic evidence retrieval
│   ├── synthesis.py         # Evidence-grounded synthesis
│   ├── assistant.py         # End-to-end research workflow
│   ├── research_cli.py      # cre-research CLI
│   ├── evaluation.py        # Retrieval/citation/synthesis evaluation
│   ├── core_storage.py      # Lattice data models
│   ├── embedding.py         # Concept embeddings
│   ├── interface.py         # HTML integration
│   ├── ingestion_security.py
│   └── utils.py
├── visualizer.html          # Three.js 3D visualizer
├── visualize.py             # Lattice builder and JSON exporter
├── demo.py                  # Quick demo script
├── test_visualizer.py       # Playwright tests
├── README.md                # This file
├── requirements.txt         # Python dependencies
└── pyproject.toml           # Project configuration
```

## 🎨 Visual Components

- **Knowledge field** - Research nodes are placed using the 3D coordinates exported by the Python engine.
- **Domain rail** - Topic metadata drives the domain filters and color coding.
- **Inspector** - Selecting a node reveals its ID, topic, embedding dimensionality, and degree.
- **Connections** - Only relationships present in `lattice_state.json` are drawn.
- **Ripples** - Clicking a node sends a pulse along the lattice's actual edges, lighting connected nodes and links one hop at a time. Clicking empty space creates a local ring without graph propagation.

The visualizer is an exploratory rendering of the exported state; it does not infer or invent citations, evidence, or relationships.

## 🔧 Development

### Testing
```bash
pytest tests/              # Run pytest test suite
python test_visualizer.py  # Run Playwright browser tests
```

### Building
```bash
pip install build
python -m build           # Create distributable package
```

## 📝 License

This project is provided as-is for research and educational purposes.

## 🤝 Contributing

Contributions, issues, and feature requests are welcome! Feel free to check out [our Discord](#) if you want to chat about this project.

## 📧 Support

For support or inquiries, please email your preferred channel.

---

**Built with ❤️ using Three.js, Playwright, and Python 3**
