"""Export the persisted research graph as a versioned visualizer lattice."""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from typing import Iterable, Optional


EXPORT_SCHEMA_VERSION = 1
SUPPORTED_DATABASE_SCHEMA_VERSIONS = {8}


def _json_value(value, *, field, default):
    if value is None or value == "":
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError) as error:
        raise ValueError("invalid JSON stored in %s" % field) from error


def _stable_position(node_id: str):
    """Return deterministic, bounded initial coordinates for a stable node ID."""
    digest = sha256(node_id.encode("utf-8")).digest()
    values = [
        int.from_bytes(digest[offset:offset + 4], "big") / 0xFFFFFFFF
        for offset in (0, 4, 8)
    ]
    return [round((value * 2.0 - 1.0) * 12.0, 6) for value in values]


def _assessment_state(stance: str, citations):
    if not citations:
        return "unassessed", "neutral"
    if any(item["integrity_status"] != "stored_source_match" for item in citations):
        return "source_integrity_incomplete", "neutral"

    verdicts = [item["effective_verdict"] for item in citations]
    if any(verdict is None for verdict in verdicts):
        if any(item["latest_verification_status"] in {"failed", "skipped"} for item in citations):
            return "verification_attempt_incomplete", "neutral"
        return "unassessed", "neutral"

    if stance == "supports" and all(verdict == "supports" for verdict in verdicts):
        return "source_checked_model_assessed_support", "attract"
    if stance == "contradicts" and all(verdict == "contradicts" for verdict in verdicts):
        return "source_checked_model_assessed_contradiction", "repel"
    if len(set(verdicts)) > 1:
        return "conflicting_source_assessments", "neutral"
    return "extraction_verification_disagreement", "neutral"


