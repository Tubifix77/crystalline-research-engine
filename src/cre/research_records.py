"""Typed, provenance-preserving records for claims, evidence, and research methods."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
from typing import Dict, Optional
import unicodedata
import re
from uuid import uuid4


CLAIM_TYPES = {
    "empirical", "causal", "methodological", "interpretive",
    "theoretical", "recommendation", "unknown",
}
EVIDENCE_TYPES = {
    "result", "observation", "method", "limitation", "background", "other",
}
EVIDENCE_STANCES = {"supports", "contradicts", "qualifies", "context"}
METHOD_TYPES = {
    "experimental", "observational", "computational",
    "qualitative", "meta_analysis", "mixed", "other",
}
METHOD_RELATION_TYPES = {"uses", "evaluated_by", "derived_from", "compares", "other"}
RUN_STATUSES = {"pending", "running", "completed", "failed", "cancelled"}


def normalize_research_text(value: str) -> str:
    """Normalize whitespace and Unicode for comparison, without altering display text."""
    if not isinstance(value, str):
        raise TypeError("research text must be a string")
    return " ".join(unicodedata.normalize("NFKC", value).split()).casefold()


def _stable_id(kind: str, *parts: str) -> str:
    payload = "\0".join((kind,) + tuple(parts))
    return sha256(payload.encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class ExtractionRun:
    """A reproducible attempt to derive structured records from source passages."""

    run_id: str
    task_type: str
    method: str
    status: str
    started_at: str
    provider: Optional[str] = None
    model: Optional[str] = None
    model_version: Optional[str] = None
    prompt_version: Optional[str] = None
    configuration: Dict[str, object] = field(default_factory=dict)
    completed_at: Optional[str] = None
    error: Optional[str] = None

    @classmethod
    def create(
        cls,
        task_type: str,
        method: str,
        *,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        model_version: Optional[str] = None,
        prompt_version: Optional[str] = None,
        configuration: Optional[Dict[str, object]] = None,
        status: str = "running",
    ) -> "ExtractionRun":
        return cls(
            run_id=uuid4().hex,
            task_type=task_type,
            method=method,
            status=status,
            started_at=_now(),
            provider=provider,
            model=model,
            model_version=model_version,
            prompt_version=prompt_version,
            configuration=dict(configuration or {}),
        )

    def __post_init__(self):
        if not self.run_id or not self.task_type or not self.method:
            raise ValueError("run_id, task_type, and method are required")
        if self.status not in RUN_STATUSES:
            raise ValueError("unsupported extraction run status: %s" % self.status)


@dataclass(frozen=True)
class ClaimRecord:
    """A source-scoped atomic proposition extracted from an origin passage."""

    claim_id: str
    text: str
    normalized_text: str
    origin_span_id: str
    extraction_run_id: str
    claim_type: str = "unknown"
    attributes: Dict[str, object] = field(default_factory=dict)

    @classmethod
    def from_text(
        cls,
        text: str,
        origin_span_id: str,
        extraction_run_id: str,
        *,
        claim_type: str = "unknown",
        attributes: Optional[Dict[str, object]] = None,
    ) -> "ClaimRecord":
        normalized = normalize_research_text(text)
        claim_id = _stable_id(
            "claim", extraction_run_id, origin_span_id, normalized
        )
        return cls(
            claim_id=claim_id,
            text=" ".join(text.split()),
            normalized_text=normalized,
            origin_span_id=origin_span_id,
            extraction_run_id=extraction_run_id,
            claim_type=claim_type,
            attributes=dict(attributes or {}),
        )

    def __post_init__(self):
        if not self.text.strip() or not self.normalized_text:
            raise ValueError("claim text must be non-empty")
        if not self.origin_span_id or not self.extraction_run_id:
            raise ValueError("claim origin span and extraction run are required")
        if self.claim_type not in CLAIM_TYPES:
            raise ValueError("unsupported claim type: %s" % self.claim_type)
        if self.normalized_text != normalize_research_text(self.text):
            raise ValueError("normalized_text does not match claim text")


@dataclass(frozen=True)
class EvidenceRecord:
    """An exact quote or excerpt anchored to a source passage."""

    evidence_id: str
    span_id: str
    extraction_run_id: str
    quote_text: str
    char_start: int
    char_end: int
    evidence_type: str = "other"
    attributes: Dict[str, object] = field(default_factory=dict)

    @classmethod
    def from_span(
        cls,
        span,
        extraction_run_id: str,
        *,
        quote_text: Optional[str] = None,
        char_start: Optional[int] = None,
        char_end: Optional[int] = None,
        evidence_type: str = "other",
        attributes: Optional[Dict[str, object]] = None,
    ) -> "EvidenceRecord":
        if quote_text is None:
            if char_start is not None or char_end is not None:
                raise ValueError("quote_text is required when excerpt offsets are supplied")
            quote = span.text
            start = span.char_start
            end = span.char_end
        else:
            quote = quote_text
            if (char_start is None) != (char_end is None):
                raise ValueError("both excerpt offsets must be supplied together")
            if char_start is None:
                matches = list(re.finditer(re.escape(quote), span.text))
                if len(matches) != 1:
                    raise ValueError(
                        "quote must occur exactly once in the passage or explicit offsets must be supplied"
                    )
                start = span.char_start + matches[0].start()
                end = start + len(quote)
            else:
                start = char_start
                end = char_end
        evidence_id = _stable_id(
            "evidence", extraction_run_id, span.span_id,
            str(start), str(end), sha256(quote.encode("utf-8")).hexdigest(),
        )
        return cls(
            evidence_id=evidence_id,
            span_id=span.span_id,
            extraction_run_id=extraction_run_id,
            quote_text=quote,
            char_start=start,
            char_end=end,
            evidence_type=evidence_type,
            attributes=dict(attributes or {}),
        )

    def __post_init__(self):
        if not isinstance(self.quote_text, str) or not self.quote_text:
            raise ValueError("evidence quote must be non-empty")
        if not self.span_id or not self.extraction_run_id:
            raise ValueError("evidence source span and extraction run are required")
        if type(self.char_start) is not int or type(self.char_end) is not int:
            raise ValueError("evidence offsets must be integers")
        if self.char_start < 0 or self.char_end <= self.char_start:
            raise ValueError("evidence offsets must be a non-empty range")
        if self.char_end - self.char_start != len(self.quote_text):
            raise ValueError("evidence offsets must match quote length")
        if self.evidence_type not in EVIDENCE_TYPES:
            raise ValueError("unsupported evidence type: %s" % self.evidence_type)


@dataclass(frozen=True)
class ClaimEvidenceLink:
    """A typed relationship between a claim and an exact evidence excerpt."""

    relation_id: str
    claim_id: str
    evidence_id: str
    extraction_run_id: str
    stance: str
    confidence: Optional[float] = None
    rationale: Optional[str] = None

    @classmethod
    def create(
        cls,
        claim_id: str,
        evidence_id: str,
        extraction_run_id: str,
        *,
        stance: str,
        confidence: Optional[float] = None,
        rationale: Optional[str] = None,
    ) -> "ClaimEvidenceLink":
        relation_id = _stable_id(
            "claim-evidence", extraction_run_id, claim_id, evidence_id, stance
        )
        return cls(
            relation_id=relation_id,
            claim_id=claim_id,
            evidence_id=evidence_id,
            extraction_run_id=extraction_run_id,
            stance=stance,
            confidence=confidence,
            rationale=rationale,
        )

    def __post_init__(self):
        if self.stance not in EVIDENCE_STANCES:
            raise ValueError("unsupported evidence stance: %s" % self.stance)
        if self.confidence is not None and not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1")


@dataclass(frozen=True)
class ResearchMethod:
    """A study method described in a source, distinct from an extraction method."""

    method_id: str
    name: str
    normalized_name: str
    method_type: str
    origin_span_id: str
    extraction_run_id: str
    description: Optional[str] = None
    attributes: Dict[str, object] = field(default_factory=dict)

    @classmethod
    def from_text(
        cls,
        name: str,
        origin_span_id: str,
        extraction_run_id: str,
        *,
        method_type: str = "other",
        description: Optional[str] = None,
        attributes: Optional[Dict[str, object]] = None,
    ) -> "ResearchMethod":
        normalized = normalize_research_text(name)
        method_id = _stable_id(
            "research-method", extraction_run_id, origin_span_id,
            normalized, method_type,
        )
        return cls(
            method_id=method_id,
            name=" ".join(name.split()),
            normalized_name=normalized,
            method_type=method_type,
            origin_span_id=origin_span_id,
            extraction_run_id=extraction_run_id,
            description=description,
            attributes=dict(attributes or {}),
        )

    def __post_init__(self):
        if not self.name.strip() or not self.normalized_name:
            raise ValueError("method name must be non-empty")
        if not self.origin_span_id or not self.extraction_run_id:
            raise ValueError("method origin span and extraction run are required")
        if self.method_type not in METHOD_TYPES:
            raise ValueError("unsupported research method type: %s" % self.method_type)
        if self.normalized_name != normalize_research_text(self.name):
            raise ValueError("normalized_name does not match method name")


@dataclass(frozen=True)
class ClaimMethodLink:
    """Links a claim to a research method with an explicit relationship type."""

    relation_id: str
    claim_id: str
    method_id: str
    extraction_run_id: str
    relation_type: str

    @classmethod
    def create(
        cls,
        claim_id: str,
        method_id: str,
        extraction_run_id: str,
        *,
        relation_type: str = "uses",
    ) -> "ClaimMethodLink":
        relation_id = _stable_id(
            "claim-method", extraction_run_id, claim_id, method_id, relation_type
        )
        return cls(
            relation_id=relation_id,
            claim_id=claim_id,
            method_id=method_id,
            extraction_run_id=extraction_run_id,
            relation_type=relation_type,
        )

    def __post_init__(self):
        if self.relation_type not in METHOD_RELATION_TYPES:
            raise ValueError("unsupported claim-method relation: %s" % self.relation_type)
