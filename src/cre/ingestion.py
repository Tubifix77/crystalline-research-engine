"""Document ingestion primitives with stable, source-addressable passages.

The ingestion layer deliberately does not create embeddings, claims, or lattice
nodes. Those are downstream projections of immutable source documents and spans.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from math import isfinite
from datetime import datetime, timezone
from email.message import Message
from http.client import HTTPConnection, HTTPSConnection
import ipaddress
import socket
from urllib.parse import urlsplit, urlunsplit
from urllib.request import (
    HTTPHandler, HTTPSHandler, HTTPRedirectHandler, ProxyHandler, build_opener,
)
from typing import Dict, Iterable, List, Optional, Sequence, Tuple
import re


EXTRACTOR_VERSION = "6"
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
    original_content: bytes = field(repr=False, compare=False)
    extracted_text: str
    spans: Tuple[TextSpan, ...]
    extraction_status: str
    extraction_method: str
    extractor_version: str = EXTRACTOR_VERSION
    warnings: Tuple[str, ...] = ()


class IngestionError(ValueError):
    """Raised when a source cannot be safely or meaningfully ingested."""


class _HTMLTextExtractor(HTMLParser):
    # Treat actual text blocks as passage boundaries. Layout containers such as
    # div/section/article are frequently nested around inline fragments in
    # publisher HTML; treating them as paragraphs creates hundreds of tiny spans.
    BLOCK_TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "h6",
                  "li", "tr", "blockquote", "br"}
    IGNORED_TAGS = {
        "script", "style", "noscript", "svg", "nav", "header", "footer",
        "aside", "form", "button", "dialog",
    }
    BOILERPLATE_CLASS_NAMES = {
        "site-header", "site-footer", "main-nav", "primary-nav", "navigation",
        "breadcrumb", "breadcrumbs", "cookie-consent", "consent-banner",
        "share-tools", "social-links", "advert", "advertisement", "ad-container",
        "modal", "popup", "toolbar", "sidebar", "menu", "search",
    }
    BOILERPLATE_CLASS_PREFIXES = (
        "site-header-", "site-footer-", "main-nav-", "primary-nav-",
        "cookie-", "consent-", "share-", "social-", "advert-", "modal-",
        "popup-", "toolbar-", "sidebar-", "breadcrumb-",
    )
    VOID_TAGS = {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []
        self.ignored_depth = 0
        self.ignored_elements: List[str] = []
        self.title_parts: List[str] = []
        self.meta: Dict[str, List[str]] = {}
        self.in_title = False

    def handle_starttag(self, tag: str, attrs) -> None:
        tag = tag.lower()
        if tag in self.IGNORED_TAGS:
            self.ignored_depth += 1
            self.ignored_elements.append(tag)
        if tag == "title":
            self.in_title = True
        attributes = {key.lower(): value for key, value in attrs if value is not None}
        class_names = {
            value.casefold().replace("_", "-")
            for value in (attributes.get("class") or "").split()
        }
        id_name = (attributes.get("id") or "").casefold().replace("_", "-")

        def is_boilerplate_name(value: str) -> bool:
            return (
                value in self.BOILERPLATE_CLASS_NAMES
                or value.startswith(self.BOILERPLATE_CLASS_PREFIXES)
            )
        is_boilerplate = (
            "hidden" in attributes
            or attributes.get("aria-hidden", "").casefold() == "true"
            or any(is_boilerplate_name(value) for value in class_names)
            or is_boilerplate_name(id_name)
        )
        if is_boilerplate and tag not in self.IGNORED_TAGS and tag not in self.VOID_TAGS:
            self.ignored_depth += 1
            self.ignored_elements.append(tag)
        if tag == "meta" and attributes.get("content"):
            key = (attributes.get("name") or attributes.get("property")
                   or attributes.get("http-equiv") or "").strip().lower()
            if key:
                self.meta.setdefault(key, []).append(attributes["content"].strip())
        if not self.ignored_depth and tag in self.BLOCK_TAGS:
            if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
                self.parts.append("\n" + "#" * int(tag[1]) + " ")
            else:
                self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "title":
            self.in_title = False
        for index in range(len(self.ignored_elements) - 1, -1, -1):
            if self.ignored_elements[index] == tag:
                self.ignored_elements.pop(index)
                self.ignored_depth -= 1
                break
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
        return raw.decode("utf-16", errors="replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("utf-8", errors="replace")


_PDF_SECTION_NAMES = {
    "abstract", "introduction", "background", "related work", "literature review",
    "methods", "methodology", "materials and methods", "experimental setup",
    "results", "discussion", "conclusion", "conclusions", "limitations",
    "acknowledgments", "acknowledgements", "references", "bibliography",
    "works cited", "appendix", "supplementary material",
}


def _section_heading(paragraph: str, markdown: bool, page_number: Optional[int]):
    if markdown:
        match = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", paragraph)
        if match:
            return len(match.group(1)), match.group(2).strip()
    if page_number is not None:
        match = re.match(
            r"^(?:(\d+(?:\.\d+)*)(?:[.)]?\s+))?(.+?)\s*[:.]?$",
            paragraph,
        )
        if match and match.group(2).strip().casefold() in _PDF_SECTION_NAMES:
            number = match.group(1)
            level = number.count(".") + 1 if number else 1
            return level, match.group(2).strip()
    return None


def _separate_pdf_headings(text: str, page_number: int) -> str:
    """Give recognized PDF section headings their own paragraph boundaries."""
    output: List[str] = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        stripped = line.strip()
        if stripped and _section_heading(stripped, False, page_number):
            if output and output[-1] != "":
                output.append("")
            output.append(stripped)
            output.append("")
        else:
            output.append(line)
    return "\n".join(output)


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
            heading = _section_heading(paragraph, markdown, page_number)
            if heading:
                level, section_title = heading
                section_stack[:] = [(n, value) for n, value in section_stack if n < level]
                section_stack.append((level, section_title))
                continue
            if markdown or page_number is not None:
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


def _ocr_pdf_page(raw: bytes, page_index: int, language: str) -> str:
    """Render one PDF page and OCR it using optional PDFium/Tesseract dependencies."""
    try:
        import pypdfium2 as pdfium
        import pytesseract
    except ImportError as error:
        raise IngestionError(
            'OCR requires the optional extra: pip install ".[ocr]" and a system Tesseract installation'
        ) from error

    pdf = None
    page = None
    bitmap = None
    image = None
    try:
        pdf = pdfium.PdfDocument(raw)
        page = pdf[page_index]
        bitmap = page.render(scale=2)
        image = bitmap.to_pil()
        return pytesseract.image_to_string(image, lang=language)
    except Exception as error:
        if type(error).__name__ == "TesseractNotFoundError":
            raise IngestionError(
                "Tesseract OCR executable was not found; install Tesseract and ensure it is on PATH"
            ) from error
        raise IngestionError("OCR failed on PDF page %d: %s" % (page_index + 1, error)) from error
    finally:
        for resource in (image, bitmap, page, pdf):
            close = getattr(resource, "close", None)
            if close:
                close()


def ingest_bytes(raw: bytes, source_uri: str, filename: Optional[str] = None,
                 metadata: Optional[Dict[str, object]] = None, *,
                 ocr: bool = False, ocr_language: str = "eng",
                 max_bytes: int = 20 * 1024 * 1024,
                 max_pages: int = 1000) -> SourceDocument:
    """Ingest supported local document bytes without embedding or summarizing them."""
    if not isinstance(raw, bytes) or not raw:
        raise IngestionError("source must contain non-empty bytes")
    if not isinstance(source_uri, str) or not source_uri.strip():
        raise IngestionError("source_uri must be a non-empty string")
    if not isinstance(ocr, bool):
        raise IngestionError("ocr must be a boolean")
    if not isinstance(ocr_language, str) or not ocr_language.strip():
        raise IngestionError("ocr_language must be a non-empty string")
    if type(max_bytes) is not int or max_bytes <= 0:
        raise IngestionError("max_bytes must be a positive integer")
    if type(max_pages) is not int or max_pages <= 0:
        raise IngestionError("max_pages must be a positive integer")
    if len(raw) > max_bytes:
        raise IngestionError("source exceeds the configured size limit")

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
    html_meta: Dict[str, List[str]] = {}
    html_title: Optional[str] = None
    pdf_info: Dict[str, str] = {}
    title = Path(name).stem or name

    if suffix == ".pdf":
        try:
            import pymupdf
            import unicodedata

            pdf = pymupdf.open(stream=raw, filetype="pdf")
            try:
                if getattr(pdf, "needs_pass", False):
                    raise IngestionError("encrypted PDFs are not supported")
                page_count = len(pdf)
                if page_count > max_pages:
                    raise IngestionError("PDF exceeds the configured page limit")
                pages = []
                page_diagnostics = []
                ocr_attempted = False
                ocr_used = False
                for index, page in enumerate(pdf):
                    text = unicodedata.normalize(
                        "NFKC", page.get_text("text", sort=False) or ""
                    )
                    if text.strip():
                        page_status = "native_text"
                    elif ocr:
                        ocr_attempted = True
                        text = unicodedata.normalize(
                            "NFKC", _ocr_pdf_page(raw, index, ocr_language) or ""
                        )
                        if text.strip():
                            ocr_used = True
                            page_status = "ocr_text"
                        else:
                            page_status = "no_text_after_ocr"
                            warnings.append(
                                "Page %d contains no extractable text; OCR returned no text."
                                % (index + 1)
                            )
                    else:
                        page_status = "no_text_ocr_disabled"
                        warnings.append(
                            "Page %d contains no extractable text; OCR is disabled."
                            % (index + 1)
                        )
                    page_diagnostics.append({
                        "page_number": index + 1,
                        "status": page_status,
                        "character_count": len(text.strip()),
                    })
                    pages.append((index + 1, _separate_pdf_headings(text, index + 1)))
                doc_metadata["page_count"] = page_count
                doc_metadata["page_extraction"] = page_diagnostics
                pdf_info = {}
                pdf_metadata = getattr(pdf, "metadata", None) or {}
                for key in ("title", "author", "subject", "keywords", "creator", "producer"):
                    value = pdf_metadata.get(key)
                    if value:
                        pdf_info[key] = str(value).strip()
                if pdf_info.get("title"):
                    title = pdf_info["title"]
                if pdf_info:
                    doc_metadata["pdf_info"] = dict(pdf_info)
                method = ("pymupdf+pytesseract[%s]" % ocr_language) if ocr_attempted else "pymupdf"
                if ocr_attempted:
                    doc_metadata["ocr"] = {
                        "engine": "tesseract",
                        "language": ocr_language,
                        "render_scale": 2,
                        "text_recovered": ocr_used,
                    }
            finally:
                pdf.close()
        except IngestionError:
            raise
        except ImportError as error:
            raise IngestionError(
                "PDF support requires PyMuPDF; reinstall project dependencies with pip install -e ."
            ) from error
        except Exception as error:
            raise IngestionError("could not extract PDF: %s" % error) from error
        media_type = "application/pdf"
    elif suffix in {".html", ".htm"}:
        parser = _HTMLTextExtractor()
        parser.feed(_decode_text(raw))
        pages = [(None, "".join(parser.parts))]
        html_meta = parser.meta
        if parser.title_parts:
            html_title = " ".join(" ".join(parser.title_parts).split())
            title = html_title
        method = "html.parser"
        media_type = "text/html"
    else:
        text = _decode_text(raw)
        if "\ufffd" in text:
            warnings.append("Some bytes were not valid in the source text encoding and were replaced during decoding.")
        pages = [(None, text)]
        method = "utf-8"
        media_type = "text/markdown" if suffix in {".md", ".markdown"} else "text/plain"

    extracted_text, spans = _make_spans(
        document_id, pages, markdown=suffix in {".md", ".markdown", ".html", ".htm"}, extractor_version=EXTRACTOR_VERSION
    )
    if not extracted_text.strip():
        warnings.append("No extractable text was found.")
    if not spans:
        warnings.append("No non-empty passages were produced.")

    from .bibliography import extract_bibliographic_metadata
    bibliographic = extract_bibliographic_metadata(
        extracted_text, html_meta=html_meta, pdf_info=pdf_info,
        spans=spans, html_title=html_title,
    )
    if bibliographic:
        doc_metadata["bibliographic"] = bibliographic
        if bibliographic.get("title"):
            title = str(bibliographic["title"])

    doc_metadata.setdefault("filename", name)
    doc_metadata.setdefault("source_type", "local_file")
    return SourceDocument(
        document_id=document_id,
        content_sha256=content_hash,
        source_uri=source_uri,
        media_type=media_type,
        title=title,
        metadata=doc_metadata,
        original_content=raw,
        extracted_text=extracted_text,
        spans=spans,
        extraction_status="partial" if warnings else "complete",
        extraction_method=method,
        extractor_version=EXTRACTOR_VERSION,
        warnings=tuple(warnings),
    )


def ingest_file(path: str, metadata: Optional[Dict[str, object]] = None, *,
                ocr: bool = False, ocr_language: str = "eng",
                max_bytes: int = 20 * 1024 * 1024,
                max_pages: int = 1000) -> SourceDocument:
    """Ingest a local supported file and retain its file URI as source identity."""
    file_path = Path(path).expanduser().resolve()
    if not file_path.is_file():
        raise IngestionError("source file does not exist: %s" % file_path)
    if type(max_bytes) is not int or max_bytes <= 0:
        raise IngestionError("max_bytes must be a positive integer")
    if file_path.stat().st_size > max_bytes:
        raise IngestionError("source exceeds the configured size limit")
    return ingest_bytes(
        file_path.read_bytes(),
        source_uri=file_path.as_uri(),
        filename=file_path.name,
        metadata=metadata,
        ocr=ocr,
        ocr_language=ocr_language,
        max_bytes=max_bytes,
        max_pages=max_pages,
    )



def _resolve_public_address(host: str, port: int) -> str:
    """Resolve once at connection time, reject private answers, and return a pinned IP."""
    host = host.rstrip(".").lower()
    if host in {"localhost"} or host.endswith((".localhost", ".local", ".internal")):
        raise IngestionError("local and internal hostnames are not allowed")
    try:
        addresses = [ipaddress.ip_address(host.split("%", 1)[0])]
    except ValueError:
        try:
            records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            addresses = list(dict.fromkeys(
                ipaddress.ip_address(record[4][0].split("%", 1)[0])
                for record in records
            ))
        except (OSError, ValueError) as error:
            raise IngestionError("source hostname could not be resolved safely") from error
    if not addresses or any(not address.is_global for address in addresses):
        raise IngestionError("source URL resolves to a non-public network address")
    return str(addresses[0])


def _validate_remote_url(url: str) -> None:
    """Reject unsafe URL schemes, hosts, ports, and resolved addresses."""
    try:
        parsed = urlsplit(url)
        scheme = parsed.scheme.lower()
        if scheme not in {"http", "https"}:
            raise IngestionError("only HTTP and HTTPS source URLs are supported")
        if parsed.username is not None or parsed.password is not None:
            raise IngestionError("credentials embedded in source URLs are not supported")
        host = parsed.hostname
        if not host:
            raise IngestionError("source URL must include a hostname")
        port = parsed.port
    except ValueError as error:
        raise IngestionError("invalid source URL: %s" % error) from error

    expected_port = 80 if scheme == "http" else 443
    if port not in (None, expected_port):
        raise IngestionError("source URL uses a non-standard port")
    _resolve_public_address(host, expected_port)


class _PinnedHTTPConnection(HTTPConnection):
    """Connect to a validated IP while retaining the original Host header."""

    def connect(self):
        address = _resolve_public_address(self.host, self.port)
        self.sock = socket.create_connection(
            (address, self.port), self.timeout, self.source_address
        )
        if self._tunnel_host:
            self._tunnel()


class _PinnedHTTPSConnection(HTTPSConnection):
    """Pin the TCP destination but retain hostname-based TLS SNI and verification."""

    def connect(self):
        address = _resolve_public_address(self.host, self.port)
        self.sock = socket.create_connection(
            (address, self.port), self.timeout, self.source_address
        )
        if self._tunnel_host:
            self._tunnel()
        self.sock = self._context.wrap_socket(
            self.sock, server_hostname=self.host
        )


class _PinnedHTTPHandler(HTTPHandler):
    def http_open(self, request):
        return self.do_open(_PinnedHTTPConnection, request)


class _PinnedHTTPSHandler(HTTPSHandler):
    def https_open(self, request):
        return self.do_open(
            _PinnedHTTPSConnection,
            request,
            context=self._context,
        )


class _SafeRedirectHandler(HTTPRedirectHandler):
    """Apply the same outbound URL checks to every redirect destination."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_remote_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def ingest_url(
    url: str,
    metadata: Optional[Dict[str, object]] = None,
    *,
    timeout: float = 15.0,
    max_bytes: int = 20 * 1024 * 1024,
    max_pages: int = 1000,
    ocr: bool = False,
    ocr_language: str = "eng",
) -> SourceDocument:
    """Fetch and ingest a public HTTP(S) PDF, HTML, Markdown, or text URL.

    Redirect destinations are revalidated, DNS results are pinned to the socket
    connection, environment proxies are disabled, and response size is bounded.
    Deployments should still enforce outbound network restrictions as defense in depth.
    """
    if not isinstance(timeout, (int, float)) or not isfinite(timeout) or timeout <= 0:
        raise IngestionError("timeout must be positive")
    if type(max_bytes) is not int or max_bytes <= 0:
        raise IngestionError("max_bytes must be a positive integer")
    if type(max_pages) is not int or max_pages <= 0:
        raise IngestionError("max_pages must be a positive integer")

    parsed = urlsplit(url)
    source_uri = urlunsplit((
        parsed.scheme.lower(), parsed.netloc, parsed.path, parsed.query, ""
    ))
    _validate_remote_url(source_uri)
    opener = build_opener(
        ProxyHandler({}),
        _SafeRedirectHandler(),
        _PinnedHTTPHandler(),
        _PinnedHTTPSHandler(),
    )

    try:
        with opener.open(source_uri, timeout=timeout) as response:
            final_url = response.geturl()
            _validate_remote_url(final_url)
            headers = response.headers
            content_length = headers.get("Content-Length")
            if content_length:
                try:
                    declared_length = int(content_length)
                except ValueError:
                    raise IngestionError("source returned an invalid Content-Length") from None
                if declared_length < 0:
                    raise IngestionError("source returned an invalid Content-Length")
                if declared_length > max_bytes:
                    raise IngestionError("source exceeds the configured size limit")
            raw = response.read(max_bytes + 1)
            status = getattr(response, "status", 200)
            content_type = headers.get_content_type().lower()
            content_disposition = headers.get("Content-Disposition", "")
            etag = headers.get("ETag")
            last_modified = headers.get("Last-Modified")
    except IngestionError:
        raise
    except Exception as error:
        raise IngestionError("could not retrieve source URL: %s" % error) from error

    if len(raw) > max_bytes:
        raise IngestionError("source exceeds the configured size limit")

    disposition = Message()
    if content_disposition:
        disposition["content-disposition"] = content_disposition
    filename = disposition.get_filename()
    path_name = Path(urlsplit(final_url).path).name
    filename = filename or path_name

    suffix_by_type = {
        "application/pdf": ".pdf",
        "text/html": ".html",
        "application/xhtml+xml": ".html",
        "text/plain": ".txt",
        "text/markdown": ".md",
        "text/x-markdown": ".md",
    }
    suffix = Path(filename).suffix.lower() if filename else ""
    if suffix not in SUPPORTED_EXTENSIONS:
        suffix = suffix_by_type.get(content_type, "")
    if not suffix:
        raise IngestionError("unsupported URL content type: %s" % content_type)
    if not filename or Path(filename).suffix.lower() not in SUPPORTED_EXTENSIONS:
        filename = "download" + suffix

    source_metadata = dict(metadata or {})
    source_metadata.update({
        "source_type": "url",
        "requested_url": source_uri,
        "final_url": final_url,
        "http_status": status,
        "http_content_type": content_type,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
    })
    if etag:
        source_metadata["etag"] = etag
    if last_modified:
        source_metadata["last_modified"] = last_modified

    return ingest_bytes(
        raw,
        source_uri=source_uri,
        filename=filename,
        metadata=source_metadata,
        ocr=ocr,
        ocr_language=ocr_language,
        max_bytes=max_bytes,
        max_pages=max_pages,
    )



