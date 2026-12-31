"""High-level research workflow composed from the source-grounded CRE modules."""
from __future__ import annotations

from dataclasses import asdict
from typing import Optional

from .citation_verification import OllamaCitationSupportVerifier
from .citations import generate_citations_for_claim
from .claim_extraction import OllamaClaimEvidenceExtractor
from .ingestion import ingest_many
from .retrieval import ResearchRetriever
from .source_store import SQLiteSourceStore
from .synthesis import ResearchSynthesisEngine


class ResearchAssistant:
    """Orchestrate ingestion, extraction, citations, verification, retrieval, and synthesis."""

    def __init__(
        self,
        database_path: str,
        *,
        embedder=None,
        claim_client=None,
        verifier_client=None,
        synthesis_client=None,
    ) -> None:
        self.store = SQLiteSourceStore(database_path)
        self.embedder = embedder
        self.claim_client = claim_client
        self.verifier_client = verifier_client
        self.synthesis_client = synthesis_client

    def ingest_sources(
        self,
        sources,
        *,
        metadata=None,
        timeout: float = 15.0,
        max_bytes: int = 20 * 1024 * 1024,
        max_pages: int = 1000,
        ocr: bool = False,
        ocr_language: str = "eng",
    ):
        batch = ingest_many(
            sources,
            metadata=metadata,
            timeout=timeout,
            max_bytes=max_bytes,
            max_pages=max_pages,
            ocr=ocr,
            ocr_language=ocr_language,
        )
        documents = []
        for document in batch.documents:
            self.store.save(document)
            documents.append({
                "document_id": document.document_id,
                "title": document.title,
                "source_uri": document.source_uri,
                "media_type": document.media_type,
                "span_count": len(document.spans),
                "extraction_status": document.extraction_status,
                "warnings": list(document.warnings),
            })
        return {
            "documents": documents,
            "failures": [asdict(failure) for failure in batch.failures],
        }

    def extract_document(
        self,
        document_id: str,
        model: str,
        *,
        model_version: Optional[str] = None,
        max_passage_chars: int = 12000,
        extraction_id: Optional[str] = None,
        request_timeout: float = 180.0,
        progress_callback=None,
    ):
        if self.store.get_document(document_id) is None:
            raise ValueError("unknown source document: %s" % document_id)
        extractor = OllamaClaimEvidenceExtractor(
            model,
            client=self.claim_client,
            model_version=model_version,
            max_passage_chars=max_passage_chars,
            request_timeout=request_timeout,
            progress_callback=progress_callback,
        )
        extraction = extractor.extract_document(
            self.store, document_id, extraction_id=extraction_id
        )
        claims = self.store.list_claims_for_document(document_id)
        citation_summaries = [
            generate_citations_for_claim(self.store, claim["claim_id"])
            for claim in claims
        ]
        return {
            "extraction": asdict(extraction),
            "claims": claims,
            "citation_summaries": [asdict(summary) for summary in citation_summaries],
        }

    def resume_extraction(
        self,
        run_id: str,
        *,
        request_timeout: float = 180.0,
        progress_callback=None,
    ):
        """Resume unfinished passages in an existing extraction run."""
        run = self.store.get_extraction_run(run_id)
        if run is None:
            raise ValueError("unknown extraction run: %s" % run_id)
        configuration = run["configuration"]
        extraction_id = configuration.get("source_extraction_id")
        extraction = self.store.get_extraction(extraction_id) if extraction_id else None
        if extraction is None:
            raise ValueError("extraction run has no valid source extraction")
        document_id = extraction["document_id"]
        extractor = OllamaClaimEvidenceExtractor(
            run["model"],
            client=self.claim_client,
            model_version=run["model_version"],
            temperature=configuration.get("temperature", 0.0),
            max_passage_chars=configuration.get("max_passage_chars", 12000),
            request_timeout=request_timeout,
            progress_callback=progress_callback,
        )
        summary = extractor.extract_document(
            self.store,
            document_id,
            extraction_id=extraction_id,
            resume_run_id=run_id,
        )
        claims = self.store.list_claims_for_document(document_id)
        citation_summaries = [
            generate_citations_for_claim(self.store, claim["claim_id"])
            for claim in claims
        ]
        return {
            "extraction": asdict(summary),
            "claims": claims,
            "citation_summaries": [asdict(item) for item in citation_summaries],
        }

    def verify_document(
        self,
        document_id: str,
        model: str,
        *,
        model_version: Optional[str] = None,
        request_timeout: float = 180.0,
    ):
        claims = self.store.list_claims_for_document(document_id)
        verifier = OllamaCitationSupportVerifier(
            model,
            client=self.verifier_client,
            model_version=model_version,
            request_timeout=request_timeout,
        )
        return [
            asdict(verifier.verify_claim_citations(self.store, claim["claim_id"]))
            for claim in claims
        ]

    def build_index(self):
        return asdict(
            ResearchRetriever(self.store, embedder=self.embedder).build_index()
        )

    def ask(
        self,
        query: str,
        model: str,
        *,
        top_k: int = 10,
        min_score: float = 0.0,
        model_version: Optional[str] = None,
        max_context_chars: int = 60000,
        request_timeout: float = 180.0,
    ):
        retriever = ResearchRetriever(self.store, embedder=self.embedder)
        engine = ResearchSynthesisEngine(
            retriever,
            model,
            client=self.synthesis_client,
            model_version=model_version,
            max_context_chars=max_context_chars,
            request_timeout=request_timeout,
        )
        return engine.synthesize(query, top_k=top_k, min_score=min_score)

    def inspect_evidence(self, evidence_id: str):
        for evidence in self.store.list_all_evidence():
            if evidence["evidence_id"] == evidence_id:
                return {
                    "evidence": evidence,
                    "claims": self.store.list_claims_for_evidence(evidence_id),
                    "citations": self.store.list_citations_for_evidence(evidence_id),
                    "source_locations": self.store.list_sources(evidence["document_id"]),
                }
        return None

    def inspect_synthesis(self, synthesis_id: str):
        return self.store.get_research_synthesis(synthesis_id)

    def list_syntheses(self, limit: int = 20):
        return self.store.list_research_syntheses(limit=limit)

    def run_workflow(
        self,
        sources,
        query: str,
        *,
        extraction_model: str,
        synthesis_model: str,
        verification_model: Optional[str] = None,
        extraction_model_version: Optional[str] = None,
        verification_model_version: Optional[str] = None,
        synthesis_model_version: Optional[str] = None,
        top_k: int = 10,
        min_score: float = 0.0,
        ocr: bool = False,
        timeout: float = 15.0,
        max_bytes: int = 20 * 1024 * 1024,
        max_pages: int = 1000,
        ocr_language: str = "eng",
        model_timeout: float = 180.0,
        progress_callback=None,
    ):
        ingestion = self.ingest_sources(
            sources, ocr=ocr, timeout=timeout, max_bytes=max_bytes,
            max_pages=max_pages, ocr_language=ocr_language,
        )
        if not ingestion["documents"]:
            return {
                "status": "insufficient_evidence",
                "ingestion": ingestion,
                "message": "No sources could be ingested; no synthesis was attempted.",
            }

        extractions = []
        verifications = []
        for document in ingestion["documents"]:
            document_id = document["document_id"]
            try:
                extraction = self.extract_document(
                    document_id, extraction_model,
                    model_version=extraction_model_version,
                    request_timeout=model_timeout,
                    progress_callback=progress_callback,
                )
            except Exception as error:
                extractions.append({
                    "document_id": document_id,
                    "error": "%s: %s" % (type(error).__name__, error),
                })
                continue
            extraction_failures = extraction["extraction"].get("failures", [])
            if any("timeout" in failure.lower() for failure in extraction_failures):
                extractions.append({
                    "document_id": document_id,
                    "error": "Ollama request timed out; workflow stopped before processing further documents.",
                    "result": extraction,
                })
                break
            extractions.append({
                "document_id": document_id,
                "result": extraction,
            })
            if verification_model:
                try:
                    verification_results = self.verify_document(
                        document_id, verification_model,
                        model_version=verification_model_version,
                        request_timeout=model_timeout,
                    )
                    verifications.append({
                        "document_id": document_id,
                        "results": verification_results,
                    })
                except Exception as error:
                    verifications.append({
                        "document_id": document_id,
                        "error": "%s: %s" % (type(error).__name__, error),
                    })

        index = self.build_index()
        if index["evidence_indexed"] == 0:
            return {
                "status": "insufficient_evidence",
                "ingestion": ingestion,
                "extractions": extractions,
                "verifications": verifications,
                "index": index,
                "message": "No claim-linked evidence was extracted; no synthesis was attempted.",
            }

        synthesis = self.ask(
            query, synthesis_model, top_k=top_k, min_score=min_score,
            model_version=synthesis_model_version,
            request_timeout=model_timeout,
        )
        return {
            "status": synthesis["status"],
            "ingestion": ingestion,
            "extractions": extractions,
            "verifications": verifications,
            "index": index,
            "synthesis": synthesis,
        }
