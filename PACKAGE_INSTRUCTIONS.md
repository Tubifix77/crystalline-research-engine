# Local setup and package instructions

This document describes the current repository. It replaces the original first-upload instructions, which assumed the repository had not yet been created. The project is already maintained in GitHub; do not reinitialize Git or upload a ZIP over the repository.

## Prerequisites

- Python 3.8 or newer.
- Git for cloning and synchronizing the repository.
- Ollama for the default claim extraction, citation verification, and synthesis clients.
- A semantic embedding backend: Ollama embeddings or Sentence Transformers.
- Optional system Tesseract for scanned-PDF OCR.
- Node.js is not required for normal Python use. The browser visualizer loads Three.js from a CDN.

## Clone and install

~~~powershell
git clone https://github.com/Tubifix77/crystalline-research-engine.git
cd crystalline-research-engine
py -m pip install -e ".[dev,ollama]"
py -m playwright install chromium
~~~

For a non-editable install, use py -m pip install . instead of the editable command. Optional extras are documented in README.md:

- ollama — Ollama Python client for chat and embedding operations.
- sentence-transformers — alternative local semantic embedding backend.
- ocr — Python OCR integration dependencies; system Tesseract must also be installed.
- dev — pytest and Playwright development/test dependencies.

Install and start Ollama separately, then pull a chat model and the embedding model you intend to use. For example:

~~~powershell
ollama pull llama3.1
ollama pull nomic-embed-text
~~~

The project does not bundle model weights or start the Ollama service.

## Run the research assistant

The installed command is cre-research. A typical local workflow is:

~~~powershell
cre-research --db research.sqlite3 ingest papers\study.pdf
cre-research --db research.sqlite3 extract DOCUMENT_ID --model llama3.1
cre-research --db research.sqlite3 verify DOCUMENT_ID --model llama3.1
cre-research --db research.sqlite3 index
cre-research --db research.sqlite3 ask "What does the evidence show?" --model llama3.1
~~~

Use the document_id returned by ingestion in the next command. Citation verification is a model assessment, not proof of truth. For the one-command workflow and all available options, see README.md.

## Run the visualizer

~~~powershell
py visualize.py --output lattice_state.json
py -m http.server 8000
~~~

Open http://localhost:8000/visualizer.html. Keep the server running while using the page. Three.js is loaded from jsDelivr, so the browser needs internet access.

## Tests

~~~powershell
py -m pip install -e ".[dev]"
py -m playwright install chromium
py -m pytest -q
py test_visualizer.py
~~~

The Playwright browser test is part of the maintained automated suite. The retired HTML test pages are not test runners.

## Workspace safety

The SQLite database stores original source bytes and research records. Keep it out of public repositories unless the contents are intentionally public. Protect backups to the same standard as the live database.

~~~powershell
cre-research --db research.sqlite3 check
cre-research --db research.sqlite3 backup --output backups\research.sqlite3
~~~

Do not delete or overwrite local untracked research files during Git housekeeping. Before syncing, inspect git status. If tracked local work exists, preserve it and resolve the situation deliberately rather than using destructive reset, clean, or stash commands.

## Project status

CRE is an experimental research prototype, not a production-ready research system. Its model-generated claims and citation assessments require human review. The synthetic evaluation dataset is a smoke test, not an expert-reviewed benchmark. See README.md and RESEARCH_ENGINE_COMPLETION_PLAN.md for capabilities, limitations, and outstanding work.