@dataclass(frozen=True)
class IngestionFailure:
    """A per-source failure from a batch import; other sources may still succeed."""

    source: str
    error_type: str
    message: str

@dataclass(frozen=True)
class IngestionBatchResult:
    """Successful source documents and explicit per-source failures."""

    documents: Tuple[SourceDocument, ...]
    failures: Tuple[IngestionFailure, ...]

    @property
    def succeeded(self) -> int:
        return len(self.documents)

    @property
    def failed(self) -> int:
        return len(self.failures)


def ingest_many(
    sources: Iterable[str],
    metadata: Optional[Dict[str, object]] = None,
    *,
    timeout: float = 15.0,
    max_bytes: int = 20 * 1024 * 1024,
    max_pages: int = 1000,
    ocr: bool = False,
    ocr_language: str = "eng",
) -> IngestionBatchResult:
    """Ingest a mix of local paths and HTTP(S) URLs without aborting on one failure.

    The result preserves input order among successful documents and separately
    records failures. Duplicate content remains content-addressed; persist each
    successful document to SQLite to retain all of its source locations.
    """
    if isinstance(sources, (str, bytes)):
        raise TypeError("sources must be an iterable of paths or URLs, not a single string")

    documents: List[SourceDocument] = []
    failures: List[IngestionFailure] = []
    for source in sources:
        if not isinstance(source, str) or not source.strip():
            failures.append(IngestionFailure(
                source=repr(source), error_type="InvalidSource",
                message="source must be a non-empty string",
            ))
            continue
        try:
            if source.lower().startswith(("http://", "https://")):
                document = ingest_url(
                    source, metadata=metadata, timeout=timeout, max_bytes=max_bytes,
                    max_pages=max_pages, ocr=ocr, ocr_language=ocr_language,
                )
            else:
                document = ingest_file(
                    source, metadata=metadata, ocr=ocr, ocr_language=ocr_language,
                    max_bytes=max_bytes, max_pages=max_pages
                )
        except (IngestionError, OSError, UnicodeError) as error:
            failures.append(IngestionFailure(
                source=source,
                error_type=type(error).__name__,
                message=str(error),
            ))
        else:
            documents.append(document)

    return IngestionBatchResult(
        documents=tuple(documents),
        failures=tuple(failures),
    )