def export_lattice(
    database_path: str,
    output_path: str = "research_lattice.json",
    *,
    document_ids: Optional[Iterable[str]] = None,
):
    """Export a read-only, provenance-preserving graph from an existing CRE database."""
    database = Path(database_path).expanduser().resolve()
    if not database.is_file():
        raise FileNotFoundError("research database does not exist: %s" % database)

    uri = database.as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as connection:
        connection.row_factory = sqlite3.Row
        tables = {
            row["name"] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        required = {
            "schema_info", "documents", "source_locations", "document_extractions",
            "passages", "extraction_runs", "claims", "evidence_records",
            "claim_evidence", "citations", "citation_verifications",
        }
        missing = sorted(required - tables)
        if missing:
            raise ValueError("research database is missing required tables: %s" % ", ".join(missing))
        schema_row = connection.execute(
            "SELECT MAX(version) AS version FROM schema_info"
        ).fetchone()
        if schema_row is None or schema_row["version"] is None:
            raise ValueError("research database has no schema version")
        if schema_row["version"] not in SUPPORTED_DATABASE_SCHEMA_VERSIONS:
            raise ValueError(
                "unsupported research database schema version: %s" % schema_row["version"]
            )

        documents = [dict(row) for row in connection.execute("""
            SELECT d.document_id, d.content_sha256,
                   e.title, e.media_type, e.metadata_json, e.extraction_status,
                   e.extraction_method, e.extractor_version
            FROM documents d
            LEFT JOIN document_extractions e ON e.extraction_id = (
                SELECT extraction_id FROM document_extractions
                WHERE document_id = d.document_id ORDER BY rowid DESC LIMIT 1
            )
            ORDER BY d.document_id
        """)]
        sources = [dict(row) for row in connection.execute("""
            SELECT source_location_id, document_id, source_uri, metadata_json
            FROM source_locations ORDER BY source_location_id
        """)]
        claims = [dict(row) for row in connection.execute("""
            SELECT c.claim_id, c.text, c.normalized_text, c.claim_type,
                   c.origin_span_id, c.extraction_run_id, c.attributes_json,
                   p.char_start AS origin_char_start, p.char_end AS origin_char_end,
                   p.page_number AS origin_page_number, p.paragraph_number AS origin_paragraph_number,
                   p.section_path_json AS origin_section_path_json,
                   de.document_id, er.method AS extraction_method, er.provider,
                   er.model, er.model_version, er.prompt_version, er.status AS run_status
            FROM claims c
            JOIN passages p ON p.span_id = c.origin_span_id
            JOIN document_extractions de ON de.extraction_id = p.extraction_id
            LEFT JOIN extraction_runs er ON er.run_id = c.extraction_run_id
            ORDER BY c.claim_id
        """)]
        evidence = [dict(row) for row in connection.execute("""
            SELECT e.evidence_id, e.span_id, e.extraction_run_id, e.quote_text,
                   e.char_start, e.char_end, e.evidence_type, e.attributes_json,
                   p.text AS passage_text, p.char_start AS passage_char_start,
                   p.char_end AS passage_char_end, p.page_number, p.paragraph_number,
                   p.section_path_json, de.document_id, de.title, de.metadata_json,
                   d.content_sha256, er.method AS extraction_method, er.provider,
                   er.model, er.model_version, er.prompt_version, er.status AS run_status
            FROM evidence_records e
            JOIN passages p ON p.span_id = e.span_id
            JOIN document_extractions de ON de.extraction_id = p.extraction_id
            JOIN documents d ON d.document_id = de.document_id
            LEFT JOIN extraction_runs er ON er.run_id = e.extraction_run_id
            ORDER BY e.evidence_id
        """)]
        relations = [dict(row) for row in connection.execute("""
            SELECT ce.relation_id, ce.claim_id, ce.evidence_id, ce.extraction_run_id,
                   ce.stance, ce.confidence, ce.rationale,
                   er.method AS extraction_method, er.provider, er.model,
                   er.model_version, er.prompt_version, er.status AS run_status
            FROM claim_evidence ce
            LEFT JOIN extraction_runs er ON er.run_id = ce.extraction_run_id
            ORDER BY ce.relation_id
        """)]
        citations = [dict(row) for row in connection.execute("""
            SELECT citation_id, claim_id, evidence_id, source_location_id, style,
                   reference_entry, in_text_citation, source_uri, content_sha256,
                   integrity_status, verification_status, quote_text, locator_json,
                   generated_at
            FROM citations ORDER BY citation_id
        """)]
        verification_rows = [dict(row) for row in connection.execute("""
            SELECT verification_id, citation_id, run_id, method, provider, model,
                   model_version, prompt_version, status, verdict, confidence,
                   rationale, error, checked_at
            FROM citation_verifications ORDER BY checked_at, rowid
        """)]

    requested_documents = set(document_ids or [])
    known_documents = {row["document_id"] for row in documents}
    unknown_documents = sorted(requested_documents - known_documents)
    if unknown_documents:
        raise ValueError("unknown document IDs: %s" % ", ".join(unknown_documents))

    if requested_documents:
        selected_claim_ids = {
            row["claim_id"] for row in claims if row["document_id"] in requested_documents
        }
        selected_evidence_ids = {
            row["evidence_id"] for row in evidence if row["document_id"] in requested_documents
        }
        selected_evidence_ids.update(
            row["evidence_id"] for row in relations if row["claim_id"] in selected_claim_ids
        )
        claims = [row for row in claims if row["claim_id"] in selected_claim_ids]
        evidence = [row for row in evidence if row["evidence_id"] in selected_evidence_ids]
        relations = [
            row for row in relations
            if row["claim_id"] in selected_claim_ids and row["evidence_id"] in selected_evidence_ids
        ]
        citations = [
            row for row in citations
            if row["claim_id"] in selected_claim_ids and row["evidence_id"] in selected_evidence_ids
        ]
        included_document_ids = requested_documents | {
            row["document_id"] for row in evidence
        }
        included_source_ids = {row["source_location_id"] for row in citations}
        included_source_ids.update(
            row["source_location_id"] for row in sources
            if row["document_id"] in included_document_ids
        )
        sources = [row for row in sources if row["source_location_id"] in included_source_ids]
        documents = [row for row in documents if row["document_id"] in included_document_ids]

    verification_by_citation = {}
    for row in verification_rows:
        if any(item["citation_id"] == row["citation_id"] for item in citations):
            verification_by_citation.setdefault(row["citation_id"], []).append(row)

    citations_by_relation = {}
    citation_edges = []
    for citation in citations:
        locator = _json_value(citation.pop("locator_json"), field="citations.locator_json", default={})
        history = verification_by_citation.get(citation["citation_id"], [])
        latest = history[-1] if history else None
        effective_verdict = (
            latest["verdict"]
            if latest and latest["status"] == "completed"
            and citation["integrity_status"] == "stored_source_match"
            else None
        )
        citation_detail = dict(citation)
        citation_detail["locator"] = locator
        citation_detail["verification_history"] = history
        citation_detail["latest_verification_status"] = latest["status"] if latest else "not_run"
        citation_detail["effective_verdict"] = effective_verdict
        citations_by_relation.setdefault(
            (citation["claim_id"], citation["evidence_id"]), []
        ).append(citation_detail)
        citation_edges.append({
            "id": "citation:" + citation["citation_id"],
            "source": "evidence:" + citation["evidence_id"],
            "target": "source:" + citation["source_location_id"],
            "type": "provenance",
            "polarity": "attract",
            "weight": 0.25,
            "metadata": citation_detail,
        })

    nodes = []
    for row in claims:
        node_id = "claim:" + row["claim_id"]
        nodes.append({
            "id": node_id, "type": "claim", "label": row["text"],
            "position": _stable_position(node_id),
            "metadata": {
                "claim_id": row["claim_id"], "text": row["text"],
                "claim_type": row["claim_type"],
                "origin_span_id": row["origin_span_id"],
                "origin_char_start": row["origin_char_start"],
                "origin_char_end": row["origin_char_end"],
                "origin_page_number": row["origin_page_number"],
                "origin_paragraph_number": row["origin_paragraph_number"],
                "origin_section_path": _json_value(
                    row["origin_section_path_json"], field="claims.origin_section_path_json", default=[]
                ),
                "document_id": row["document_id"],
                "extraction": {
                    "run_id": row["extraction_run_id"], "method": row["extraction_method"],
                    "provider": row["provider"], "model": row["model"],
                    "model_version": row["model_version"], "prompt_version": row["prompt_version"],
                    "run_status": row["run_status"],
                },
                "attributes": _json_value(row["attributes_json"], field="claims.attributes_json", default={}),
            },
        })

    for row in evidence:
        node_id = "evidence:" + row["evidence_id"]
        nodes.append({
            "id": node_id, "type": "evidence", "label": row["quote_text"],
            "position": _stable_position(node_id),
            "metadata": {
                "evidence_id": row["evidence_id"], "span_id": row["span_id"],
                "quote_text": row["quote_text"], "char_start": row["char_start"],
                "char_end": row["char_end"], "evidence_type": row["evidence_type"],
                "passage_text": row["passage_text"],
                "passage_char_start": row["passage_char_start"],
                "passage_char_end": row["passage_char_end"],
                "page_number": row["page_number"], "paragraph_number": row["paragraph_number"],
                "section_path": _json_value(row["section_path_json"], field="evidence.section_path_json", default=[]),
                "document_id": row["document_id"], "document_title": row["title"],
                "content_sha256": row["content_sha256"],
                "document_metadata": _json_value(row["metadata_json"], field="evidence.metadata_json", default={}),
                "extraction": {
                    "run_id": row["extraction_run_id"], "method": row["extraction_method"],
                    "provider": row["provider"], "model": row["model"],
                    "model_version": row["model_version"], "prompt_version": row["prompt_version"],
                    "run_status": row["run_status"],
                },
                "attributes": _json_value(row["attributes_json"], field="evidence.attributes_json", default={}),
            },
        })

    documents_by_id = {row["document_id"]: row for row in documents}
    for row in sources:
        document = documents_by_id.get(row["document_id"], {})
        node_id = "source:" + row["source_location_id"]
        nodes.append({
            "id": node_id, "type": "source",
            "label": document.get("title") or row["source_uri"],
            "position": _stable_position(node_id),
            "metadata": {
                "source_location_id": row["source_location_id"],
                "document_id": row["document_id"], "source_uri": row["source_uri"],
                "content_sha256": document.get("content_sha256"),
                "title": document.get("title"),
                "media_type": document.get("media_type"),
                "document_metadata": _json_value(
                    document.get("metadata_json"), field="documents.metadata_json", default={}
                ),
                "source_metadata": _json_value(
                    row["metadata_json"], field="source_locations.metadata_json", default={}
                ),
            },
        })

    edges = []
    for relation in relations:
        related_citations = citations_by_relation.get(
            (relation["claim_id"], relation["evidence_id"]), []
        )
        state, polarity = _assessment_state(relation["stance"], related_citations)
        edges.append({
            "id": "claim-evidence:" + relation["relation_id"],
            "source": "claim:" + relation["claim_id"],
            "target": "evidence:" + relation["evidence_id"],
            "type": relation["stance"],
            "polarity": polarity,
            "weight": 1.0 if polarity != "neutral" else 0.35,
            "assessment_state": state,
            "metadata": {
                "relation_id": relation["relation_id"],
                "extraction": {
                    "run_id": relation["extraction_run_id"],
                    "method": relation["extraction_method"],
                    "provider": relation["provider"],
                    "model": relation["model"],
                    "model_version": relation["model_version"],
                    "prompt_version": relation["prompt_version"],
                    "run_status": relation["run_status"],
                },
                "stance": relation["stance"], "confidence": relation["confidence"],
                "rationale": relation["rationale"], "citations": related_citations,
            },
        })
    edges.extend(citation_edges)

    document_ids_in_export = sorted({row["document_id"] for row in documents})
    corpus_fingerprint = sha256(
        "\n".join(document_ids_in_export).encode("utf-8")
    ).hexdigest()
    result = {
        "schema_version": EXPORT_SCHEMA_VERSION,
        "graph_type": "research_evidence",
        "export_metadata": {
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "database_schema_version": schema_row["version"],
            "corpus_fingerprint": corpus_fingerprint,
            "document_count": len(document_ids_in_export),
            "node_count": len(nodes),
            "edge_count": len(edges),
            "layout": {
                "algorithm": "signed-force-v1",
                "initial_positions": "sha256-namespaced-node-id",
                "support_edges": "attract",
                "provenance_edges": "weak-attract",
                "contradiction_edges": "repel",
                "unassessed_edges": "neutral",
            },
        },
        "nodes": sorted(nodes, key=lambda item: item["id"]),
        "edges": sorted(edges, key=lambda item: item["id"]),
    }
    output = Path(output_path).expanduser()
    if output.resolve() == database:
        raise ValueError("lattice export output must not overwrite the research database")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "output_path": str(output),
        "schema_version": EXPORT_SCHEMA_VERSION,
        "document_count": len(document_ids_in_export),
        "node_count": len(nodes),
        "edge_count": len(edges),
        "corpus_fingerprint": corpus_fingerprint,
    }
