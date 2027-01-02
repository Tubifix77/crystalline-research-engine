# Crystalline Research Engine

Crystalline Research Engine (CRE) is an experimental, local-first research assistant and 3D knowledge-lattice explorer. Its research workflow ingests source documents, extracts source-grounded claims and evidence, generates citations from stored records, optionally checks citation support, retrieves evidence semantically, and produces structured synthesis linked to retrieved evidence.

**Status:** working research prototype, not a production-ready or independently validated research system. Automated tests and the synthetic evaluation smoke dataset check software behaviour and traceability; they do not establish factual accuracy or answer faithfulness.

## Implemented capabilities

### Research workflow
- **Document ingestion:** local PDF, HTML, Markdown, and plain-text files, plus supported public HTTP/HTTPS URLs. Native PDF text extraction uses PyMuPDF with Unicode NFKC normalization; original PDF bytes and SHA-256 identity are preserved.
- **Human-assisted research acquisition:** OpenAlex discovery, persistent candidate queue, bounded access checks, normal-browser hand-off for interactive access, and explicitly approved local-file import with provenance.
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
The visualizer now has two deliberately separate modes:

- **Exploratory topology:** the original embedding-projected concept lattice. Similarity-based connections and graph ripples are useful for exploration, but are not evidence relationships.
- **Research evidence:** a versioned export of persisted claims, evidence passages, source locations, citation provenance, and explicit claim/evidence assessments. Support relationships attract, source provenance is shown in cyan, and source-checked model-assessed contradictions repel.

The research mode does not infer support or contradiction from embedding similarity. Model assessments are fallible, and visual force or colour is not proof of factual truth. See the research lattice export instructions below.

## Requirements and installation

For a Windows PowerShell installation guide, see [INSTALLATION.md](INSTALLATION.md).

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

## Semi-automatic research acquisition

CRE can discover scholarly works and keep an acquisition queue in the same local SQLite workspace. The initial discovery provider is OpenAlex; returned metadata is discovery metadata, not an independent verification of the paper or its contents.

~~~bash
# Search scholarly metadata and save candidates
cre-research --db research.sqlite3 discover "active and programmable metamaterials" --limit 15

# Review saved candidates and copy a candidate_id
cre-research --db research.sqlite3 acquisition-list

# Check whether the advertised full-text or landing-page URL is retrievable
cre-research --db research.sqlite3 acquisition-check CANDIDATE_ID

# Open the candidate in your normal browser when manual access is needed
cre-research --db research.sqlite3 acquisition-open CANDIDATE_ID

# After you have independently saved a permitted PDF/HTML/text copy:
cre-research --db research.sqlite3 acquisition-import CANDIDATE_ID papers/paper.pdf
~~~

The import command displays the candidate and selected file, then requires the exact confirmation **IMPORT**. It uses the existing local-file ingestion path and records the resulting content hash and document ID. The candidate-to-file association is explicitly marked **user-asserted and not independently verified**.

Access checks are conservative heuristics. They can identify common CAPTCHA/access-denied markers, but cannot prove that a retrieved page is the intended paper. A challenge page is never saved as a research document by the access check. If the check reports **needs_browser**, **metadata_only**, or an uncertain retrieval failure, open the candidate manually and complete any legitimate access step yourself.

CRE does not solve, bypass, outsource, or automate CAPTCHA challenges; does not scrape browser cookies or authenticated sessions; and does not circumvent paywalls or licensing restrictions. Use only copies you are permitted to obtain and process. After import, continue with the normal **extract**, **verify**, **index**, and **ask** workflow. The normal ingestion URL security checks remain in force.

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

The browser visualizer supports two modes. Keep the corresponding JSON export in the repository directory beside `visualizer.html`, then open the page through a local HTTP server. The browser needs internet access to load Three.js from jsDelivr; do not open the page with `file://`.

### Exploratory topology

Generate the original similarity-based lattice:

~~~bash
python visualize.py --output lattice_state.json
~~~

Node positions are projected from embeddings using PCA; connections are based on the lattice similarity construction. New exports include `schema_version: 2` and `embedding_provenance` (backend, model, and semantic flag). The visualizer distinguishes semantic, explicitly non-semantic, and unknown/legacy provenance. This metadata is supplied by the exporter; it is not independent validation of embedding quality.

For a deliberately non-semantic toy visualization only, callers may explicitly use `embed_sentences(texts, allow_random_fallback=True)`. This emits a warning. Do not use random fallback for research, comparisons, evidence retrieval, or research conclusions.

### Research evidence mode

Export the persisted research graph from an existing CRE database:

~~~bash
cre-research --db research.sqlite3 export-lattice --output research_lattice.json
~~~

