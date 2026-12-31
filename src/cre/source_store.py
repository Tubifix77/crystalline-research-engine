"""SQLite persistence for original sources and versioned extraction results."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

from .ingestion import SourceDocument


SCHEMA_VERSION = 8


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
        connection = sqlite3.connect(self.database_path, timeout=30.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 30000")
        connection.execute("PRAGMA synchronous = NORMAL")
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
            db.execute("PRAGMA journal_mode = WAL")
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

                CREATE TABLE IF NOT EXISTS extraction_runs (
                    run_id TEXT PRIMARY KEY,
                    task_type TEXT NOT NULL,
                    method TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('pending','running','completed','failed','cancelled')),
                    provider TEXT,
                    model TEXT,
                    model_version TEXT,
                    prompt_version TEXT,
                    configuration_json TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    completed_at TEXT,
                    error TEXT
                );
                CREATE TABLE IF NOT EXISTS extraction_run_passages (
                    run_id TEXT NOT NULL REFERENCES extraction_runs(run_id),
                    span_id TEXT NOT NULL REFERENCES passages(span_id),
                    status TEXT NOT NULL CHECK(status IN ('pending','completed','failed','skipped')),
                    raw_response TEXT,
                    error TEXT,
                    processed_at TEXT,
                    PRIMARY KEY(run_id, span_id)
                );
                CREATE INDEX IF NOT EXISTS idx_run_passages_run
                    ON extraction_run_passages(run_id, status);
                CREATE TABLE IF NOT EXISTS claims (
                    claim_id TEXT PRIMARY KEY,
                    text TEXT NOT NULL,
                    normalized_text TEXT NOT NULL,
                    claim_type TEXT NOT NULL,
                    origin_span_id TEXT NOT NULL REFERENCES passages(span_id),
                    extraction_run_id TEXT NOT NULL REFERENCES extraction_runs(run_id),
                    attributes_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS evidence_records (
                    evidence_id TEXT PRIMARY KEY,
                    span_id TEXT NOT NULL REFERENCES passages(span_id),
                    extraction_run_id TEXT NOT NULL REFERENCES extraction_runs(run_id),
                    quote_text TEXT NOT NULL,
                    char_start INTEGER NOT NULL CHECK(char_start >= 0),
                    char_end INTEGER NOT NULL CHECK(char_end > char_start),
                    evidence_type TEXT NOT NULL,
                    attributes_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS claim_evidence (
                    relation_id TEXT PRIMARY KEY,
                    claim_id TEXT NOT NULL REFERENCES claims(claim_id),
                    evidence_id TEXT NOT NULL REFERENCES evidence_records(evidence_id),
                    extraction_run_id TEXT NOT NULL REFERENCES extraction_runs(run_id),
                    stance TEXT NOT NULL CHECK(stance IN ('supports','contradicts','qualifies','context')),
                    confidence REAL CHECK(confidence IS NULL OR (confidence >= 0.0 AND confidence <= 1.0)),
                    rationale TEXT,
                    UNIQUE(claim_id, evidence_id, extraction_run_id, stance)
                );
                CREATE TABLE IF NOT EXISTS research_methods (
                    method_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    normalized_name TEXT NOT NULL,
                    method_type TEXT NOT NULL,
                    description TEXT,
                    origin_span_id TEXT NOT NULL REFERENCES passages(span_id),
                    extraction_run_id TEXT NOT NULL REFERENCES extraction_runs(run_id),
                    attributes_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS claim_methods (
                    relation_id TEXT PRIMARY KEY,
                    claim_id TEXT NOT NULL REFERENCES claims(claim_id),
                    method_id TEXT NOT NULL REFERENCES research_methods(method_id),
                    extraction_run_id TEXT NOT NULL REFERENCES extraction_runs(run_id),
                    relation_type TEXT NOT NULL CHECK(relation_type IN ('uses','evaluated_by','derived_from','compares','other')),
                    UNIQUE(claim_id, method_id, extraction_run_id, relation_type)
                );
                CREATE INDEX IF NOT EXISTS idx_claims_origin_span ON claims(origin_span_id);
                CREATE INDEX IF NOT EXISTS idx_claims_run ON claims(extraction_run_id);
                CREATE INDEX IF NOT EXISTS idx_evidence_span ON evidence_records(span_id);
                CREATE INDEX IF NOT EXISTS idx_evidence_run ON evidence_records(extraction_run_id);
                CREATE INDEX IF NOT EXISTS idx_claim_evidence_claim ON claim_evidence(claim_id);
                CREATE INDEX IF NOT EXISTS idx_claim_evidence_evidence ON claim_evidence(evidence_id);
                CREATE INDEX IF NOT EXISTS idx_methods_origin_span ON research_methods(origin_span_id);
                CREATE INDEX IF NOT EXISTS idx_claim_methods_claim ON claim_methods(claim_id);
                CREATE TABLE IF NOT EXISTS citations (
                    citation_id TEXT PRIMARY KEY,
                    claim_id TEXT NOT NULL REFERENCES claims(claim_id),
                    evidence_id TEXT NOT NULL REFERENCES evidence_records(evidence_id),
                    source_location_id TEXT NOT NULL REFERENCES source_locations(source_location_id),
                    style TEXT NOT NULL,
                    reference_entry TEXT NOT NULL,
                    in_text_citation TEXT NOT NULL,
                    source_uri TEXT NOT NULL,
                    content_sha256 TEXT NOT NULL,
                    integrity_status TEXT NOT NULL CHECK(integrity_status IN (
                        'stored_source_match','source_missing','source_location_missing',
                        'source_hash_mismatch','passage_missing','quote_mismatch'
                    )),
                    verification_status TEXT NOT NULL DEFAULT 'unverified' CHECK(verification_status IN (
                        'unverified','supported','contradicted','qualified','insufficient','unrelated'
                    )),
                    quote_text TEXT NOT NULL,
                    locator_json TEXT NOT NULL,
                    generated_at TEXT NOT NULL,
                    UNIQUE(claim_id, evidence_id, source_location_id, style)
                );
                CREATE INDEX IF NOT EXISTS idx_citations_claim ON citations(claim_id);
                CREATE INDEX IF NOT EXISTS idx_citations_evidence ON citations(evidence_id);
                CREATE TABLE IF NOT EXISTS citation_verifications (
                    verification_id TEXT PRIMARY KEY,
                    citation_id TEXT NOT NULL REFERENCES citations(citation_id),
                    run_id TEXT NOT NULL REFERENCES extraction_runs(run_id),
                    method TEXT NOT NULL,
                    provider TEXT,
                    model TEXT,
                    model_version TEXT,
                    prompt_version TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('completed','failed','skipped')),
                    verdict TEXT CHECK(verdict IS NULL OR verdict IN (
                        'supports','contradicts','qualifies','insufficient','unrelated'
                    )),
                    confidence REAL CHECK(confidence IS NULL OR (confidence >= 0.0 AND confidence <= 1.0)),
                    rationale TEXT,
                    raw_response TEXT,
                    error TEXT,
                    checked_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_citation_verifications_citation
                    ON citation_verifications(citation_id, checked_at);
                CREATE TABLE IF NOT EXISTS evidence_embeddings (
                    evidence_id TEXT NOT NULL REFERENCES evidence_records(evidence_id) ON DELETE CASCADE,
                    backend TEXT NOT NULL,
                    model TEXT NOT NULL,
                    semantic INTEGER NOT NULL CHECK(semantic IN (0,1)),
                    dimension INTEGER NOT NULL CHECK(dimension > 0),
                    vector BLOB NOT NULL CHECK(length(vector) = dimension * 4),
                    text_sha256 TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY(evidence_id, backend, model)
                );
                CREATE INDEX IF NOT EXISTS idx_evidence_embeddings_model
                    ON evidence_embeddings(backend, model, semantic);
                CREATE TABLE IF NOT EXISTS research_syntheses (
                    synthesis_id TEXT PRIMARY KEY,
                    query TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN (
                        'completed','insufficient_evidence','failed'
                    )),
                    answer TEXT NOT NULL,
                    answer_evidence_refs_json TEXT NOT NULL,
                    evidence_aliases_json TEXT NOT NULL,
                    provider TEXT,
                    model TEXT,
                    model_version TEXT,
                    prompt_version TEXT,
                    embedding_backend TEXT,
                    embedding_model TEXT,
                    retrieval_top_k INTEGER NOT NULL,
                    retrieval_min_score REAL NOT NULL,
                    limitations_json TEXT NOT NULL,
                    uncertainties_json TEXT NOT NULL,
                    unanswered_questions_json TEXT NOT NULL,
                    raw_response TEXT,
                    error TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS synthesis_evidence (
                    synthesis_id TEXT NOT NULL REFERENCES research_syntheses(synthesis_id) ON DELETE CASCADE,
                    evidence_id TEXT NOT NULL REFERENCES evidence_records(evidence_id),
                    alias TEXT NOT NULL,
                    rank INTEGER NOT NULL CHECK(rank > 0),
                    similarity_score REAL NOT NULL,
                    PRIMARY KEY(synthesis_id, evidence_id),
                    UNIQUE(synthesis_id, alias),
                    UNIQUE(synthesis_id, rank)
                );
                CREATE TABLE IF NOT EXISTS synthesis_findings (
                    finding_id TEXT PRIMARY KEY,
                    synthesis_id TEXT NOT NULL REFERENCES research_syntheses(synthesis_id) ON DELETE CASCADE,
                    ordinal INTEGER NOT NULL CHECK(ordinal > 0),
                    finding_type TEXT NOT NULL CHECK(finding_type IN (
                        'agreement','contradiction','research_gap','dependency','competing_explanation'
                    )),
                    summary TEXT NOT NULL,
                    confidence REAL NOT NULL CHECK(confidence >= 0.0 AND confidence <= 1.0),
                    rationale TEXT NOT NULL,
                    UNIQUE(synthesis_id, ordinal)
                );
                CREATE TABLE IF NOT EXISTS synthesis_finding_claims (
                    finding_id TEXT NOT NULL REFERENCES synthesis_findings(finding_id) ON DELETE CASCADE,
                    claim_id TEXT NOT NULL REFERENCES claims(claim_id),
                    PRIMARY KEY(finding_id, claim_id)
                );
                CREATE TABLE IF NOT EXISTS synthesis_finding_evidence (
                    finding_id TEXT NOT NULL REFERENCES synthesis_findings(finding_id) ON DELETE CASCADE,
                    evidence_id TEXT NOT NULL REFERENCES evidence_records(evidence_id),
                    PRIMARY KEY(finding_id, evidence_id)
                );
                CREATE INDEX IF NOT EXISTS idx_syntheses_query ON research_syntheses(query);
                CREATE INDEX IF NOT EXISTS idx_synthesis_findings_synthesis
                    ON synthesis_findings(synthesis_id);
            """)
            row = db.execute("SELECT version FROM schema_info LIMIT 1").fetchone()
            if row is None:
                db.execute("INSERT INTO schema_info(version) VALUES (?)", (SCHEMA_VERSION,))
            else:
                version = row["version"]
                if version == 1:
                    columns = {
                        item["name"] for item in db.execute(
                            "PRAGMA table_info(source_locations)"
                        ).fetchall()
                    }
                    if "metadata_json" not in columns:
                        db.execute(
                            "ALTER TABLE source_locations ADD COLUMN metadata_json TEXT NOT NULL DEFAULT '{}'"
                        )
                    version = 2
                if version == 2:
                    db.execute("UPDATE schema_info SET version = 3")
                    version = 3
                if version == 3:
                    db.execute("UPDATE schema_info SET version = 4")
                    version = 4
                if version == 4:
                    db.execute("UPDATE schema_info SET version = 5")
                    version = 5
                if version == 5:
                    db.execute("UPDATE schema_info SET version = 6")
                    version = 6
                if version == 6:
                    db.execute("UPDATE schema_info SET version = 7")
                    version = 7
                if version == 7:
                    db.execute("UPDATE schema_info SET version = ?", (SCHEMA_VERSION,))
                elif version != SCHEMA_VERSION:
                    raise RuntimeError("unsupported source-store schema version %s" % version)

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


    def save_extraction_run(self, run) -> str:
        """Persist the method/model/prompt provenance for a structured extraction run."""
        with self._connection() as db:
            db.execute("""
                INSERT OR IGNORE INTO extraction_runs (
                    run_id, task_type, method, status, provider, model, model_version,
                    prompt_version, configuration_json, started_at, completed_at, error
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                run.run_id, run.task_type, run.method, run.status, run.provider,
                run.model, run.model_version, run.prompt_version,
                json.dumps(run.configuration, sort_keys=True), run.started_at,
                run.completed_at, run.error,
            ))
        return run.run_id

    def update_extraction_run(
        self, run_id: str, status: str, error: Optional[str] = None,
        completed_at: Optional[str] = None,
    ) -> None:
        """Record completion or failure without discarding partial extraction output."""
        from .research_records import RUN_STATUSES
        if status not in RUN_STATUSES:
            raise ValueError("unsupported extraction run status: %s" % status)
        if status in {"completed", "failed", "cancelled"} and completed_at is None:
            from datetime import datetime, timezone
            completed_at = datetime.now(timezone.utc).isoformat()
        with self._connection() as db:
            cursor = db.execute("""
                UPDATE extraction_runs
                SET status = ?, error = ?, completed_at = ?
                WHERE run_id = ?
            """, (status, error, completed_at, run_id))
            if cursor.rowcount == 0:
                raise ValueError("unknown extraction run: %s" % run_id)

    def get_extraction_run(self, run_id: str):
        with self._connection() as db:
            row = db.execute(
                "SELECT * FROM extraction_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
            if row is None:
                return None
            result = dict(row)
            result["configuration"] = json.loads(result.pop("configuration_json"))
            return result

    def _require_span(self, db, span_id: str):
        row = db.execute("""
            SELECT p.span_id, p.char_start, p.char_end, p.text,
                   p.page_number, p.section_path_json, p.extraction_id,
                   de.document_id, de.extracted_text
            FROM passages p
            JOIN document_extractions de ON de.extraction_id = p.extraction_id
            WHERE p.span_id = ?
        """, (span_id,)).fetchone()
        if row is None:
            raise ValueError("unknown source passage: %s" % span_id)
        return row

    def save_claim(self, claim) -> str:
        """Save a source-scoped claim anchored to the passage it was extracted from."""
        with self._connection() as db:
            self._require_span(db, claim.origin_span_id)
            if db.execute(
                "SELECT 1 FROM extraction_runs WHERE run_id = ?",
                (claim.extraction_run_id,),
            ).fetchone() is None:
                raise ValueError("unknown extraction run: %s" % claim.extraction_run_id)
            db.execute("""
                INSERT OR IGNORE INTO claims (
                    claim_id, text, normalized_text, claim_type, origin_span_id,
                    extraction_run_id, attributes_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                claim.claim_id, claim.text, claim.normalized_text, claim.claim_type,
                claim.origin_span_id, claim.extraction_run_id,
                json.dumps(claim.attributes, sort_keys=True),
            ))
        return claim.claim_id

    def save_evidence(self, evidence) -> str:
        """Save an exact source excerpt; reject offsets or quotes that do not match."""
        with self._connection() as db:
            span = self._require_span(db, evidence.span_id)
            if db.execute(
                "SELECT 1 FROM extraction_runs WHERE run_id = ?",
                (evidence.extraction_run_id,),
            ).fetchone() is None:
                raise ValueError("unknown extraction run: %s" % evidence.extraction_run_id)
            if evidence.char_start < span["char_start"] or evidence.char_end > span["char_end"]:
                raise ValueError("evidence offsets fall outside the anchored passage")
            if span["extracted_text"][evidence.char_start:evidence.char_end] != evidence.quote_text:
                raise ValueError("evidence quote does not match the exact source text")
            db.execute("""
                INSERT OR IGNORE INTO evidence_records (
                    evidence_id, span_id, extraction_run_id, quote_text,
                    char_start, char_end, evidence_type, attributes_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                evidence.evidence_id, evidence.span_id, evidence.extraction_run_id,
                evidence.quote_text, evidence.char_start, evidence.char_end,
                evidence.evidence_type, json.dumps(evidence.attributes, sort_keys=True),
            ))
        return evidence.evidence_id

    def link_claim_evidence(self, link) -> str:
        """Link a claim to evidence with an explicit stance and extraction confidence."""
        with self._connection() as db:
            db.execute("""
                INSERT OR IGNORE INTO claim_evidence (
                    relation_id, claim_id, evidence_id, extraction_run_id,
                    stance, confidence, rationale
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                link.relation_id, link.claim_id, link.evidence_id,
                link.extraction_run_id, link.stance, link.confidence, link.rationale,
            ))
        return link.relation_id

    def save_method(self, method) -> str:
        """Save a research method anchored to the passage describing it."""
        with self._connection() as db:
            self._require_span(db, method.origin_span_id)
            db.execute("""
                INSERT OR IGNORE INTO research_methods (
                    method_id, name, normalized_name, method_type, description,
                    origin_span_id, extraction_run_id, attributes_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                method.method_id, method.name, method.normalized_name,
                method.method_type, method.description, method.origin_span_id,
                method.extraction_run_id, json.dumps(method.attributes, sort_keys=True),
            ))
        return method.method_id

    def link_claim_method(self, link) -> str:
        """Link a claim to the research method used to produce or evaluate it."""
        with self._connection() as db:
            db.execute("""
                INSERT OR IGNORE INTO claim_methods (
                    relation_id, claim_id, method_id, extraction_run_id, relation_type
                ) VALUES (?, ?, ?, ?, ?)
            """, (
                link.relation_id, link.claim_id, link.method_id,
                link.extraction_run_id, link.relation_type,
            ))
        return link.relation_id

    def get_claim(self, claim_id: str):
        with self._connection() as db:
            row = db.execute(
                "SELECT * FROM claims WHERE claim_id = ?", (claim_id,)
            ).fetchone()
            if row is None:
                return None
            result = dict(row)
            result["attributes"] = json.loads(result.pop("attributes_json"))
            return result

    def list_claims_for_document(self, document_id: str):
        """List claims originating in any passage/extraction of this document."""
        with self._connection() as db:
            rows = db.execute("""
                SELECT c.*, p.char_start AS origin_char_start,
                       p.char_end AS origin_char_end, p.page_number,
                       p.section_path_json, de.extraction_id, de.document_id
                FROM claims c
                JOIN passages p ON p.span_id = c.origin_span_id
                JOIN document_extractions de ON de.extraction_id = p.extraction_id
                WHERE de.document_id = ?
                ORDER BY c.rowid
            """, (document_id,)).fetchall()
            return [
                dict(row, attributes=json.loads(row["attributes_json"]),
                     section_path=json.loads(row["section_path_json"]))
                for row in rows
            ]

    def list_evidence_for_claim(self, claim_id: str):
        """Return linked evidence with its source passage and document provenance."""
        with self._connection() as db:
            rows = db.execute("""
                SELECT ce.relation_id, ce.stance, ce.confidence, ce.rationale,
                       e.evidence_id, e.quote_text, e.char_start, e.char_end,
                       e.evidence_type, e.extraction_run_id,
                       p.span_id, p.page_number, p.section_path_json,
                       p.extraction_id, de.document_id
                FROM claim_evidence ce
                JOIN evidence_records e ON e.evidence_id = ce.evidence_id
                JOIN passages p ON p.span_id = e.span_id
                JOIN document_extractions de ON de.extraction_id = p.extraction_id
                WHERE ce.claim_id = ?
                ORDER BY ce.rowid
            """, (claim_id,)).fetchall()
            return [
                dict(row, section_path=json.loads(row["section_path_json"]))
                for row in rows
            ]

    def list_methods_for_document(self, document_id: str):
        """List research methods and the passages that describe them."""
        with self._connection() as db:
            rows = db.execute("""
                SELECT m.*, p.page_number, p.char_start, p.char_end,
                       p.section_path_json, de.document_id
                FROM research_methods m
                JOIN passages p ON p.span_id = m.origin_span_id
                JOIN document_extractions de ON de.extraction_id = p.extraction_id
                WHERE de.document_id = ?
                ORDER BY m.rowid
            """, (document_id,)).fetchall()
            return [
                dict(row, attributes=json.loads(row["attributes_json"]),
                     section_path=json.loads(row["section_path_json"]))
                for row in rows
            ]

    def list_claim_methods(self, claim_id: str):
        with self._connection() as db:
            rows = db.execute("""
                SELECT cm.relation_id, cm.relation_type, m.method_id, m.name,
                       m.method_type, m.description, m.origin_span_id
                FROM claim_methods cm
                JOIN research_methods m ON m.method_id = cm.method_id
                WHERE cm.claim_id = ?
                ORDER BY cm.rowid
            """, (claim_id,)).fetchall()
            return [dict(row) for row in rows]


    def save_extraction_run_passage(
        self,
        run_id: str,
        span_id: str,
        status: str,
        *,
        raw_response: Optional[str] = None,
        error: Optional[str] = None,
        processed_at: Optional[str] = None,
    ) -> None:
        """Persist the per-passage result or failure from a structured extraction run."""
        allowed = {"pending", "completed", "failed", "skipped"}
        if status not in allowed:
            raise ValueError("unsupported run-passage status: %s" % status)
        if status in {"completed", "failed", "skipped"} and processed_at is None:
            from datetime import datetime, timezone
            processed_at = datetime.now(timezone.utc).isoformat()
        with self._connection() as db:
            if db.execute(
                "SELECT 1 FROM extraction_runs WHERE run_id = ?", (run_id,)
            ).fetchone() is None:
                raise ValueError("unknown extraction run: %s" % run_id)
            self._require_span(db, span_id)
            db.execute("""
                INSERT INTO extraction_run_passages (
                    run_id, span_id, status, raw_response, error, processed_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id, span_id) DO UPDATE SET
                    status = excluded.status,
                    raw_response = excluded.raw_response,
                    error = excluded.error,
                    processed_at = excluded.processed_at
            """, (run_id, span_id, status, raw_response, error, processed_at))

    def list_extraction_run_passages(self, run_id: str):
        """Return per-passage model outputs and failures for an extraction run."""
        with self._connection() as db:
            rows = db.execute("""
                SELECT rp.run_id, rp.span_id, rp.status, rp.raw_response,
                       rp.error, rp.processed_at, p.page_number,
                       p.char_start, p.char_end, p.section_path_json,
                       de.document_id
                FROM extraction_run_passages rp
                JOIN passages p ON p.span_id = rp.span_id
                JOIN document_extractions de ON de.extraction_id = p.extraction_id
                WHERE rp.run_id = ?
                ORDER BY p.ordinal
            """, (run_id,)).fetchall()
            return [
                dict(row, section_path=json.loads(row["section_path_json"]))
                for row in rows
            ]


    def get_extraction(self, extraction_id: str):
        """Return one exact historical extraction rather than silently using latest."""
        with self._connection() as db:
            row = db.execute("""
                SELECT * FROM document_extractions WHERE extraction_id = ?
            """, (extraction_id,)).fetchone()
            if row is None:
                return None
            result = dict(row)
            result["metadata"] = json.loads(result.pop("metadata_json"))
            result["warnings"] = json.loads(result.pop("warnings_json"))
            return result

    def get_passage(self, span_id: str):
        """Return a passage with its exact source extraction and document identifiers."""
        with self._connection() as db:
            row = db.execute("""
                SELECT p.*, de.document_id, de.extracted_text, de.metadata_json,
                       de.extraction_status
                FROM passages p
                JOIN document_extractions de ON de.extraction_id = p.extraction_id
                WHERE p.span_id = ?
            """, (span_id,)).fetchone()
            if row is None:
                return None
            result = dict(row)
            result["section_path"] = json.loads(result.pop("section_path_json"))
            result["metadata"] = json.loads(result.pop("metadata_json"))
            return result

    def save_citation(self, citation) -> str:
        """Persist a deterministic citation assembled from stored source records."""
        with self._connection() as db:
            db.execute("""
                INSERT INTO citations (
                    citation_id, claim_id, evidence_id, source_location_id, style,
                    reference_entry, in_text_citation, source_uri, content_sha256,
                    integrity_status, verification_status, quote_text, locator_json,
                    generated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(citation_id) DO UPDATE SET
                    reference_entry = excluded.reference_entry,
                    in_text_citation = excluded.in_text_citation,
                    source_uri = excluded.source_uri,
                    content_sha256 = excluded.content_sha256,
                    integrity_status = excluded.integrity_status,
                    verification_status = 'unverified',
                    quote_text = excluded.quote_text,
                    locator_json = excluded.locator_json,
                    generated_at = excluded.generated_at
            """, (
                citation.citation_id, citation.claim_id, citation.evidence_id,
                citation.source_location_id, citation.style, citation.reference_entry,
                citation.in_text_citation, citation.source_uri, citation.content_sha256,
                citation.integrity_status, citation.verification_status,
                citation.quote_text, json.dumps(citation.locator, sort_keys=True),
                citation.generated_at,
            ))
        return citation.citation_id

    def get_citation(self, citation_id: str):
        with self._connection() as db:
            row = db.execute(
                "SELECT * FROM citations WHERE citation_id = ?", (citation_id,)
            ).fetchone()
            if row is None:
                return None
            result = dict(row)
            result["locator"] = json.loads(result.pop("locator_json"))
            return result

    def list_citations_for_claim(self, claim_id: str):
        with self._connection() as db:
            rows = db.execute("""
                SELECT * FROM citations WHERE claim_id = ?
                ORDER BY source_uri, style
            """, (claim_id,)).fetchall()
            return [
                dict(row, locator=json.loads(row["locator_json"]))
                for row in rows
            ]


    def save_citation_verification(self, verification) -> str:
        """Store an auditable verifier result and update the citation's current verdict."""
        with self._connection() as db:
            db.execute("""
                INSERT INTO citation_verifications (
                    verification_id, citation_id, run_id, method, provider, model,
                    model_version, prompt_version, status, verdict, confidence,
                    rationale, raw_response, error, checked_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                verification.verification_id, verification.citation_id,
                verification.run_id, verification.method, verification.provider,
                verification.model, verification.model_version,
                verification.prompt_version, verification.status,
                verification.verdict, verification.confidence,
                verification.rationale, verification.raw_response,
                verification.error, verification.checked_at,
            ))
            if verification.status == "completed":
                citation_status = {
                    "supports": "supported",
                    "contradicts": "contradicted",
                    "qualifies": "qualified",
                    "insufficient": "insufficient",
                    "unrelated": "unrelated",
                }[verification.verdict]
                db.execute("""
                    UPDATE citations SET verification_status = ?
                    WHERE citation_id = ? AND integrity_status = 'stored_source_match'
                """, (citation_status, verification.citation_id))
        return verification.verification_id

    def list_citation_verifications(self, citation_id: str):
        with self._connection() as db:
            rows = db.execute("""
                SELECT * FROM citation_verifications
                WHERE citation_id = ? ORDER BY checked_at, rowid
            """, (citation_id,)).fetchall()
            return [dict(row) for row in rows]


    def list_all_evidence(self):
        """Return evidence with its exact passage and historical extraction context."""
        with self._connection() as db:
            rows = db.execute("""
                SELECT e.*, p.text AS passage_text, p.page_number,
                       p.paragraph_number, p.section_path_json, p.extraction_id,
                       p.char_start AS passage_char_start, p.char_end AS passage_char_end,
                       de.document_id, de.title, de.metadata_json,
                       d.content_sha256
                FROM evidence_records e
                JOIN passages p ON p.span_id = e.span_id
                JOIN document_extractions de ON de.extraction_id = p.extraction_id
                JOIN documents d ON d.document_id = de.document_id
                ORDER BY de.document_id, p.ordinal, e.char_start
            """).fetchall()
            return [
                dict(row,
                     attributes=json.loads(row["attributes_json"]),
                     section_path=json.loads(row["section_path_json"]),
                     metadata=json.loads(row["metadata_json"]))
                for row in rows
            ]

    def list_claims_for_evidence(self, evidence_id: str):
        with self._connection() as db:
            rows = db.execute("""
                SELECT c.*, ce.stance, ce.confidence AS evidence_confidence,
                       ce.rationale AS evidence_rationale, ce.extraction_run_id
                FROM claim_evidence ce
                JOIN claims c ON c.claim_id = ce.claim_id
                WHERE ce.evidence_id = ?
                ORDER BY c.claim_id
            """, (evidence_id,)).fetchall()
            return [
                dict(row, attributes=json.loads(row["attributes_json"]))
                for row in rows
            ]

    def list_citations_for_evidence(self, evidence_id: str):
        with self._connection() as db:
            rows = db.execute("""
                SELECT * FROM citations WHERE evidence_id = ?
                ORDER BY source_uri, style
            """, (evidence_id,)).fetchall()
            return [
                dict(row, locator=json.loads(row["locator_json"]))
                for row in rows
            ]

    def save_evidence_embedding(
        self,
        evidence_id: str,
        backend: str,
        model: str,
        semantic: bool,
        dimension: int,
        vector: bytes,
        text_sha256: str,
        created_at: str,
    ) -> None:
        if not backend or not model:
            raise ValueError("embedding backend and model are required")
        if type(dimension) is not int or dimension <= 0:
            raise ValueError("embedding dimension must be a positive integer")
        if len(vector) != dimension * 4:
            raise ValueError("embedding vector byte length does not match dimension")
        with self._connection() as db:
            if db.execute(
                "SELECT 1 FROM evidence_records WHERE evidence_id = ?", (evidence_id,)
            ).fetchone() is None:
                raise ValueError("unknown evidence record: %s" % evidence_id)
            db.execute("""
                INSERT INTO evidence_embeddings (
                    evidence_id, backend, model, semantic, dimension,
                    vector, text_sha256, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(evidence_id, backend, model) DO UPDATE SET
                    semantic = excluded.semantic,
                    dimension = excluded.dimension,
                    vector = excluded.vector,
                    text_sha256 = excluded.text_sha256,
                    created_at = excluded.created_at
            """, (
                evidence_id, backend, model, int(bool(semantic)), dimension,
                vector, text_sha256, created_at,
            ))

    def list_evidence_embeddings(self, *, backend: Optional[str] = None,
                                 model: Optional[str] = None):
        query = "SELECT * FROM evidence_embeddings"
        conditions = []
        values = []
        if backend is not None:
            conditions.append("backend = ?")
            values.append(backend)
        if model is not None:
            conditions.append("model = ?")
            values.append(model)
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY evidence_id"
        with self._connection() as db:
            return [dict(row) for row in db.execute(query, values).fetchall()]


    def save_research_synthesis(self, synthesis, evidence_rows, findings) -> str:
        """Atomically persist a synthesis and all validated evidence/claim links."""
        with self._connection() as db:
            db.execute("""
                INSERT INTO research_syntheses (
                    synthesis_id, query, status, answer, answer_evidence_refs_json,
                    evidence_aliases_json, provider, model, model_version,
                    prompt_version, embedding_backend, embedding_model,
                    retrieval_top_k, retrieval_min_score, limitations_json,
                    uncertainties_json, unanswered_questions_json, raw_response,
                    error, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                synthesis["synthesis_id"], synthesis["query"], synthesis["status"],
                synthesis["answer"], json.dumps(synthesis["answer_evidence_refs"]),
                json.dumps(synthesis["evidence_aliases"], sort_keys=True),
                synthesis.get("provider"), synthesis.get("model"),
                synthesis.get("model_version"), synthesis.get("prompt_version"),
                synthesis.get("embedding_backend"), synthesis.get("embedding_model"),
                synthesis["retrieval_top_k"], synthesis["retrieval_min_score"],
                json.dumps(synthesis["limitations"]),
                json.dumps(synthesis["uncertainties"]),
                json.dumps(synthesis["unanswered_questions"]),
                synthesis.get("raw_response"), synthesis.get("error"),
                synthesis["created_at"],
            ))
            for evidence in evidence_rows:
                db.execute("""
                    INSERT INTO synthesis_evidence (
                        synthesis_id, evidence_id, alias, rank, similarity_score
                    ) VALUES (?, ?, ?, ?, ?)
                """, (
                    synthesis["synthesis_id"], evidence["evidence_id"],
                    evidence["alias"], evidence["rank"], evidence["similarity_score"],
                ))
            for finding in findings:
                db.execute("""
                    INSERT INTO synthesis_findings (
                        finding_id, synthesis_id, ordinal, finding_type, summary,
                        confidence, rationale
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    finding["finding_id"], synthesis["synthesis_id"],
                    finding["ordinal"], finding["finding_type"], finding["summary"],
                    finding["confidence"], finding["rationale"],
                ))
                for claim_id in finding["claim_ids"]:
                    db.execute("""
                        INSERT INTO synthesis_finding_claims (finding_id, claim_id)
                        VALUES (?, ?)
                    """, (finding["finding_id"], claim_id))
                for evidence_id in finding["evidence_ids"]:
                    db.execute("""
                        INSERT INTO synthesis_finding_evidence (finding_id, evidence_id)
                        VALUES (?, ?)
                    """, (finding["finding_id"], evidence_id))
        return synthesis["synthesis_id"]

    def get_research_synthesis(self, synthesis_id: str):
        with self._connection() as db:
            row = db.execute(
                "SELECT * FROM research_syntheses WHERE synthesis_id = ?",
                (synthesis_id,),
            ).fetchone()
            if row is None:
                return None
            result = dict(row)
            for column, key in (
                ("answer_evidence_refs_json", "answer_evidence_refs"),
                ("evidence_aliases_json", "evidence_aliases"),
                ("limitations_json", "limitations"),
                ("uncertainties_json", "uncertainties"),
                ("unanswered_questions_json", "unanswered_questions"),
            ):
                result[key] = json.loads(result.pop(column))
            evidence = db.execute("""
                SELECT se.*, e.quote_text, e.span_id, e.evidence_type,
                       e.char_start, e.char_end, p.text AS passage_text,
                       p.page_number, p.paragraph_number, p.section_path_json,
                       p.extraction_id, de.document_id, de.title
                FROM synthesis_evidence se
                JOIN evidence_records e ON e.evidence_id = se.evidence_id
                JOIN passages p ON p.span_id = e.span_id
                JOIN document_extractions de ON de.extraction_id = p.extraction_id
                WHERE se.synthesis_id = ? ORDER BY se.rank
            """, (synthesis_id,)).fetchall()
            result["evidence"] = []
            for evidence_row in evidence:
                item = dict(evidence_row)
                item["section_path"] = json.loads(item.pop("section_path_json"))
                source_rows = db.execute("""
                    SELECT * FROM source_locations WHERE document_id = ?
                    ORDER BY source_uri
                """, (item["document_id"],)).fetchall()
                item["source_locations"] = [
                    dict(source, metadata=json.loads(source["metadata_json"]))
                    for source in source_rows
                ]
                citation_rows = db.execute("""
                    SELECT * FROM citations WHERE evidence_id = ?
                    ORDER BY source_uri
                """, (item["evidence_id"],)).fetchall()
                item["citations"] = [
                    dict(citation, locator=json.loads(citation["locator_json"]))
                    for citation in citation_rows
                ]
                claim_rows = db.execute("""
                    SELECT c.claim_id, c.text, c.claim_type, ce.stance,
                           ce.confidence AS evidence_confidence
                    FROM claim_evidence ce
                    JOIN claims c ON c.claim_id = ce.claim_id
                    WHERE ce.evidence_id = ?
                    ORDER BY c.claim_id
                """, (item["evidence_id"],)).fetchall()
                item["claims"] = [dict(claim) for claim in claim_rows]
                result["evidence"].append(item)
            findings = db.execute("""
                SELECT * FROM synthesis_findings WHERE synthesis_id = ?
                ORDER BY ordinal
            """, (synthesis_id,)).fetchall()
            result["findings"] = []
            for finding in findings:
                item = dict(finding)
                item["claim_ids"] = [
                    value[0] for value in db.execute(
                        "SELECT claim_id FROM synthesis_finding_claims WHERE finding_id = ? ORDER BY rowid",
                        (item["finding_id"],),
                    ).fetchall()
                ]
                item["evidence_ids"] = [
                    value[0] for value in db.execute(
                        "SELECT evidence_id FROM synthesis_finding_evidence WHERE finding_id = ? ORDER BY rowid",
                        (item["finding_id"],),
                    ).fetchall()
                ]
                result["findings"].append(item)
            return result

    def list_research_syntheses(self, limit: int = 20):
        if type(limit) is not int or limit <= 0:
            raise ValueError("limit must be a positive integer")
        with self._connection() as db:
            rows = db.execute("""
                SELECT synthesis_id, query, status, model, created_at
                FROM research_syntheses ORDER BY created_at DESC LIMIT ?
            """, (limit,)).fetchall()
            return [dict(row) for row in rows]


    def backup_to(self, destination: str) -> str:
        """Create a consistent SQLite backup, including committed WAL content."""
        destination = os.path.abspath(os.fspath(destination))
        source_path = os.path.abspath(self.database_path)
        if destination == source_path:
            raise ValueError("backup destination must differ from the live database")
        os.makedirs(os.path.dirname(destination), exist_ok=True)
        source = sqlite3.connect(source_path, timeout=30.0)
        target = sqlite3.connect(destination, timeout=30.0)
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()
        return destination

    def integrity_check(self):
        """Check SQLite page integrity and foreign-key consistency."""
        with self._connection() as db:
            integrity_rows = db.execute("PRAGMA integrity_check").fetchall()
            foreign_key_rows = db.execute("PRAGMA foreign_key_check").fetchall()
        integrity_messages = [row[0] for row in integrity_rows]
        return {
            "integrity_ok": integrity_messages == ["ok"],
            "integrity_messages": integrity_messages,
            "foreign_key_violations": [
                {
                    "table": row[0],
                    "rowid": row[1],
                    "parent_table": row[2],
                    "foreign_key_index": row[3],
                }
                for row in foreign_key_rows
            ],
        }
