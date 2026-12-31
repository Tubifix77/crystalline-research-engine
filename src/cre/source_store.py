"""SQLite persistence for original sources and their derived passage records."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Optional

from .ingestion import SourceDocument


SCHEMA_VERSION = 1


class SQLiteSourceStore:
    """Persist immutable source bytes separately from extracted text and passages.

    Document IDs are SHA-256 content IDs. A source location is a separate
    relation, allowing identical content to be discovered at multiple URIs.
    Passage IDs remain stable for the same document and extraction output.
    """

    def __init__(self, database_path: str) -> None:
        self.database_path = str(Path(database_path).expanduser())
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self):
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self._connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS schema_info (
                    version INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS documents (
                    document_id TEXT PRIMARY KEY,
                    content_sha256 TEXT NOT NULL,
                    media_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    original_content BLOB NOT NULL,
                    extracted_text TEXT NOT NULL,
                    extraction_status TEXT NOT NULL,
                    extraction_method TEXT NOT NULL,
                    extractor_version TEXT NOT NULL,
                    warnings_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS source_locations (
                    source_location_id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL REFERENCES documents(document_id),
                    source_uri TEXT NOT NULL,
                    UNIQUE(document_id, source_uri)
                );
                CREATE TABLE IF NOT EXISTS passages (
                    span_id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL REFERENCES documents(document_id),
                    ordinal INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    char_start INTEGER NOT NULL,
                    char_end INTEGER NOT NULL,
                    page_number INTEGER,
                    paragraph_number INTEGER,
                    section_path_json TEXT NOT NULL,
                    UNIQUE(document_id, ordinal)
                );
                CREATE INDEX IF NOT EXISTS idx_passages_document
                    ON passages(document_id, ordinal);
                CREATE INDEX IF NOT EXISTS idx_sources_document
                    ON source_locations(document_id);
            """)
            row = db.execute("SELECT version FROM schema_info LIMIT 1").fetchone()
            if row is None:
                db.execute("INSERT INTO schema_info(version) VALUES (?)", (SCHEMA_VERSION,))
            elif row["version"] != SCHEMA_VERSION:
                raise RuntimeError(
                    "unsupported source-store schema version %s" % row["version"]
                )

    def save(self, document: SourceDocument, original_content: bytes) -> None:
        """Atomically save raw bytes, normalized document data, source URI and spans."""
        import hashlib
        if hashlib.sha256(original_content).hexdigest() != document.content_sha256:
            raise ValueError("original_content does not match document content hash")
        if document.document_id != document.content_sha256:
            raise ValueError("document_id must be the content SHA-256")

        with self._connect() as db:
            db.execute("""
                INSERT OR IGNORE INTO documents (
                    document_id, content_sha256, media_type, title, metadata_json,
                    original_content, extracted_text, extraction_status,
                    extraction_method, extractor_version, warnings_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                document.document_id, document.content_sha256, document.media_type,
                document.title, json.dumps(document.metadata, sort_keys=True),
                sqlite3.Binary(original_content), document.extracted_text,
                document.extraction_status, document.extraction_method,
                document.extractor_version, json.dumps(document.warnings),
            ))
            location_id = hashlib.sha256(
                (document.document_id + "\0" + document.source_uri).encode("utf-8")
            ).hexdigest()
            db.execute("""
                INSERT OR IGNORE INTO source_locations
                (source_location_id, document_id, source_uri) VALUES (?, ?, ?)
            """, (location_id, document.document_id, document.source_uri))
            for span in document.spans:
                db.execute("""
                    INSERT OR IGNORE INTO passages (
                        span_id, document_id, ordinal, text, char_start, char_end,
                        page_number, paragraph_number, section_path_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    span.span_id, document.document_id, span.ordinal, span.text,
                    span.char_start, span.char_end, span.page_number,
                    span.paragraph_number, json.dumps(span.section_path),
                ))

    def get_document(self, document_id: str):
        """Return persisted document metadata and raw bytes, or None."""
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM documents WHERE document_id = ?", (document_id,)
            ).fetchone()
            if row is None:
                return None
            result = dict(row)
            result["metadata"] = json.loads(result.pop("metadata_json"))
            result["warnings"] = json.loads(result.pop("warnings_json"))
            return result

    def list_passages(self, document_id: str):
        """Return passages in source order for later retrieval and citation stages."""
        with self._connect() as db:
            rows = db.execute("""
                SELECT * FROM passages WHERE document_id = ? ORDER BY ordinal
            """, (document_id,)).fetchall()
            return [
                dict(row, section_path=json.loads(row["section_path_json"]))
                for row in rows
            ]

    def list_sources(self, document_id: str):
        """Return all known source locations for a content-addressed document."""
        with self._connect() as db:
            rows = db.execute("""
                SELECT source_location_id, source_uri
                FROM source_locations WHERE document_id = ? ORDER BY source_uri
            """, (document_id,)).fetchall()
            return [dict(row) for row in rows]
