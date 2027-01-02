"""Human-assisted discovery and acquisition of scholarly research sources."""
from __future__ import annotations

import hashlib
import json
from contextlib import closing
import sqlite3
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

from .ingestion import _validate_remote_url, ingest_file, ingest_url
from .source_store import SQLiteSourceStore


OPENALEX_WORKS_URL = "https://api.openalex.org/works"
DEFAULT_TIMEOUT = 15.0
MAX_RESPONSE_BYTES = 5 * 1024 * 1024
CHALLENGE_MARKERS = (
    "recaptcha", "captcha", "checking your browser", "verify you are human",
    "access denied", "unusual traffic", "automated requests", "cloudflare",
    "browser verification", "checking if the site connection is secure",
)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _safe_provider_url(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = urllib.parse.urlsplit(value.strip())
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
        ):
            return None
        return value.strip()
    except ValueError:
        return None


def _abstract_from_index(index):
    if not isinstance(index, dict):
        return ""
    positions = {}
    for word, offsets in index.items():
        if not isinstance(word, str) or not isinstance(offsets, list):
            continue
        for offset in offsets:
            if type(offset) is int and offset >= 0:
                positions[offset] = word
    return " ".join(positions[key] for key in sorted(positions))


def _candidate_from_openalex(item):
    if not isinstance(item, dict):
        return None
    provider_id = item.get("id")
    title = item.get("title")
    if not isinstance(provider_id, str) or not isinstance(title, str) or not title.strip():
        return None
    doi = item.get("doi")
    authorships = item.get("authorships") or []
    authors = []
    if isinstance(authorships, list):
        for authorship in authorships:
            if not isinstance(authorship, dict):
                continue
            author = authorship.get("author") or {}
            if not isinstance(author, dict):
                continue
            name = author.get("display_name")
            if isinstance(name, str) and name.strip():
                authors.append(name.strip())
    location = item.get("primary_location") or {}
    if not isinstance(location, dict):
        location = {}
    landing = location.get("landing_page_url")
    pdf_url = location.get("pdf_url")
    source = location.get("source") or {}
    if not isinstance(source, dict):
        source = {}
    year = item.get("publication_year")
    if type(year) is not int:
        year = None
    abstract = _abstract_from_index(item.get("abstract_inverted_index"))
    return {
        "provider": "openalex",
        "provider_id": provider_id,
        "title": title.strip(),
        "doi": doi if isinstance(doi, str) else None,
        "publication_year": year,
        "authors": authors,
        "venue": source.get("display_name") if isinstance(source, dict) else None,
        "abstract": abstract,
        "landing_url": _safe_provider_url(landing),
        "fulltext_url": _safe_provider_url(pdf_url),
        "metadata": {
            "openalex_id": provider_id,
            "openalex_ids": item.get("ids") or {},
            "biblio": item.get("biblio") or {},
        },
    }


