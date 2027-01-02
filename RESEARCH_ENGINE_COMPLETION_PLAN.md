# Research Engine Completion Plan

**Purpose:** A temporary, working checklist for turning the current prototype into a dependable, evidence-grounded research assistant. Work through the five steps in order, one step at a time. Update this document as each step is completed. **Delete this document when all five steps are complete.**

## 1. Research document ingestion
- [x] Ingest papers and other research sources (supported local documents and public URLs).
  - [x] Local PDF, HTML, Markdown, and plain-text ingestion API.
  - [x] Safe HTTP/HTTPS URL ingestion with redirect, timeout, and response-size controls.
  - [x] Batch ingestion and repeatable source import; mixed local/URL batches report per-source failures without aborting.
- [x] Extract usable text, metadata, sections, references, and stable source locations (page/section/paragraph).
  - [x] Stable content-hash document IDs and stable passage IDs.
  - [x] Exact extracted-text offsets, PDF page numbers, and Markdown heading paths.
  - [x] Original bytes stored separately from versioned extraction outputs and passages.
  - [x] Source-location metadata retained separately, with a v1-to-v2 SQLite schema migration.
  - [x] Extract bibliographic fields and reference entries from HTML/PDF metadata and source text; document-derived references retain passage/page/offset links. This is heuristic metadata, not citation verification.
  - [x] Optional OCR pathway for scanned/image-only PDFs, with per-page extraction status, OCR language/method provenance, and explicit no-text warnings.
- [x] Handle malformed, scanned, duplicate, and unsupported documents explicitly rather than silently losing content.
  - [x] Explicit unsupported-format errors, extraction warnings, content-based duplicate handling, and corrupt-PDF errors.
  - [x] Default 20 MiB source and 1,000-page PDF limits; malformed text decoding is retained with a warning.
  - [x] Scanned pages can be OCRed explicitly; unrecognized pages remain marked partial rather than silently treated as readable.

## 2. Claims and evidence representation
- [x] Extract atomic claims and supporting or opposing evidence.
  - [x] Define typed claim, evidence excerpt, research-method, relationship, and extraction-run records with deterministic IDs within each run.
  - [x] Add model-backed extraction from source passages with exact quoted evidence and explicit support/contradiction/qualification labels; retain raw model output and per-passage failures.
- [x] Store sources, claims, evidence passages, methods, and relationships as distinct, linked records.
  - [x] Add SQLite v3 tables, foreign keys, typed relationship constraints, and v1/v2 migrations.
- [x] Preserve exact passage locations so every claim can be traced back to its source.
  - [x] Claims and methods link to origin passage IDs; evidence excerpts are validated against exact source-text offsets and passage IDs.

## 3. Source and citation verification
- [x] Generate citations from stored source passages, never invented references.
  - [x] Generate basic author/year references and in-text locators from stored bibliographic metadata, source locations, and passage coordinates; missing metadata is reported, not invented.
- [x] Verify that cited sources exist and that cited passages actually support the associated claims.
  - [x] Check preserved source-byte hashes and exact historical extraction/quote offsets; keep this integrity status separate from support verification.
  - [x] Add model-backed assessment of whether each cited passage supports, contradicts, qualifies, or fails to establish its claim; recheck source integrity immediately before verification.
- [x] Expose missing, weak, indirect, or conflicting evidence and retain provenance throughout the pipeline.
  - [x] Claims without linked evidence produce no citation and an explicit warning; generated citations remain unverified until support assessment.
  - [x] Aggregate verifier verdicts, confidence, rationale, and conflicting evidence for each claim; preserve model/prompt/raw-response audit records.

## 4. Research analysis and synthesis
- [x] Retrieve relevant evidence across the corpus and answer questions using that evidence.
  - [x] Build a provenance-aware semantic evidence index with exact passage context, linked claims/citations, embedding-model provenance, and stale-index protection.
  - [x] Build evidence-grounded question answering and synthesis over retrieved passages; validate answer references and persist the retrieved evidence snapshot.
- [x] Identify agreements, contradictions, research gaps, dependencies, and competing explanations through structured, evidence-linked findings.
- [x] Produce balanced synthesis with uncertainty and limitations clearly stated; similarity scores remain retrieval signals, never verified evidence relationships.

## 5. Research assistant experience and readiness
- [x] Provide a usable workflow to ingest sources, ask questions, inspect citations, and explore evidence relationships.
  - [x] Add a high-level ResearchAssistant API and cre-research CLI for ingestion, extraction, citation generation, optional verification, indexing, synthesis, and result inspection.
  - [x] Persist synthesis outputs and validate their evidence aliases and finding-to-claim/evidence links.
  - [x] Document staged and one-command workflows, configuration, local operation, and prototype limitations.
- [ ] Build evaluation datasets and measure retrieval quality, citation correctness, and answer faithfulness.
  - [x] Add a synthetic retrieval smoke dataset, deterministic corpus seeder, dataset validation, and precision@k, recall@k, MRR, and hit-rate metrics.
  - [x] Add source-integrity, citation-support coverage, synthesis-reference, and finding-to-evidence traceability metrics.
  - [ ] Build a representative human-annotated gold set and independently assess answer correctness, completeness, and faithfulness; current support-rate metrics are only proxies.
  - [x] Define a human annotation protocol, evidence/relevance labels, answer-quality rubric, provenance requirements, double-annotation/adjudication workflow, and split/reporting rules.
  - [x] Add a structured gold-set template, frozen-dataset validation, read-only workspace checks for source bytes/extracted text/extraction method/version/source manifest/passage IDs/exact quote offsets, gold retrieval/citation passage metrics, and a CLI summary for human answer and per-claim citation assessments; draft/template data is explicitly rejected.
  - [ ] Populate and freeze a representative real-source gold set, independently annotate and adjudicate it, and report held-out retrieval/citation/answer-quality results with agreement and failure analysis.
- [ ] Harden security, reliability, error handling, reproducibility, and performance; document remaining limitations.
  - [x] Treat source passages as untrusted data in model prompts.
  - [x] Revalidate redirects, resolve and validate public DNS answers at connection time, pin the socket destination, preserve original-host TLS verification, disable environment proxies, and enforce URL response/time limits.
  - [x] Add SQLite WAL, busy timeout, consistent backup, integrity/foreign-key checks, and concurrent-write tests.
  - [ ] Complete deployment-level egress isolation, authentication/authorization, managed secrets, observability, monitored backup/restore drills, and representative load/concurrency testing.
  - [x] Draft a preliminary deployment threat model documenting assets, trust boundaries, current controls, residual risks, and required deployment safeguards; it is explicitly not an independent assessment.
  - [ ] Complete independent threat modelling and SSRF/network-boundary review, including network-level egress tests and documented findings/remediation.

## Completion rule

A step is complete only when its functionality is implemented, covered by appropriate automated tests, and its acceptance criteria are demonstrated. Run the full CI suite for each merged increment. Do not call the project production-ready until the evaluation and readiness work in Step 5 supports that claim.

**After all five steps are checked and verified:** delete this temporary plan document.
