"""Document ingestion primitives with stable, source-addressable passages.

The ingestion layer deliberately does not create embeddings, claims, or lattice
nodes. Those are downstream projections of immutable source documents and spans.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple
import re


EXTRACTOR_VERSION = "1"
SUPPORTED_EXTENSIONS = {".txt", ".md", ".markdown", ".html", ".htm", ".pdf"}


@dataclass(frozen=True)
class TextSpan:
    """An addressable passage in extracted text; offsets are zero-based, end-exclusive."""

    span_id: str
    ordinal: int
    text: str
    char_start: int
    char_end: int
    page_number: Optional[int] = None
    paragraph_number: Optional[int] = None
    section_path: Tuple[str, ...] = ()


@dataclass(frozen=True)
class SourceDocument:
    """Normalized document metadata and extracted text, independent of embeddings."""

    document_id: str
    content_sha256: str
    source_uri: str
    media_type: str
    title: str
    metadata: Dict[str, object]
    extracted_text: str
    spans: Tuple[TextSpan, ...]
    extraction_status: str
    extraction_method: str
    extractor_version: str = EXTRACTOR_VERSION
    warnings: Tuple[str, ...] = ()


class IngestionError(ValueError):
    """Raised when a source cannot be safely or meaningfully ingested."""


class _HTMLTextExtractor(HTMLParser):
    BLOCK_TAGS = {"p", "div", "section", "article", "h1", "h2", "h3", "h4",
                  "h5", "h6", "li", "tr", "blockquote", "br"}
    IGNORED_TAGS = {"script", "style", "noscript", "svg"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []
        self.ignored_depth = 0
        self.title_parts: List[str] = []
        self.in_title = False

    def handle_starttag(self, tag: str, attrs) -> None:
        tag = tag.lower()
        if tag in self.IGNORED_TAGS:
            self.ignored_depth += 1
        if tag == "title":
            self.in_title = True
        if not self.ignored_depth and tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "title":
            self.in_title = False
        if tag in self.IGNORED_TAGS and self.ignored_depth:
            self.ignored_depth -= 1
        if not self.ignored_depth and tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)
            return
        if not self.ignored_depth:
            self.parts.append(data)


def _decode_text(raw: bytes) -> str:
    """Decode text with explicit, recorded replacement rather than silent loss."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("utf-8", errors="replace")


def _make_spans(document_id: str, pages: Sequence[Tuple[Optional[int], str]],
                markdown: bool = False, extractor_version: str = EXTRACTOR_VERSION) -> Tuple[str, Tuple[TextSpan, ...]]:
    chunks: List[str] = []
    spans: List[TextSpan] = []
    section_stack: List[Tuple[int, str]] = []
    cursor = 0
    ordinal = 0

    for page_number, page_text in pages:
        normalized = page_text.replace("\r\n", "\n").replace("\r", "\n")
        if chunks:
            chunks.append("\n\n")
            cursor += 2
        page_offset = cursor
        chunks.append(normalized)
        cursor += len(normalized)

        # Preserve paragraph boundaries while making offsets refer to the
        # exact extracted_text string stored with the document.
        for match in re.finditer(r"[^\n]+(?:\n(?!\s*\n)[^\n]+)*", normalized):
            raw_paragraph = match.group(0)
            paragraph = raw_paragraph.strip()
            if not paragraph:
                continue
            leading = len(raw_paragraph) - len(raw_paragraph.lstrip())
            start = page_offset + match.start() + leading
            end = start + len(paragraph)
            section_path: Tuple[str, ...] = ()
            if markdown:
                heading = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", paragraph)
                if heading:
                    level = len(heading.group(1))
                    title = heading.group(2).strip()
                    section_stack[:] = [(n, value) for n, value in section_stack if n < level]
                    section_stack.append((level, title))
                    continue
                section_path = tuple(value for _, value in section_stack)

            span_text = paragraph
            span_hash = sha256(span_text.encode("utf-8")).hexdigest()
            identity = "%s:%s:%s:%s:%s:%s" % (
                document_id, extractor_version, page_number, ordinal, start, span_hash
            )
            spans.append(TextSpan(
                span_id=sha256(identity.encode("utf-8")).hexdigest(),
                ordinal=ordinal,
                text=span_text,
                char_start=start,
                char_end=end,
                page_number=page_number,
                paragraph_number=ordinal + 1,
                section_path=section_path,
            ))
            ordinal += 1

    return "".join(chunks), tuple(spans)


