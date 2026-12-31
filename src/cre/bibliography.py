"""Conservative bibliographic metadata extraction with explicit source locations."""
from __future__ import annotations

import re
from typing import TYPE_CHECKING, Dict, Iterable, List, Optional, Sequence

if TYPE_CHECKING:
    from .ingestion import TextSpan


_DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Z0-9]+", re.IGNORECASE)
_REFERENCE_HEADING_RE = re.compile(
    r"(?im)^\s*#{0,6}\s*(?:\d+(?:\.\d+)*[.)]?\s+)?"
    r"(?:references|bibliography|works cited)\s*#*\s*$"
)

def _first(meta: Dict[str, List[str]], *keys: str) -> Optional[str]:
    for key in keys:
        values = meta.get(key.lower(), [])
        for value in values:
            if value and value.strip():
                return value.strip()
    return None


def _split_authors(values: Iterable[str]) -> List[str]:
    authors: List[str] = []
    for value in values:
        for author in re.split(r"\s*;\s*|\s+and\s+", value, flags=re.IGNORECASE):
            cleaned = author.strip(" ,;")
            if cleaned and cleaned not in authors:
                authors.append(cleaned)
    return authors


def _span_for_offset(spans: Sequence[TextSpan], offset: int) -> Optional[TextSpan]:
    for span in spans:
        if span.char_start <= offset < span.char_end:
            return span
    return None


def _reference_entries(
    text: str,
    spans: Sequence[TextSpan],
    html_references: Sequence[str],
) -> List[Dict[str, object]]:
    entries: List[Dict[str, object]] = []
    seen = set()

    for value in html_references:
        cleaned = " ".join(value.split())
        key = cleaned.casefold()
        if cleaned and key not in seen:
            entries.append({"text": cleaned, "source": "html_metadata"})
            seen.add(key)

    reference_spans = [
        span for span in spans
        if span.section_path and span.section_path[-1].casefold()
        in {"references", "bibliography", "works cited"}
    ]

    if reference_spans:
        for span in reference_spans:
            body = span.text
            # Split a paragraph containing several numbered references while
            # retaining offsets into the original extracted text.
            markers = list(re.finditer(r"(?m)(?=^\s*(?:\[\d+\]|\d+[.)])\s+)", body))
            if len(markers) > 1:
                ranges = [
                    (markers[i].start(), markers[i + 1].start() if i + 1 < len(markers) else len(body))
                    for i in range(len(markers))
                ]
            else:
                ranges = [(0, len(body))]
            for start, end in ranges:
                raw_entry = body[start:end]
                entry = raw_entry.strip()
                if not entry:
                    continue
                leading = len(raw_entry) - len(raw_entry.lstrip())
                absolute_start = span.char_start + start + leading
                absolute_end = absolute_start + len(entry)
                key = entry.casefold()
                if key in seen:
                    continue
                entries.append({
                    "text": entry,
                    "source": "document_reference_section",
                    "char_start": absolute_start,
                    "char_end": absolute_end,
                    "span_id": span.span_id,
                    "page_number": span.page_number,
                })
                seen.add(key)
    else:
        heading = _REFERENCE_HEADING_RE.search(text)
        if heading:
            body_start = heading.end()
            body = text[body_start:]
            for match in re.finditer(r"\S(?:.*?\S)?(?=\n\s*\n|\Z)", body, re.DOTALL):
                entry = match.group(0).strip()
                if not entry:
                    continue
                absolute_start = body_start + match.start()
                span = _span_for_offset(spans, absolute_start)
                key = entry.casefold()
                if key in seen:
                    continue
                entries.append({
                    "text": entry,
                    "source": "document_reference_section",
                    "char_start": absolute_start,
                    "char_end": absolute_start + len(entry),
                    "span_id": span.span_id if span else None,
                    "page_number": span.page_number if span else None,
                })
                seen.add(key)

    return entries


def extract_bibliographic_metadata(
    text: str,
    *,
    html_meta: Optional[Dict[str, List[str]]] = None,
    pdf_info: Optional[Dict[str, str]] = None,
    spans: Sequence[TextSpan] = (),
    html_title: Optional[str] = None,
) -> Dict[str, object]:
    """Extract available bibliographic fields; absent fields remain absent.

    Metadata is heuristic and source-supplied. It is not independently verified.
    Reference entries include offsets and passage IDs when extracted from text.
    """
    meta = {key.lower(): values for key, values in (html_meta or {}).items()}
    pdf = pdf_info or {}
    result: Dict[str, object] = {}

    title = (
        _first(meta, "citation_title", "dc.title", "og:title")
        or pdf.get("title")
        or html_title
    )
    if title:
        result["title"] = title.strip()

    authors = _split_authors(
        meta.get("citation_author", [])
        or meta.get("dc.creator", [])
        or meta.get("author", [])
    )
    if not authors and pdf.get("author"):
        authors = _split_authors([pdf["author"]])
    if authors:
        result["authors"] = authors

    doi_value = (
        _first(meta, "citation_doi", "dc.identifier", "doi")
        or pdf.get("doi")
    )
    doi_match = _DOI_RE.search(doi_value or "")
    if not doi_match:
        # Prefer the document's opening pages over DOI strings in references.
        doi_match = _DOI_RE.search(text[:12000])
    if doi_match:
        result["doi"] = doi_match.group(0).rstrip(".,;:)")

    venue = _first(meta, "citation_journal_title", "citation_conference_title",
                   "dc.publisher", "prism.publicationname")
    if venue:
        result["venue"] = venue
    subject = _first(meta, "dc.subject") or pdf.get("subject")
    if subject:
        result["subject"] = subject

    publication_date = _first(
        meta, "citation_publication_date", "citation_date", "dc.date",
        "article:published_time",
    )
    if publication_date:
        result["publication_date"] = publication_date

    abstract = _first(meta, "citation_abstract", "dc.description", "description")
    if not abstract:
        abstract_spans = [
            span.text for span in spans
            if span.section_path and span.section_path[-1].casefold() == "abstract"
        ]
        if abstract_spans:
            abstract = " ".join(abstract_spans)
    if abstract:
        result["abstract"] = abstract.strip()

    keywords = _first(meta, "citation_keywords", "keywords", "dc.subject")
    if keywords:
        result["keywords"] = [
            item.strip() for item in re.split(r"[,;]", keywords) if item.strip()
        ]
    elif pdf.get("keywords"):
        result["keywords"] = [
            item.strip() for item in re.split(r"[,;]", pdf["keywords"]) if item.strip()
        ]

    references = _reference_entries(
        text, spans, meta.get("citation_reference", [])
    )
    if references:
        result["references"] = references

    return result
