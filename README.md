# Crystalline Research Engine

Crystalline Research Engine (CRE) is an experimental, local-first research assistant and 3D knowledge-lattice explorer. Its research workflow ingests source documents, extracts source-grounded claims and evidence, generates citations from stored records, optionally checks citation support, retrieves evidence semantically, and produces structured synthesis linked to retrieved evidence.

**Status:** working research prototype, not a production-ready or independently validated research system. Automated tests and the synthetic evaluation smoke dataset check software behaviour and traceability; they do not establish factual accuracy or answer faithfulness.

## Implemented capabilities

### Research workflow
- **Document ingestion:** local PDF, HTML, Markdown, and plain-text files, plus supported public HTTP/HTTPS URLs.
- **Source preservation:** original bytes, content SHA-256, source locations, versioned extraction outputs, stable passage IDs, and exact extracted-text offsets.
- **Bibliographic extraction:** conservative title, author, DOI, venue, date, abstract, keyword, and reference-entry extraction from document metadata and text. Text-derived fields are heuristic and not independently verified.
- **Optional OCR:** scanned PDF pages can be OCR-processed when explicitly enabled and the optional dependencies plus system Tesseract are installed.
- **Claim and evidence extraction:** an Ollama chat model extracts typed claims, evidence excerpts, methods, and relationships from source passages. Raw model output and per-passage failures are retained.
- **Citation generation and checking:** citations are built from stored source metadata and locations. A separate model-backed verifier assesses whether a cited passage supports, contradicts, qualifies, or fails to establish a claim. Integrity checks and support assessments are distinct.
- **Semantic evidence retrieval:** indexed evidence retains exact passage context and embedding backend/model provenance. Retrieval refuses non-semantic vectors and detects stale or model-mismatched indexes.
- **Evidence-grounded synthesis:** an Ollama chat model produces answers and structured findings (agreement, contradiction, research gap, dependency, and competing explanation), with references validated against retrieved evidence and persisted for inspection.
- **Evaluation harness:** synthetic retrieval smoke data and metrics for retrieval, citation integrity/support coverage, synthesis reference validity, and finding-to-evidence traceability.
- **SQLite workspace:** source and research records persist locally. WAL mode, a busy timeout, consistent backup, and integrity/foreign-key checks are available.

### 3D lattice visualizer
The separate visualizer displays an exported concept lattice. Node positions are projected from embeddings using PCA; connections are based on the lattice similarity construction. Node-origin ripples propagate over actual graph edges, while empty-space clicks create local ripples.

The visualizer is an exploratory view of the exported lattice. Its similarity links are not verified evidence relationships and it does not independently validate claims or citations.

## Requirements and installation

- Python 3.8 or newer (as declared in pyproject.toml).
- An Ollama service and suitable chat/embedding models for the full local research workflow.
- Internet access in the browser to load Three.js from jsDelivr for the visualizer.
- Optional system Tesseract installation for OCR.

Clone and install:

~~~bash
git clone https://github.com/Tubifix77/crystalline-research-engine.git
cd crystalline-research-engine
python -m pip install .
~~~

Optional components:

~~~bash
# Ollama chat and embedding client
python -m pip install ".[ollama]"
ollama pull nomic-embed-text

# Alternative embedding backend
python -m pip install ".[sentence-transformers]"

# Scanned-PDF OCR (also requires system Tesseract)
python -m pip install ".[ocr]"

# Development and tests
python -m pip install -e ".[dev]"
python -m playwright install chromium
~~~

The embedding helper tries Sentence Transformers first, then Ollama's nomic-embed-text and all-minilm models. If no semantic backend is available, it raises an error rather than silently inventing vectors. Random fallback is disabled by default and is not accepted by research retrieval.

Ollama chat model names are supplied explicitly to extraction, verification, and synthesis commands. Pull and start a compatible chat model; for example:

~~~bash
ollama pull llama3.1
~~~

The embedding model and chat model serve different purposes. Installing the Ollama Python extra does not itself install or start the Ollama service or download models.

## Quick start: research assistant

The installed command is cre-research. By default it creates research.sqlite3 in the current directory. Use --db PATH before the subcommand to choose another workspace.

### One-command workflow

The workflow command performs ingestion, claim/evidence extraction, citation generation, optional citation-support verification, semantic indexing, and synthesis:

~~~bash
cre-research --db research.sqlite3 workflow papers/study.pdf https://example.org/related-study.html \
  --query "What evidence supports the proposed effect, and where do the sources disagree?" \
  --extract-model llama3.1 \
  --verify-model llama3.1 \
  --synthesis-model llama3.1