To limit the export to claims originating in one or more documents, repeat `--document-id`:

~~~bash
cre-research --db research.sqlite3 export-lattice \
  --document-id DOCUMENT_ID \
  --output research_lattice.json
~~~

The exporter opens the SQLite database read-only. Research lattice exports currently use `schema_version: 1` and contain stable namespaced record IDs, deterministic initial positions, corpus metadata, and the source and assessment provenance available in the database. The default output is `research_lattice.json`; place that file beside `visualizer.html`.

Start the local server:

~~~bash
python -m http.server 8000
~~~

Open http://localhost:8000/visualizer.html and select **Research evidence**.

The graph contains three node types:

- **Claims:** extracted propositions, their origin passage, offsets, and extraction provenance.
- **Evidence:** exact quoted text, passage ID and text, offsets, page/section information, and extraction provenance.
- **Sources:** stored source locations, document IDs, source URIs, content hashes, and source metadata.

Relationship semantics are intentionally strict:

- **Green, attractive:** a persisted claim/evidence `supports` relation for which every linked citation passes stored-source integrity and the completed citation verifier assesses support.
- **Red, repulsive:** a persisted `contradicts` relation meeting the same source-integrity requirement and receiving a completed contradiction verdict.
- **Cyan:** evidence-to-source citation provenance. This identifies where evidence came from; it is not itself a support assessment.
- **Neutral:** unassessed, incomplete, conflicting, or disagreeing relationships. They remain visible but exert no signed force.

Green and red relationships are **source-checked, model-assessed**, not independently proven. The verifier can be wrong. A source hash or citation-location match does not establish that the passage is authoritative or that its interpretation is correct. CRE does not yet persist human-review status or explicit claim-to-claim contradiction assessments; red contradiction edges currently connect a claim to evidence that challenges it. Embedding similarity never creates research-evidence edges.

The SQLite database remains authoritative; the JSON file is a derived visualization export. Re-export after changing claims, evidence, citations, or verification results. The visualizer rejects unsupported research-export schema versions rather than guessing how to interpret them.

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

- acquisition.py — scholarly discovery, acquisition queue, access checks, browser hand-off, and approved local-file imports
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
- lattice_export.py — read-only export of persisted claim/evidence/source relationships for the research visualizer
- visualize.py / visualizer.html — exploratory sample lattice generation and dual-mode interactive 3D view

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
- Exploratory visualizer similarity links are not evidence links. Research-mode support and contradiction edges are model-assessed relationships, not proof; no human-review state or claim-to-claim contradiction model is persisted yet.
- 3D node and relationship selection is currently pointer-driven. Mode controls, filters, and the relationship legend are keyboard-focusable, but keyboard-only navigation through individual graph records is limited.
- The research visualizer has a 120-node/119-edge browser smoke test, not a representative large-corpus performance benchmark.

Use CRE to explore and organize research, not as an autonomous authority for scientific, clinical, legal, policy, or other high-impact conclusions. Inspect original sources and verify important claims independently.

## License and contributions

The project is provided as-is for research and educational purposes. Contributions, issues, and feature requests are welcome through the GitHub repository: https://github.com/Tubifix77/crystalline-research-engine


## Local research checks

For the Active-Metamaterials experiment on Windows, fetch the research branch and run the repository's one-command check script from the repository root:

~~~powershell
.\scripts\run_research_checks.ps1
~~~

The script runs the complete pytest suite, then performs a **read-only** audit of the experiment database at `%USERPROFILE%\Documents\CRE-Research\Active-Metamaterials\active_metamaterials.sqlite3`. It checks SQLite integrity, foreign keys, original-source SHA-256 values, exact passage offsets, extraction status, passage-length distributions, likely HTML boilerplate, and representative passage samples. It writes `research_corpus_audit.json` beside the database. Add `-ValidateFrontiers` to also re-ingest the two review articles into a separate `frontiers_v6_validation.sqlite3` database using the current HTML extractor, then write `frontiers_v6_validation.json` for passage-quality review. This leaves the existing experiment database untouched.

To audit a different workspace:

~~~powershell
.\scripts\run_research_checks.ps1 -Database "C:\path\to\research.sqlite3"
~~~

To skip pytest when only rechecking the corpus:

~~~powershell
.\scripts\run_research_checks.ps1 -SkipTests
~~~

The audit never changes the database. A report can have `integrity_status: PASS` and `overall_status: REVIEW` when it detects extraction-quality flags such as CAPTCHA text or a high fraction of very short passages. Review those flags and samples before spending time on model extraction. The script does not treat passage length or boilerplate heuristics as proof that a source is good or bad.