class ResearchAcquisition:
    """Persist discovery candidates and explicitly user-approved local imports."""

    def __init__(self, database_path):
        self.database_path = str(Path(database_path).expanduser())
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS acquisition_candidates (
                    candidate_id TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    provider_id TEXT NOT NULL,
                    doi TEXT,
                    title TEXT NOT NULL,
                    publication_year INTEGER,
                    authors_json TEXT NOT NULL,
                    venue TEXT,
                    abstract TEXT NOT NULL,
                    landing_url TEXT,
                    fulltext_url TEXT,
                    metadata_json TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN (
                        'discovered','access_ready','needs_browser','metadata_only',
                        'imported','failed'
                    )),
                    access_result TEXT,
                    access_checked_at TEXT,
                    document_id TEXT,
                    error TEXT,
                    discovered_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(provider, provider_id)
                )
            """)
            db.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS idx_acquisition_doi
                ON acquisition_candidates(doi) WHERE doi IS NOT NULL AND doi <> ''
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS acquisition_schema_info (
                    version INTEGER NOT NULL
                )
            """)
            version_row = db.execute(
                "SELECT version FROM acquisition_schema_info LIMIT 1"
            ).fetchone()
            if version_row is None:
                db.execute(
                    "INSERT INTO acquisition_schema_info(version) VALUES (1)"
                )
            elif version_row["version"] != 1:
                raise RuntimeError(
                    "unsupported acquisition schema version %s" % version_row["version"]
                )
            db.execute("""
                CREATE TABLE IF NOT EXISTS acquisition_events (
                    event_id TEXT PRIMARY KEY,
                    candidate_id TEXT NOT NULL REFERENCES acquisition_candidates(candidate_id),
                    event_type TEXT NOT NULL,
                    details_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)

    def _connect(self):
        db = sqlite3.connect(self.database_path, timeout=30.0)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=30000")
        return db

    @staticmethod
    def _id(provider, provider_id):
        return hashlib.sha256((provider + "\0" + provider_id).encode("utf-8")).hexdigest()

    def save_candidates(self, candidates):
        saved = []
        with closing(self._connect()) as db, db:
            for candidate in candidates:
                candidate_id = self._id(candidate["provider"], candidate["provider_id"])
                existing = db.execute(
                    "SELECT candidate_id FROM acquisition_candidates WHERE provider=? AND provider_id=?",
                    (candidate["provider"], candidate["provider_id"]),
                ).fetchone()
                if existing is None and candidate.get("doi"):
                    existing = db.execute(
                        "SELECT candidate_id FROM acquisition_candidates WHERE doi=?",
                        (candidate["doi"],),
                    ).fetchone()
                if existing:
                    candidate_id = existing["candidate_id"]
                    db.execute("""
                        UPDATE acquisition_candidates SET
                            title=?, publication_year=?, authors_json=?, venue=?, abstract=?,
                            landing_url=?, fulltext_url=?, metadata_json=?, updated_at=?
                        WHERE candidate_id=?
                    """, (
                        candidate["title"], candidate.get("publication_year"),
                        json.dumps(candidate.get("authors", [])),
                        candidate.get("venue"), candidate.get("abstract", ""),
                        candidate.get("landing_url"), candidate.get("fulltext_url"),
                        json.dumps(candidate.get("metadata", {}), sort_keys=True),
                        _now(), candidate_id,
                    ))
                else:
                    now = _now()
                    db.execute("""
                        INSERT INTO acquisition_candidates (
                            candidate_id, provider, provider_id, doi, title,
                            publication_year, authors_json, venue, abstract,
                            landing_url, fulltext_url, metadata_json, status,
                            discovered_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'discovered', ?, ?)
                    """, (
                        candidate_id, candidate["provider"], candidate["provider_id"],
                        candidate.get("doi"), candidate["title"],
                        candidate.get("publication_year"),
                        json.dumps(candidate.get("authors", [])), candidate.get("venue"),
                        candidate.get("abstract", ""), candidate.get("landing_url"),
                        candidate.get("fulltext_url"),
                        json.dumps(candidate.get("metadata", {}), sort_keys=True),
                        now, now,
                    ))
                saved.append(candidate_id)
        return saved

    def get(self, candidate_id):
        with closing(self._connect()) as db, db:
            row = db.execute(
                "SELECT * FROM acquisition_candidates WHERE candidate_id=?",
                (candidate_id,),
            ).fetchone()
        return self._decode(row) if row else None

    def list(self, limit=50):
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        with closing(self._connect()) as db, db:
            rows = db.execute(
                "SELECT * FROM acquisition_candidates ORDER BY discovered_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [self._decode(row) for row in rows]

    @staticmethod
    def _decode(row):
        result = dict(row)
        result["authors"] = json.loads(result.pop("authors_json"))
        result["metadata"] = json.loads(result.pop("metadata_json"))
        return result

    def _event(self, db, candidate_id, event_type, details):
        event_id = hashlib.sha256(
            (candidate_id + "\0" + event_type + "\0" + _now() + json.dumps(details, sort_keys=True)).encode("utf-8")
        ).hexdigest()
        db.execute("""
            INSERT INTO acquisition_events(event_id,candidate_id,event_type,details_json,created_at)
            VALUES(?,?,?,?,?)
        """, (event_id, candidate_id, event_type, json.dumps(details, sort_keys=True), _now()))

    def check_access(self, candidate_id, *, timeout=DEFAULT_TIMEOUT, max_bytes=20 * 1024 * 1024):
        candidate = self.get(candidate_id)
        if candidate is None:
            raise ValueError("unknown acquisition candidate: " + candidate_id)
        if candidate["status"] == "imported":
            raise ValueError("candidate is already imported")
        url = candidate.get("fulltext_url") or candidate.get("landing_url")
        if not url:
            raise ValueError("candidate has no landing-page or full-text URL")
        try:
            document = ingest_url(
                url,
                metadata={"acquisition_candidate_id": candidate_id},
                timeout=timeout,
                max_bytes=max_bytes,
            )
            text = (document.title + "\n" + document.extracted_text).casefold()
            challenge = any(marker in text for marker in CHALLENGE_MARKERS)
            if challenge:
                status, outcome = "needs_browser", "challenge_or_access_denied"
            elif document.media_type == "application/pdf" or len(document.extracted_text.strip()) >= 1000:
                status, outcome = "access_ready", "retrievable_document_candidate"
            else:
                status, outcome = "metadata_only", "landing_page_or_insufficient_text"
            error = None
        except Exception as exc:
            status, outcome = "failed", "retrieval_error"
            error = "%s: %s" % (type(exc).__name__, exc)
        with closing(self._connect()) as db, db:
            db.execute("""
                UPDATE acquisition_candidates SET status=?, access_result=?,
                    access_checked_at=?, error=?, updated_at=? WHERE candidate_id=?
            """, (status, outcome, _now(), error, _now(), candidate_id))
            self._event(db, candidate_id, "access_check", {
                "status": status, "outcome": outcome, "error": error,
            })
        return {"candidate_id": candidate_id, "status": status, "outcome": outcome, "error": error}

    def open_in_browser(self, candidate_id):
        candidate = self.get(candidate_id)
        if candidate is None:
            raise ValueError("unknown acquisition candidate: " + candidate_id)
        url = candidate.get("fulltext_url") or candidate.get("landing_url")
        parsed = urllib.parse.urlsplit(url or "")
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("candidate does not have a valid public HTTP(S) URL")
        _validate_remote_url(url)
        opened = webbrowser.open(url, new=2)
        with closing(self._connect()) as db, db:
            self._event(db, candidate_id, "browser_handoff", {"url": url, "browser_opened": bool(opened)})
        return {"candidate_id": candidate_id, "url": url, "browser_opened": bool(opened)}

    def import_local_file(self, candidate_id, path, *, max_bytes=20 * 1024 * 1024, max_pages=1000):
        candidate = self.get(candidate_id)
        if candidate is None:
            raise ValueError("unknown acquisition candidate: " + candidate_id)
        if candidate["status"] == "imported":
            raise ValueError("candidate is already imported")
        file_path = Path(path).expanduser().resolve()
        if not file_path.is_file():
            raise ValueError("selected file does not exist: " + str(file_path))
        document = ingest_file(
            str(file_path),
            metadata={
                "acquisition_candidate_id": candidate_id,
                "candidate_title": candidate["title"],
                "candidate_doi": candidate.get("doi"),
                "candidate_landing_url": candidate.get("landing_url"),
                "acquisition_method": "user_supplied_local_file",
                "candidate_file_association": "user_asserted_not_independently_verified",
            },
            max_bytes=max_bytes,
            max_pages=max_pages,
        )
        if not document.extracted_text.strip():
            raise ValueError("selected file produced no extractable text")
        source_store = SQLiteSourceStore(self.database_path)
        source_store.save(document)
        with closing(self._connect()) as db, db:
            db.execute("""
                UPDATE acquisition_candidates SET status='imported', document_id=?,
                    error=NULL, updated_at=? WHERE candidate_id=?
            """, (document.document_id, _now(), candidate_id))
            self._event(db, candidate_id, "user_approved_import", {
                "document_id": document.document_id,
                "file_path": str(file_path),
                "content_sha256": document.content_sha256,
                "association": "user_asserted_not_independently_verified",
            })
        return {
            "candidate_id": candidate_id,
            "document_id": document.document_id,
            "title": document.title,
            "span_count": len(document.spans),
            "content_sha256": document.content_sha256,
            "association": "user_asserted_not_independently_verified",
        }


def discover_openalex(query, *, limit=10, timeout=DEFAULT_TIMEOUT):
    if not isinstance(query, str) or not query.strip():
        raise ValueError("search query must not be empty")
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("limit must be between 1 and 50")
    params = urllib.parse.urlencode({
        "search": query.strip(),
        "per-page": limit,
        "select": "id,doi,title,publication_year,authorships,primary_location,abstract_inverted_index,ids,biblio",
    })
    request = urllib.request.Request(
        OPENALEX_WORKS_URL + "?" + params,
        headers={"Accept": "application/json", "User-Agent": "CrystallineResearchEngine/0.1 (local research tool)"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        final_url = urllib.parse.urlsplit(response.geturl())
        if final_url.scheme != "https" or final_url.hostname != "api.openalex.org":
            raise ValueError("bibliographic provider redirected to an unexpected host")
        raw = response.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError("bibliographic search response exceeded size limit")
    payload = json.loads(raw.decode("utf-8"))
    results = payload.get("results", []) if isinstance(payload, dict) else []
    if not isinstance(results, list):
        raise ValueError("bibliographic provider returned an invalid results field")
    candidates = []
    for item in results[:limit]:
        candidate = _candidate_from_openalex(item)
        if candidate:
            candidates.append(candidate)
    return candidates