~~~

The --verify-model option is optional. If omitted, citations remain unverified; synthesis is instructed to distinguish unverified evidence from verified support. The command emits JSON, including ingestion failures and stage results. A failed extraction for one document is reported rather than silently treated as successful.

### Run each stage separately

~~~bash
# 1. Ingest local files and/or public URLs
cre-research --db research.sqlite3 ingest papers/study.pdf https://example.org/related-study.html

# 2. Use a document_id from the JSON output above
cre-research --db research.sqlite3 extract DOCUMENT_ID --model llama3.1

# 3. Optionally assess citation support
cre-research --db research.sqlite3 verify DOCUMENT_ID --model llama3.1

# 4. Build or refresh the semantic evidence index
cre-research --db research.sqlite3 index

# 5. Ask a question against indexed evidence
cre-research --db research.sqlite3 ask "What do the sources say about the intervention?" --model llama3.1

# Inspect stored results
cre-research --db research.sqlite3 list
cre-research --db research.sqlite3 show SYNTHESIS_ID
cre-research --db research.sqlite3 inspect-evidence EVIDENCE_ID
~~~

Rebuild the index after adding or changing extracted evidence. The index records its embedding model and embedded-text hash; stale indexes and query/index model mismatches are rejected rather than silently mixed.

### Ingestion limits and OCR

The ingest and workflow commands accept:
- --timeout (default 15 seconds per URL request)
- --max-bytes (default 20 MiB per source)
- --max-pages (default 1,000 PDF pages)
- --ocr to enable OCR for PDF pages without native text
- --ocr-language (default eng)

The Python API exposes the same controls through ResearchAssistant.ingest_sources() and ResearchAssistant.run_workflow(). Local file ingestion also enforces byte and page limits.

URL ingestion supports public HTTP/HTTPS destinations on standard ports. Redirect targets are revalidated, DNS answers are checked and pinned to the socket connection, the original hostname is retained for TLS verification, environment proxies are disabled, and response size/time are bounded. These controls are defense in depth, not a substitute for host/container outbound-network restrictions. Do not expose this prototype as an unrestricted URL-fetching service.

## Source ingestion API

The lower-level ingestion API can be used without running model extraction:

~~~python
from cre import SQLiteSourceStore, ingest_file, ingest_many, ingest_url

store = SQLiteSourceStore("research.sqlite3")
document = ingest_file("papers/example.pdf")
store.save(document)

remote = ingest_url("https://example.org/research-paper.pdf")
store.save(remote)

batch = ingest_many([
    "papers/another-study.pdf",
    "https://example.org/study.html",
])
for item in batch.documents:
    store.save(item)
for failure in batch.failures:
    print(failure.source, failure.error_type, failure.message)

for passage in store.list_passages(document.document_id):
    print(
        passage["span_id"], passage["page_number"],
        passage["section_path"], passage["char_start"],
        passage["char_end"], passage["text"],
    )
~~~

Supported formats are PDF, HTML, Markdown, and plain text. PDF passages retain page numbers; Markdown/HTML extraction can retain heading paths; passages carry zero-based, end-exclusive offsets into stored extracted text. Every document is content-addressed by SHA-256. Identical bytes can have multiple source-location records.

ingest_many() preserves successful-document input order and reports failures separately, so one bad source does not discard other successful imports. Empty or partially extractable sources carry explicit warnings. OCR is opt-in and only attempted for pages without native extracted text.

Original bytes are stored separately from versioned extraction outputs and passage records. This source layer is the basis for later claims and evidence; ingestion alone does not establish that a document is reliable or that a passage supports a claim.

## Evaluation

A small synthetic smoke dataset is provided at evals/research_smoke.json. Seed it into a separate test workspace:

~~~bash
python evals/seed_smoke_corpus.py --db research-eval.sqlite3
cre-research --db research-eval.sqlite3 evaluate \
  --dataset evals/research_smoke.json --top-k 3
~~~

Retrieval metrics include precision@k, recall@k, mean reciprocal rank, and hit rate. Citation and synthesis metrics can be run against stored record IDs:

~~~bash
cre-research --db research-eval.sqlite3 evaluate \
  --dataset evals/research_smoke.json --claim-id CLAIM_ID

cre-research --db research-eval.sqlite3 evaluate \
  --dataset evals/research_smoke.json \
  --synthesis-id SYNTHESIS_ID \
  --synthesis-case-id photovoltaic-synthesis
~~~

