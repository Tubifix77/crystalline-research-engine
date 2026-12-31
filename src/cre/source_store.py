"""SQLite persistence for original sources and versioned extraction results."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

from .ingestion import SourceDocument


SCHEMA_VERSION = 2


class SQLiteSourceStore:
    """Persist raw source bytes separately from versioned extraction outputs.

    A document ID is its content SHA-256. Source locations are many-to-one.
    Each extractor version/method has its own extraction record and passage set,
    so later parser improvements do not overwrite the evidence basis of earlier
    claims or citations.
    """

    def __init__(self, database_path: str) -> None:
        self.database_path = str(Path(database_path).expanduser())
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self):
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        return connection

    @contextmanager
    def _connection(self):
        """Provide a transaction context and always close its SQLite connection."""
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS schema_info (version INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS documents (
                    document_id TEXT PRIMARY KEY,
                    content_sha256 TEXT NOT NULL,
                    original_content BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS source_locations (
                    source_location_id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL REFERENCES documents(document_id),
                    source_uri TEXT NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    UNIQUE(document_id, source_uri)
                );
                CREATE TABLE IF NOT EXISTS document_extractions (
                    extraction_id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL REFERENCES documents(document_id),
                    media_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    extracted_text TEXT NOT NULL,
                    extraction_status TEXT NOT NULL,
                    extraction_method TEXT NOT NULL,
                    extractor_version TEXT NOT NULL,
                    warnings_json TEXT NOT NULL,
                    UNIQUE(document_id, extractor_version, extraction_method)
                );
                CREATE TABLE IF NOT EXISTS passages (
                    span_id TEXT PRIMARY KEY,
                    extraction_id TEXT NOT NULL REFERENCES document_extractions(extraction_id),
                    ordinal INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    char_start INTEGER NOT NULL,
                    char_end INTEGER NOT NULL,
                    page_number INTEGER,
                    paragraph_number INTEGER,
                    section_path_json TEXT NOT NULL,
                    UNIQUE(extraction_id, ordinal)
                );
                CREATE INDEX IF NOT EXISTS idx_passages_extraction
                    ON passages(extraction_id, ordinal);
                CREATE INDEX IF NOT EXISTS idx_sources_document
                    ON source_locations(document_id);
                CREATE INDEX IF NOT EXISTS idx_extractions_document
                    ON document_extractions(document_id);
            """)
            row = db.execute("SELECT version FROM schema_info LIMIT 1").fetchone()
            if row is None:
                db.execute("INSERT INTO schema_info(version) VALUES (?)", (SCHEMA_VERSION,))
            elif row["version"] == 1:
                db.execute(
                    "ALTER TABLE source_locations ADD COLUMN metadata_json TEXT NOT NULL DEFAULT '{}'"
                )
                db.execute("UPDATE schema_info SET version = ?", (SCHEMA_VERSION,))
            elif row["version"] != SCHEMA_VERSION:
                raise RuntimeError("unsupported source-store schema version %s" % row["version"])

    def save(self, document: SourceDocument, original_content: Optional[bytes] = None) -> str:
        """Atomically save raw bytes, source location, extraction and passage records."""
        original_content = document.original_content if original_content is None else original_content
        if hashlib.sha256(original_content).hexdigest() != document.content_sha256:
            raise ValueError("original_content does not match document content hash")
        if document.document_id != document.content_sha256:
            raise ValueError("document_id must be the content SHA-256")

        extraction_id = hashlib.sha256((
            document.document_id + "\0" + document.extractor_version + "\0"
            + document.extraction_method
        ).encode("utf-8")).hexdigest()

        with self._connection() as db:
            db.execute("""
                INSERT OR IGNORE INTO documents
                (document_id, content_sha256, original_content) VALUES (?, ?, ?)
            """, (document.document_id, document.content_sha256, sqlite3.Binary(original_content)))
            location_id = hashlib.sha256(
                (document.document_id + "\0" + document.source_uri).encode("utf-8")
            ).hexdigest()
            db.execute("""
                INSERT OR IGNORE INTO source_locations
                (source_location_id, document_id, source_uri, metadata_json)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(document_id, source_uri)
                DO UPDATE SET metadata_json = excluded.metadata_json
            """, (
                location_id, document.document_id, document.source_uri,
                json.dumps(document.metadata, sort_keys=True),
            ))
            db.execute("""
                INSERT OR IGNORE INTO document_extractions (
                    extraction_id, document_id, media_type, title, metadata_json,
                    extracted_text, extraction_status, extraction_method,
                    extractor_version, warnings_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                extraction_id, document.document_id, document.media_type,
                document.title, json.dumps(document.metadata, sort_keys=True),
                document.extracted_text, document.extraction_status,
                document.extraction_method, document.extractor_version,
                json.dumps(document.warnings),
            ))
            for span in document.spans:
                db.execute("""
                    INSERT OR IGNORE INTO passages (
                        span_id, extraction_id, ordinal, text, char_start, char_end,
                        page_number, paragraph_number, section_path_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    span.span_id, extraction_id, span.ordinal, span.text,
                    span.char_start, span.char_end, span.page_number,
                    span.paragraph_number, json.dumps(span.section_path),
                ))
        return extraction_id

    def get_document(self, document_id: str):
        """Return raw source bytes and the latest saved extraction, or None."""
        with self._connection() as db:
            row = db.execute("""
                SELECT d.document_id, d.content_sha256, d.original_content,
                       e.extraction_id, e.media_type, e.title, e.metadata_json,
                       e.extracted_text, e.extraction_status, e.extraction_method,
                       e.extractor_version, e.warnings_json
                FROM documents d
                LEFT JOIN document_extractions e ON e.extraction_id = (
                    SELECT extraction_id FROM document_extractions
                    WHERE document_id = d.document_id ORDER BY rowid DESC LIMIT 1
                )
                WHERE d.document_id = ?
            """, (document_id,)).fetchone()
            if row is None:
                return None
            result = dict(row)
            result["metadata"] = json.loads(result.pop("metadata_json") or "{}")
            result["warnings"] = json.loads(result.pop("warnings_json") or "[]")
            return result

    def list_extractions(self, document_id: str):
        """List parser versions/methods, preserving historical extraction records."""
        with self._connection() as db:
            rows = db.execute("""
                SELECT extraction_id, extractor_version, extraction_method,
                       extraction_status
                FROM document_extractions WHERE document_id = ? ORDER BY rowid
            """, (document_id,)).fetchall()
            return [dict(row) for row in rows]

    def list_passages(self, document_id: str, extraction_id: Optional[str] = None):
        """Return one extraction's passages in source order.

        If extraction_id is omitted, the most recently saved extraction is used.
        """
        with self._connection() as db:
            if extraction_id is None:
                row = db.execute("""
                    SELECT extraction_id FROM document_extractions
                    WHERE document_id = ? ORDER BY rowid DESC LIMIT 1
                """, (document_id,)).fetchone()
                if row is None:
                    return []
                extraction_id = row["extraction_id"]
            rows = db.execute("""
                SELECT * FROM passages WHERE extraction_id = ? ORDER BY ordinal
            """, (extraction_id,)).fetchall()
            return [
                dict(row, section_path=json.loads(row["section_path_json"]))
                for row in rows
            ]

    def list_sources(self, document_id: str):
        """Return all known source locations for a content-addressed document."""
        with self._connection() as db:
            rows = db.execute("""
                SELECT source_location_id, source_uri, metadata_json
                FROM source_locations WHERE document_id = ? ORDER BY source_uri
            """, (document_id,)).fetchall()
            return [
                dict(row, metadata=json.loads(row["metadata_json"]))
                for row in rows
            ]
