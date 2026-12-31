"""Deterministic citations generated only from stored source and passage records."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import re
import math
from typing import Dict, List, Optional, Tuple
from uuid import uuid4


INTEGRITY_STATUSES = {
    "stored_source_match", "source_missing", "source_location_missing",
    "source_hash_mismatch", "passage_missing", "quote_mismatch",
}


def _citation_id(claim_id: str, evidence_id: str, location_id: str, style: str) -> str:
    payload = "\0".join(("citation", claim_id, evidence_id, location_id, style))
    return sha256(payload.encode("utf-8")).hexdigest()


def _year(bibliographic: Dict[str, object]) -> str:
    value = str(
        bibliographic.get("publication_date")
        or bibliographic.get("publication_year")
        or ""
    )
    match = re.search(r"\b(?:19|20)\d{2}\b", value)
    return match.group(0) if match else "n.d."


def _doi_url(value: object) -> Optional[str]:
    if not value:
        return None
    doi = str(value).strip()
    doi = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", doi, flags=re.IGNORECASE)
    if doi.lower().startswith("doi:"):
        doi = doi[4:]
    return "https://doi.org/" + doi if doi else None


def _format_authors(authors: List[str]) -> str:
    cleaned = [str(author).strip() for author in authors if str(author).strip()]
    if not cleaned:
        return ""
    if len(cleaned) == 1:
        return cleaned[0]
    if len(cleaned) == 2:
        return cleaned[0] + " & " + cleaned[1]
    return ", ".join(cleaned[:-1]) + ", & " + cleaned[-1]


def _format_reference(
    bibliographic: Dict[str, object],
    fallback_title: str,
    source_uri: str,
    source_label: Optional[str] = None,
) -> Tuple[str, str, List[str]]:
    title = str(bibliographic.get("title") or fallback_title or "Untitled source").strip()
    authors_value = bibliographic.get("authors") or []
    authors = [
        str(value).strip() for value in authors_value
        if str(value).strip()
    ] if isinstance(authors_value, list) else []
    author_text = _format_authors(authors)
    year = _year(bibliographic)
    venue = str(bibliographic.get("venue") or "").strip()
    doi = _doi_url(bibliographic.get("doi"))
    url = source_uri if source_uri.lower().startswith(("http://", "https://")) else None
    warnings = []

    if author_text:
        parts = ["%s (%s). *%s*." % (author_text, year, title)]
        if len(authors) == 1:
            author_short = authors[0]
        elif len(authors) == 2:
            author_short = authors[0] + " & " + authors[1]
        else:
            author_short = authors[0] + " et al."
        if venue:
            parts.append("*%s*." % venue)
    else:
        parts = ["*%s* (%s)." % (title, year)]
        author_short = title
        warnings.append("No author metadata; the source title is used in the author position.")
        if venue:
            parts.append("*%s*." % venue)

    if doi:
        parts.append(doi)
    elif url:
        parts.append(url)
    elif source_label:
        parts.append("[Local source: %s]" % source_label)
    if year == "n.d.":
        warnings.append("No publication year was found in the stored metadata.")
    if not bibliographic.get("title"):
        warnings.append("No bibliographic title was found; the extraction title is used.")
    if not authors:
        warnings.append("No author list was found in the stored metadata.")
    return " ".join(parts), author_short, warnings


@dataclass(frozen=True)
class CitationRecord:
    citation_id: str
    claim_id: str
    evidence_id: str
    source_location_id: str
    style: str
    reference_entry: str
    in_text_citation: str
    source_uri: str
    content_sha256: str
    integrity_status: str
    verification_status: str
    quote_text: str
    locator: Dict[str, object]
    generated_at: str

    @classmethod
    def create(
        cls,
        *,
        claim_id: str,
        evidence_id: str,
        source_location_id: str,
        style: str,
        reference_entry: str,
        in_text_citation: str,
        source_uri: str,
        content_sha256: str,
        integrity_status: str,
        quote_text: str,
        locator: Dict[str, object],
    ) -> "CitationRecord":
        if integrity_status not in INTEGRITY_STATUSES:
            raise ValueError("unsupported citation integrity status")
        return cls(
            citation_id=_citation_id(claim_id, evidence_id, source_location_id, style),
            claim_id=claim_id,
            evidence_id=evidence_id,
            source_location_id=source_location_id,
            style=style,
            reference_entry=reference_entry,
            in_text_citation=in_text_citation,
            source_uri=source_uri,
            content_sha256=content_sha256,
            integrity_status=integrity_status,
            verification_status="unverified",
            quote_text=quote_text,
            locator=dict(locator),
            generated_at=datetime.now(timezone.utc).isoformat(),
        )


@dataclass(frozen=True)
class CitationGenerationSummary:
    claim_id: str
    citations_created: int
    citations_integrity_passed: int
    citations_with_integrity_errors: int
    warnings: Tuple[str, ...]
    citation_ids: Tuple[str, ...]


def _locator_text(locator: Dict[str, object]) -> str:
    page = locator.get("page_number")
    if page is not None:
        return ", p. %s" % page
    sections = locator.get("section_path") or []
    if sections:
        return ", sec. %s" % " > ".join(str(value) for value in sections)
    paragraph = locator.get("paragraph_number")
    if paragraph is not None:
        return ", para. %s" % paragraph
    return ""


def generate_citations_for_claim(store, claim_id: str, *, style: str = "apa7") -> CitationGenerationSummary:
    """Create citations from stored claims, evidence, documents, and source locations.

    A passing status means stored source bytes and the exact passage/quote match.
    It does not mean that the remote URL is currently live or that the passage
    logically supports the claim; those checks are separate.
    """
    if style != "apa7":
        raise ValueError("unsupported citation style: %s" % style)
    claim = store.get_claim(claim_id)
    if claim is None:
        raise ValueError("unknown claim: %s" % claim_id)

    evidence_rows = store.list_evidence_for_claim(claim_id)
    warnings: List[str] = []
    citation_ids: List[str] = []
    verified = integrity_errors = 0

    if not evidence_rows:
        warnings.append("Claim has no linked evidence passages; no citation was generated.")

    for evidence in evidence_rows:
        document_id = evidence["document_id"]
        document = store.get_document(document_id)
        extraction = store.get_extraction(evidence["extraction_id"])
        passage = store.get_passage(evidence["span_id"])
        sources = store.list_sources(document_id)

        if not sources:
            warnings.append(
                "No stored source location exists for evidence %s." % evidence["evidence_id"]
            )
            continue
        if document is None:
            warnings.append("Source document %s is missing." % document_id)
            integrity_errors += len(sources)
            continue

        actual_hash = sha256(document["original_content"]).hexdigest()
        hash_matches = actual_hash == document["content_sha256"]
        passage_exists = (
            extraction is not None
            and passage is not None
            and passage["extraction_id"] == evidence["extraction_id"]
        )
        quote_matches = False
        if passage_exists:
            text = extraction["extracted_text"]
            start, end = evidence["char_start"], evidence["char_end"]
            quote_matches = (
                0 <= start < end <= len(text)
                and text[start:end] == evidence["quote_text"]
                and start >= passage["char_start"]
                and end <= passage["char_end"]
            )

        if not hash_matches:
            integrity_status = "source_hash_mismatch"
        elif not passage_exists:
            integrity_status = "passage_missing"
        elif not quote_matches:
            integrity_status = "quote_mismatch"
        else:
            integrity_status = "stored_source_match"

        extraction_metadata = extraction["metadata"] if extraction else {}
        bibliographic = extraction_metadata.get("bibliographic", {})
        fallback_title = extraction.get("title") if extraction else document.get("title", "")
        for source in sources:
            source_metadata = source.get("metadata") or {}
            citation_uri = (
                source_metadata.get("final_url")
                or source_metadata.get("requested_url")
                or source["source_uri"]
            )
            reference_entry, author_text, format_warnings = _format_reference(
                bibliographic, fallback_title, citation_uri,
                source_label=source_metadata.get("filename"),
            )
            warnings.extend(format_warnings)
            locator = {
                "span_id": evidence["span_id"],
                "extraction_id": evidence["extraction_id"],
                "page_number": evidence.get("page_number"),
                "section_path": evidence.get("section_path") or [],
                "char_start": evidence["char_start"],
                "char_end": evidence["char_end"],
                "paragraph_number": passage.get("paragraph_number") if passage else None,
            }
            in_text = "(%s, %s%s)" % (
                author_text, _year(bibliographic), _locator_text(locator)
            )
            citation = CitationRecord.create(
                claim_id=claim_id,
                evidence_id=evidence["evidence_id"],
                source_location_id=source["source_location_id"],
                style=style,
                reference_entry=reference_entry,
                in_text_citation=in_text,
                source_uri=citation_uri,
                content_sha256=document["content_sha256"],
                integrity_status=integrity_status,
                quote_text=evidence["quote_text"],
                locator=locator,
            )
            store.save_citation(citation)
            citation_ids.append(citation.citation_id)
            if integrity_status == "stored_source_match":
                verified += 1
            else:
                integrity_errors += 1
                warnings.append(
                    "Citation %s failed source-integrity check: %s"
                    % (citation.citation_id, integrity_status)
                )

    return CitationGenerationSummary(
        claim_id=claim_id,
        citations_created=len(citation_ids),
        citations_integrity_passed=verified,
        citations_with_integrity_errors=integrity_errors,
        warnings=tuple(warnings),
        citation_ids=tuple(citation_ids),
    )


VERIFICATION_VERDICTS = {
    "supports", "contradicts", "qualifies", "insufficient", "unrelated",
}


@dataclass(frozen=True)
class CitationVerificationRecord:
    verification_id: str
    citation_id: str
    run_id: str
    method: str
    provider: str
    model: str
    model_version: Optional[str]
    prompt_version: str
    status: str
    verdict: Optional[str]
    confidence: Optional[float]
    rationale: Optional[str]
    raw_response: Optional[str]
    error: Optional[str]
    checked_at: str

    @classmethod
    def create(
        cls,
        *,
        citation_id: str,
        run_id: str,
        method: str,
        provider: str,
        model: str,
        model_version: Optional[str],
        prompt_version: str,
        status: str,
        verdict: Optional[str] = None,
        confidence: Optional[float] = None,
        rationale: Optional[str] = None,
        raw_response: Optional[str] = None,
        error: Optional[str] = None,
    ) -> "CitationVerificationRecord":
        if status not in {"completed", "failed", "skipped"}:
            raise ValueError("unsupported citation verification status")
        if status == "completed":
            if verdict not in VERIFICATION_VERDICTS:
                raise ValueError("unsupported citation support verdict")
            if (
                isinstance(confidence, bool)
                or not isinstance(confidence, (int, float))
                or not math.isfinite(confidence)
                or not 0.0 <= confidence <= 1.0
            ):
                raise ValueError("completed verification requires confidence between 0 and 1")
            if not isinstance(rationale, str) or not rationale.strip():
                raise ValueError("completed verification requires a rationale")
        elif verdict is not None or confidence is not None:
            raise ValueError("failed or skipped verification cannot have a verdict")
        return cls(
            verification_id=uuid4().hex,
            citation_id=citation_id,
            run_id=run_id,
            method=method,
            provider=provider,
            model=model,
            model_version=model_version,
            prompt_version=prompt_version,
            status=status,
            verdict=verdict,
            confidence=confidence,
            rationale=rationale,
            raw_response=raw_response,
            error=error,
            checked_at=datetime.now(timezone.utc).isoformat(),
        )