See evals/README.md for metric definitions and interpretation. The smoke dataset is synthetic and not human-reviewed. Source-support rate is a proxy derived from stored verifier verdicts, not an independent judgment of answer truth or faithfulness.

## Workspace backup and integrity

The SQLite workspace contains original source bytes and research records. Treat it as sensitive research data and protect both the database and backups.

~~~bash
# Create a consistent SQLite backup, including committed WAL content
cre-research --db research.sqlite3 backup --output backups/research.sqlite3

# Check SQLite page integrity and foreign-key consistency
cre-research --db research.sqlite3 check
~~~

The backup destination must differ from the live database path. Store backups separately and periodically test restoration. WAL mode and a busy timeout improve local concurrency; they do not replace backup monitoring or deployment recovery planning.

## 3D visualizer

Generate an export using a configured semantic embedding backend, then serve the repository directory over HTTP:

~~~bash
python visualize.py --output lattice_state.json
python -m http.server 8000
~~~

Open http://localhost:8000/visualizer.html. The browser needs internet access to load Three.js from jsDelivr; use an HTTP server rather than opening the page with file://.

New lattice exports include schema_version 2 and embedding_provenance with the backend, model, and semantic flag. The visualizer distinguishes semantic, explicitly non-semantic, and unknown/legacy provenance. Provenance is exporter-supplied metadata, not independent validation of embedding quality. Older exports without provenance metadata are labelled unknown.

For a deliberately non-semantic toy visualization only, callers may explicitly use embed_sentences(texts, allow_random_fallback=True). This emits a warning. Do not use random fallback for research, comparisons, evidence retrieval, or research conclusions.

## Python API

The high-level API is cre.ResearchAssistant:

~~~python
from cre import ResearchAssistant

assistant = ResearchAssistant("research.sqlite3")
ingestion = assistant.ingest_sources(["papers/study.pdf"])
document_id = ingestion["documents"][0]["document_id"]

extraction = assistant.extract_document(document_id, model="llama3.1")
verification = assistant.verify_document(document_id, model="llama3.1")
index_summary = assistant.build_index()
answer = assistant.ask("What does this source report?", model="llama3.1")
~~~

The constructor accepts optional injected embedder and model clients for testing or custom integrations. The default claim extraction, citation verifier, and synthesis clients use Ollama.

## Module architecture

- ingestion.py — source normalization, URL fetching, and stable passage extraction
- bibliography.py — bibliographic field and reference-entry extraction
- source_store.py — SQLite persistence, migrations, backup, and integrity checks
- research_records.py — typed claim, evidence, method, and relationship records
- claim_extraction.py — source-passage-grounded model extraction
- citations.py / citation_verification.py — stored-source citations and support verification
- retrieval.py — provenance-aware semantic evidence indexing and retrieval
- synthesis.py — evidence-linked answers and structured findings
- assistant.py / research_cli.py — end-to-end workflow API and CLI
- evaluation.py — retrieval, citation-integrity, and synthesis-traceability metrics
- core_storage.py / embedding.py / interface.py — concept lattice, embeddings, and query scoring
- visualize.py / visualizer.html — sample lattice generation and interactive 3D view

## Tests

~~~bash
python -m pip install -e ".[dev]"
python -m playwright install chromium
python -m pytest -q
python test_visualizer.py
~~~

The automated suite covers ingestion and passage locations, extraction/citation/retrieval/synthesis behaviour, evaluation metrics, SQLite migrations and reliability, and browser-level visualizer interactions. Passing tests demonstrate covered software properties; they do not constitute a benchmark of research correctness.

## Current limitations and responsible use

CRE is not yet a production-ready research assistant:
- Model-extracted claims, bibliographic metadata, and citation-support verdicts can be wrong and require human review.
- A citation pointing to an existing passage does not prove that the passage establishes the claim.
- The current evaluation corpus is synthetic; an independently annotated expert-reviewed benchmark and answer-faithfulness assessment remain outstanding.
- The system has no production authentication/authorization, multi-user isolation, deployment observability, managed secret handling, or demonstrated high-load operation.
- Host/container egress policy, monitored backup/restore drills, and deployment-specific security review remain necessary.
- The visualizer's semantic similarity links are exploratory, not verified evidence links.

Use CRE to explore and organize research, not as an autonomous authority for scientific, clinical, legal, policy, or other high-impact conclusions. Inspect original sources and verify important claims independently.

## License and contributions

The project is provided as-is for research and educational purposes. Contributions, issues, and feature requests are welcome through the GitHub repository: https://github.com/Tubifix77/crystalline-research-engine