def ingest_bytes(raw: bytes, source_uri: str, filename: Optional[str] = None,
                 metadata: Optional[Dict[str, object]] = None) -> SourceDocument:
    """Ingest supported local document bytes without embedding or summarizing them."""
    if not isinstance(raw, bytes) or not raw:
        raise IngestionError("source must contain non-empty bytes")
    if not isinstance(source_uri, str) or not source_uri.strip():
        raise IngestionError("source_uri must be a non-empty string")

    name = filename or Path(source_uri).name or "untitled"
    suffix = Path(name).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise IngestionError("unsupported document type: %s" % (suffix or "no extension"))

    content_hash = sha256(raw).hexdigest()
    document_id = content_hash
    warnings: List[str] = []
    doc_metadata: Dict[str, object] = dict(metadata or {})
    pages: List[Tuple[Optional[int], str]]
    method: str
    title = Path(name).stem or name

    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
            import io
            reader = PdfReader(io.BytesIO(raw), strict=False)
            if getattr(reader, "is_encrypted", False):
                raise IngestionError("encrypted PDFs are not supported")
            pages = []
            for index, page in enumerate(reader.pages):
                text = page.extract_text() or ""
                if not text.strip():
                    warnings.append("Page %d contains no extractable text; OCR is not performed." % (index + 1))
                pages.append((index + 1, text))
            doc_metadata["page_count"] = len(reader.pages)
            method = "pypdf"
        except IngestionError:
            raise
        except ImportError as error:
            raise IngestionError('PDF support requires the optional dependency: pip install ".[pdf]"') from error
        except Exception as error:
            raise IngestionError("could not extract PDF: %s" % error) from error
        media_type = "application/pdf"
    elif suffix in {".html", ".htm"}:
        parser = _HTMLTextExtractor()
        parser.feed(_decode_text(raw))
        pages = [(None, "".join(parser.parts))]
        if parser.title_parts:
            title = " ".join(" ".join(parser.title_parts).split())
        method = "html.parser"
        media_type = "text/html"
    else:
        text = _decode_text(raw)
        if "\ufffd" in text:
            warnings.append("Some bytes were not valid UTF-8 and were replaced during decoding.")
        pages = [(None, text)]
        method = "utf-8"
        media_type = "text/markdown" if suffix in {".md", ".markdown"} else "text/plain"

    extracted_text, spans = _make_spans(
        document_id, pages, markdown=suffix in {".md", ".markdown"}, extractor_version=EXTRACTOR_VERSION
    )
    if not extracted_text.strip():
        warnings.append("No extractable text was found.")
    if not spans:
        warnings.append("No non-empty passages were produced.")

    doc_metadata.setdefault("filename", name)
    doc_metadata.setdefault("source_type", "local_file")
    return SourceDocument(
        document_id=document_id,
        content_sha256=content_hash,
        source_uri=source_uri,
        media_type=media_type,
        title=title,
        metadata=doc_metadata,
        extracted_text=extracted_text,
        spans=spans,
        extraction_status="partial" if warnings else "complete",
        extraction_method=method,
        extractor_version=EXTRACTOR_VERSION,
        warnings=tuple(warnings),
    )


def ingest_file(path: str, metadata: Optional[Dict[str, object]] = None) -> SourceDocument:
    """Ingest a local supported file and retain its file URI as source identity."""
    file_path = Path(path).expanduser().resolve()
    if not file_path.is_file():
        raise IngestionError("source file does not exist: %s" % file_path)
    return ingest_bytes(
        file_path.read_bytes(),
        source_uri=file_path.as_uri(),
        filename=file_path.name,
        metadata=metadata,
    )
